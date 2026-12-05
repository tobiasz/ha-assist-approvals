"""Proposed actions that wait for a person's approval."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
import logging
import secrets
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.llm import LLMContext
from homeassistant.util import dt as dt_util, slugify

from .const import (
    ACTION_APPROVE,
    ACTION_LABELS,
    ACTION_REJECT,
    ACTIONS,
    CONF_APPROVERS,
    CONF_DEVICES,
    CONF_ENTITIES,
    CONF_LABELS,
    CONF_REQUIRE_UNLOCK,
    CONF_SELF_APPROVE,
    CONF_TIMEOUT,
    DEFAULT_TIMEOUT,
    DOMAIN,
    EVENT_DECIDED,
    EVENT_REQUESTED,
    MAX_PENDING,
    TEXTS,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class Proposal:
    """One proposed action."""

    id: str
    entity_id: str
    device: str
    action: str
    requested_by: str | None
    requester: str
    reason: str | None
    created: datetime
    expires: datetime
    status: str = "pending"  # pending, approved, failed, rejected, expired
    decided_by: str | None = None
    decider: str | None = None
    decided: datetime | None = None
    error: str | None = None
    via: str | None = None
    lang: str = "en"  # language of the conversation; notifications use it
    targets: list[str] = field(default_factory=list)
    tokens: dict[str, str] = field(default_factory=dict)  # button token -> phone that received it

    def as_dict(self) -> dict[str, Any]:
        """JSON form (tool result, sensor attributes, events)."""
        d = asdict(self)
        for k in ("created", "expires", "decided"):
            d[k] = d[k].isoformat() if d[k] else None
        d.pop("targets", None)
        d.pop("tokens", None)
        return d


class ApprovalManager:
    """Keeps proposals, sends requests and performs approved actions."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Settings come from the config entry options."""
        self.hass = hass
        self.entry = entry
        self.proposals: dict[str, Proposal] = {}
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._listeners: list[Callable[[], None]] = []

    # Settings

    @property
    def _opts(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    @property
    def approvers(self) -> list[str]:
        """Home Assistant user ids allowed to approve."""
        return list(self._opts.get(CONF_APPROVERS) or [])

    @property
    def timeout(self) -> int:
        """Seconds to approve."""
        return int(self._opts.get(CONF_TIMEOUT) or DEFAULT_TIMEOUT)

    def _lang_of(self, language: str | None) -> str:
        """Language of the conversation (e.g. pl), else the system language."""
        lang = (language or self.hass.config.language or "en").split("-")[0].lower()
        return lang if lang in TEXTS else "en"

    @staticmethod
    def _t(key: str, lang: str = "en", **kw: Any) -> str:
        return TEXTS[lang][key].format(**kw)

    @staticmethod
    def action_label(action: str, lang: str = "en") -> str:
        """Action name in the given language."""
        return ACTION_LABELS[lang].get(action, action)

    # Protected entities

    def sensitive_entity_ids(self) -> list[str]:
        """Entities from the list and from the labels that this integration handles."""
        ids = set(self._opts.get(CONF_ENTITIES) or [])
        labels = set(self._opts.get(CONF_LABELS) or [])
        if labels:
            for ent in er.async_get(self.hass).entities.values():
                if ent.labels & labels:
                    ids.add(ent.entity_id)
        return sorted(e for e in ids if e.split(".", 1)[0] in ACTIONS)

    def allowed_actions(self, entity_id: str) -> list[str]:
        """Actions available for the entity (by domain and supported features)."""
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        features = int(state.attributes.get("supported_features") or 0) if state else 0
        return [
            name
            for name, (_, _, bit) in ACTIONS.get(domain, {}).items()
            if bit is None or features & bit
        ]

    def describe(self) -> list[dict[str, Any]]:
        """Protected devices for the model."""
        out = []
        for eid in self.sensitive_entity_ids():
            state = self.hass.states.get(eid)
            if state is None:
                continue
            out.append(
                {"entity_id": eid, "name": state.name, "state": state.state, "actions": self.allowed_actions(eid)}
            )
        return out

    # Proposing

    async def _user_name(self, user_id: str | None) -> str | None:
        if not user_id:
            return None
        user = await self.hass.auth.async_get_user(user_id)
        return user.name if user else None

    async def async_propose(
        self, entity_id: str, action: str, llm_context: LLMContext, reason: str | None
    ) -> dict[str, Any]:
        """Store a proposal and ask for approval. Performs nothing."""
        if entity_id not in self.sensitive_entity_ids():
            return {"error": f"{entity_id} is not on the list of devices that need approval"}
        if action not in self.allowed_actions(entity_id):
            return {"error": f"action {action} is not available for {entity_id}", "actions": self.allowed_actions(entity_id)}
        state = self.hass.states.get(entity_id)
        if state is None:
            return {"error": f"{entity_id} is not available"}
        for p in self.proposals.values():
            if p.status == "pending" and p.entity_id == entity_id and p.action == action:
                return self._result(p, already=True)
        if sum(p.status == "pending" for p in self.proposals.values()) >= MAX_PENDING:
            return {"error": "too many pending approvals, wait until they are decided or expire"}
        user_id = llm_context.context.user_id if llm_context.context else None
        lang = self._lang_of(llm_context.language)
        requester = await self._user_name(user_id) or (
            self._t("speaker", lang) if llm_context.device_id else self._t("assistant", lang)
        )
        now = dt_util.utcnow()
        p = Proposal(
            id=secrets.token_hex(3),
            entity_id=entity_id,
            device=state.name,
            action=action,
            requested_by=user_id,
            requester=requester,
            reason=(reason or "").strip()[:120] or None,
            created=now,
            expires=now + timedelta(seconds=self.timeout),
            lang=lang,
        )
        p.targets = self._targets(p)
        self.proposals[p.id] = p
        self._prune()

        @callback
        def _expired(_now: datetime, pid: str = p.id) -> None:
            self._expire(pid)

        self._timers[p.id] = async_call_later(self.hass, self.timeout, _expired)
        await self._send_request(p)
        self._log(p, "requested")
        self.hass.bus.async_fire(EVENT_REQUESTED, p.as_dict(), context=llm_context.context)
        self._changed()
        return self._result(p)

    def _result(self, p: Proposal, already: bool = False) -> dict[str, Any]:
        """Tool result: what happened and where approval waits."""
        phones = [t.removeprefix("mobile_app_") for t in p.targets]
        return {
            "status": p.status,
            "id": p.id,
            "device": p.device,
            "action": p.action,
            "done": False,
            "already_pending": already,
            "expires_in_s": max(0, int((p.expires - dt_util.utcnow()).total_seconds())),
            "approval_sent_to_phones": phones,
            "note": "Nothing has been done yet. A person must approve it on a phone notification "
            "(or the approval card); only then Home Assistant performs it.",
        }

    def _phones(self, user_id: str) -> list[str]:
        """Notify services of the user's phones: the ones chosen in the settings, else all of the user's devices."""
        entries = self.hass.config_entries.async_entries("mobile_app")
        if chosen := self._opts.get(CONF_DEVICES):
            devreg = dr.async_get(self.hass)
            ids = {e for d in chosen if (dev := devreg.async_get(d)) for e in dev.config_entries}
            entries = [e for e in entries if e.entry_id in ids]
        out = []
        for entry in entries:
            if entry.data.get("user_id") != user_id or not entry.data.get("device_name"):
                continue
            service = f"mobile_app_{slugify(entry.data['device_name'])}"
            if self.hass.services.has_service("notify", service):
                out.append(service)
        return out

    def _targets(self, p: Proposal) -> list[str]:
        """Who gets the request: the requester (when an approver), else all approvers."""
        if self._opts.get(CONF_SELF_APPROVE, True) and p.requested_by in self.approvers:
            if own := self._phones(p.requested_by):
                return own
        out: list[str] = []
        for uid in self.approvers:
            out += [s for s in self._phones(uid) if s not in out]
        return out

    async def _notify(self, services: list[str], data: dict[str, Any]) -> None:
        for service in services:
            try:
                await self.hass.services.async_call("notify", service, data, blocking=True)
            except HomeAssistantError as err:
                _LOGGER.warning("Notification to %s failed: %s", service, err)

    async def _send_request(self, p: Proposal) -> None:
        reason = self._t("reason", p.lang, reason=p.reason) if p.reason else ""
        message = self._t(
            "ask", p.lang, requester=p.requester, device=p.device, action=self.action_label(p.action, p.lang),
            reason=reason, seconds=self.timeout,
        )
        unlock = bool(self._opts.get(CONF_REQUIRE_UNLOCK, False))
        # Each phone gets its own token in the buttons, so an approval counts only from a phone that received
        # the request (an approver's account is sometimes also signed in on a child's tablet). The notification
        # action event carries only the action name and the account, not the device.
        for service in p.targets:
            token = secrets.token_hex(4)
            p.tokens[token] = service
            await self._notify(
                [service],
                {
                    "title": self._t("title", p.lang),
                    "message": message,
                    "data": {
                        "tag": f"{DOMAIN}_{p.id}",
                        "group": DOMAIN,
                        "actions": [
                            {"action": f"{ACTION_APPROVE}{p.id}_{token}", "title": self._t("approve", p.lang), "authenticationRequired": unlock},
                            {"action": f"{ACTION_REJECT}{p.id}_{token}", "title": self._t("reject", p.lang), "destructive": True},
                        ],
                        "push": {"interruption-level": "time-sensitive"},
                        "ttl": 0,
                        "priority": "high",
                    },
                },
            )

    # Deciding

    async def async_decide(self, pid: str, approve: bool, user_id: str | None, via: str) -> dict[str, Any]:
        """Approve or reject. Only a user on the approver list can decide."""
        p = self.proposals.get(pid)
        if p is None:
            return {"ok": False, "error": "unknown approval id"}
        if p.status != "pending":
            return {"ok": False, "error": f"already {p.status}", "proposal": p.as_dict()}
        if dt_util.utcnow() >= p.expires:
            self._expire(pid)
            return {"ok": False, "error": "expired"}
        if user_id not in self.approvers:
            _LOGGER.warning("Decision on %s from a user who is not an approver (%s) ignored", pid, user_id)
            return {"ok": False, "error": "not allowed: this user cannot approve"}
        if timer := self._timers.pop(pid, None):
            timer()
        p.decided_by = user_id
        p.decider = await self._user_name(user_id) or "?"
        p.decided = dt_util.utcnow()
        p.via = self._t("via_action", p.lang) if via == "action" else via
        ctx = Context(user_id=user_id)
        if approve:
            domain, service, _ = ACTIONS[p.entity_id.split(".", 1)[0]][p.action]
            try:
                await self.hass.services.async_call(
                    domain, service, {"entity_id": p.entity_id}, blocking=True, context=ctx
                )
                p.status = "approved"
            except HomeAssistantError as err:
                p.status, p.error = "failed", str(err)
        else:
            p.status = "rejected"
        text = self._t(
            p.status, p.lang, who=p.decider, device=p.device, action=self.action_label(p.action, p.lang),
            error=p.error or "",
        )
        await self._notify(
            self._outcome_targets(p),
            {"title": self._t("title", p.lang), "message": text, "data": {"tag": f"{DOMAIN}_{p.id}", "group": DOMAIN}},
        )
        self._log(p, p.status)
        self.hass.bus.async_fire(EVENT_DECIDED, p.as_dict(), context=ctx)
        self._changed()
        return {"ok": True, "proposal": p.as_dict()}

    def _outcome_targets(self, p: Proposal) -> list[str]:
        out = list(p.targets)
        if p.requested_by:
            out += [s for s in self._phones(p.requested_by) if s not in out]
        return out

    @callback
    def _expire(self, pid: str) -> None:
        p = self.proposals.get(pid)
        self._timers.pop(pid, None)
        if p is None or p.status != "pending":
            return
        p.status = "expired"
        p.decided = dt_util.utcnow()
        self.hass.async_create_task(
            self._notify(p.targets, {"message": "clear_notification", "data": {"tag": f"{DOMAIN}_{p.id}"}})
        )
        self._log(p, "expired")
        self.hass.bus.async_fire(EVENT_DECIDED, p.as_dict())
        self._changed()

    async def async_handle_notification_action(self, event: Event) -> None:
        """Notification button: the token tells which phone, the event context tells whose account."""
        action = str(event.data.get("action") or "")
        for prefix, approve in ((ACTION_APPROVE, True), (ACTION_REJECT, False)):
            if not action.startswith(prefix):
                continue
            pid, _, token = action.removeprefix(prefix).partition("_")
            p = self.proposals.get(pid)
            if p is None or token not in p.tokens:
                _LOGGER.warning("Approval button for %s from an unknown phone or with an invalid token, ignored", pid)
                return
            phone = p.tokens[token].removeprefix("mobile_app_")
            await self.async_decide(pid, approve, event.context.user_id, via=self._t("via_phone", p.lang, phone=phone))
            return

    # Logbook, sensor, repairs

    def _log(self, p: Proposal, what: str) -> None:
        from homeassistant.components.logbook import async_log_entry  # noqa: PLC0415

        reason = f" ({p.reason})" if p.reason and what == "requested" else ""
        msg = self._t(
            f"log_{what}", p.lang, requester=p.requester, action=self.action_label(p.action, p.lang), reason=reason,
            who=p.decider, via=p.via, error=p.error,
        )
        try:
            async_log_entry(self.hass, "Assist Approvals", msg, DOMAIN, p.entity_id)
        except Exception:  # the logbook must never block a decision
            _LOGGER.debug("Could not write the logbook entry", exc_info=True)

    def _prune(self) -> None:
        """Keep only the last 50 decided proposals."""
        done = [p for p in self.proposals.values() if p.status != "pending"]
        for p in sorted(done, key=lambda x: x.created)[:-50]:
            self.proposals.pop(p.id, None)

    @callback
    def async_add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        """The sensor listens for changes."""
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    def _changed(self) -> None:
        for cb in list(self._listeners):
            cb()

    @callback
    def async_check_exposed(self, *_: Any) -> None:
        """Repairs: a protected entity exposed to assistants bypasses approval (local commands, Device control)."""
        from homeassistant.components.homeassistant.exposed_entities import (  # noqa: PLC0415
            async_should_expose,
        )

        wanted = set()
        for eid in self.sensitive_entity_ids():
            if async_should_expose(self.hass, "conversation", eid):
                wanted.add(eid)
                state = self.hass.states.get(eid)
                ir.async_create_issue(
                    self.hass, DOMAIN, f"exposed_{eid}", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key="sensitive_exposed",
                    translation_placeholders={"entity_id": eid, "name": state.name if state else eid},
                )
        for issue_id in list(ir.async_get(self.hass).issues):
            if issue_id[0] == DOMAIN and issue_id[1].startswith("exposed_") and issue_id[1][8:] not in wanted:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id[1])

    @callback
    def async_shutdown(self) -> None:
        """Unload: cancel the timers."""
        for timer in self._timers.values():
            timer()
        self._timers.clear()
