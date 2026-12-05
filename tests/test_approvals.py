"""Proposals, decisions, expiry, phones and repairs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed

from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir, llm
from homeassistant.util import dt as dt_util

from custom_components.assist_approvals.const import ACTION_APPROVE, ACTION_REJECT, DOMAIN, EVENT_DECIDED

from .conftest import ENTITY, setup_entry

pytestmark = pytest.mark.usefixtures("base")


def llm_context(user: Any, language: str = "en") -> llm.LLMContext:
    """Context of a conversation started by the user."""
    return llm.LLMContext(
        platform="test", context=Context(user_id=user.id), language=language, assistant="conversation", device_id=None
    )


async def propose(hass: HomeAssistant, user: Any, language: str = "en", action: str = "turn_on") -> llm.ToolResult:
    """The model calls propose_action."""
    api = await llm.async_get_api(hass, DOMAIN, llm_context(user, language))
    return await api.async_call_tool(
        llm.ToolInput(tool_name="propose_action", tool_args={"entity_id": ENTITY, "action": action, "reason": "courier"})
    )


def buttons(notifications: list, service: str) -> list[str]:
    """Action ids of the request buttons sent to one phone."""
    return [
        a["action"]
        for s, data in notifications
        if s == service and "actions" in data.get("data", {})
        for a in data["data"]["actions"]
    ]


async def press(hass: HomeAssistant, action: str, user: Any) -> None:
    """A phone fires the notification action event in its owner's context."""
    hass.bus.async_fire("mobile_app_notification_action", {"action": action}, context=Context(user_id=user.id))
    await hass.async_block_till_done()


async def test_propose_does_nothing_and_asks_the_requester(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """A proposal only stores a request and notifies the approver's phones; the entity stays as it was."""
    await setup_entry(hass, options)
    result = await propose(hass, users["anna"])
    assert not result.error
    assert result.data["status"] == "pending"
    assert result.data["done"] is False
    assert hass.states.get(ENTITY).state == "off"
    # Anna is an approver and asked herself: her devices get it, Kid's own phone does not.
    assert {s for s, _ in notifications} == {"mobile_app_phone_anna", "mobile_app_tablet_kid"}
    assert hass.states.get("sensor.pending_approvals").state == "1"


async def test_same_request_twice_returns_the_pending_one(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """A duplicate proposal does not create a second request."""
    await setup_entry(hass, options)
    first = await propose(hass, users["anna"])
    second = await propose(hass, users["anna"])
    assert second.data["id"] == first.data["id"]
    assert second.data["already_pending"] is True


async def test_approve_from_phone_performs_in_approver_context(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """Approve on a phone that got the request runs the action as the approver."""
    await setup_entry(hass, options)
    decided = async_capture_events(hass, EVENT_DECIDED)
    await propose(hass, users["anna"])
    approve = next(a for a in buttons(notifications, "mobile_app_phone_anna") if a.startswith(ACTION_APPROVE))
    await press(hass, approve, users["anna"])
    state = hass.states.get(ENTITY)
    assert state.state == "on"
    assert state.context.user_id == users["anna"].id
    assert decided[-1].data["status"] == "approved"
    assert hass.states.get("sensor.pending_approvals").state == "0"


async def test_reject_from_phone(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """Reject leaves the entity as it was."""
    await setup_entry(hass, options)
    decided = async_capture_events(hass, EVENT_DECIDED)
    await propose(hass, users["anna"])
    reject = next(a for a in buttons(notifications, "mobile_app_phone_anna") if a.startswith(ACTION_REJECT))
    await press(hass, reject, users["anna"])
    assert hass.states.get(ENTITY).state == "off"
    assert decided[-1].data["status"] == "rejected"


async def test_wrong_token_is_ignored(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """A button with a token no phone received does nothing."""
    await setup_entry(hass, options)
    result = await propose(hass, users["anna"])
    await press(hass, f"{ACTION_APPROVE}{result.data['id']}_deadbeef", users["anna"])
    assert hass.states.get(ENTITY).state == "off"
    assert hass.states.get("sensor.pending_approvals").state == "1"


async def test_non_approver_cannot_approve(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """Kid asks; the request goes to the approvers; Kid's own approval is refused."""
    await setup_entry(hass, options)
    await propose(hass, users["kid"])
    assert "mobile_app_phone_kid" not in {s for s, _ in notifications}
    approve = next(a for a in buttons(notifications, "mobile_app_phone_anna") if a.startswith(ACTION_APPROVE))
    await press(hass, approve, users["kid"])  # right token, wrong account
    assert hass.states.get(ENTITY).state == "off"


async def test_chosen_phones_exclude_a_tablet_on_the_approvers_account(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """With phones chosen, a child's tablet signed in as the approver gets no request."""
    await setup_entry(hass, {**options, "devices": [phones["mobile_app_phone_anna"]]})
    await propose(hass, users["anna"])
    assert {s for s, _ in notifications} == {"mobile_app_phone_anna"}


async def test_request_expires(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """Without a decision the request expires, its notification is cleared and nothing is done."""
    await setup_entry(hass, options)
    decided = async_capture_events(hass, EVENT_DECIDED)
    result = await propose(hass, users["anna"])
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert decided[-1].data["status"] == "expired"
    assert hass.states.get(ENTITY).state == "off"
    assert any(data.get("message") == "clear_notification" for _, data in notifications)
    approve = next(a for a in buttons(notifications, "mobile_app_phone_anna") if a.startswith(ACTION_APPROVE))
    await press(hass, approve, users["anna"])  # too late
    assert hass.states.get(ENTITY).state == "off"
    assert result.data["id"] == decided[-1].data["id"]


async def test_approve_action_checks_the_user(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """The approve action works for an approver and is refused for anyone else."""
    await setup_entry(hass, options)
    result = await propose(hass, users["anna"])
    pid = result.data["id"]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "approve", {"id": pid}, blocking=True, context=Context(user_id=users["kid"].id))
    assert hass.states.get(ENTITY).state == "off"
    await hass.services.async_call(DOMAIN, "approve", {"id": pid}, blocking=True, context=Context(user_id=users["anna"].id))
    assert hass.states.get(ENTITY).state == "on"


async def test_unprotected_entity_is_refused(hass: HomeAssistant, users: dict, options: dict) -> None:
    """The model cannot propose an entity outside the list."""
    await setup_entry(hass, {**options, "entities": []})
    api = await llm.async_get_api(hass, DOMAIN, llm_context(users["anna"]))
    result = await api.async_call_tool(
        llm.ToolInput(tool_name="propose_action", tool_args={"entity_id": ENTITY, "action": "turn_on"})
    )
    assert result.error


async def test_notification_language_follows_the_conversation(
    hass: HomeAssistant, users: dict, phones: dict, notifications: list, options: dict
) -> None:
    """A Polish conversation gets a Polish request."""
    await setup_entry(hass, options)
    await propose(hass, users["anna"], language="pl")
    titles = {data.get("title") for _, data in notifications}
    assert "Prośba o zgodę" in titles


async def test_api_lists_protected_devices(hass: HomeAssistant, users: dict, options: dict) -> None:
    """The instructions name the protected devices and their actions."""
    await setup_entry(hass, options)
    api = await llm.async_get_api(hass, DOMAIN, llm_context(users["anna"]))
    assert ENTITY in api.api_prompt
    assert {t.name for t in api.tools} == {"propose_action", "approval_status"}


async def test_exposed_protected_entity_raises_a_repair(hass: HomeAssistant, users: dict, options: dict) -> None:
    """A protected entity that is still exposed to assistants is reported."""
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity  # noqa: PLC0415

    async_expose_entity(hass, "conversation", ENTITY, True)
    await setup_entry(hass, options)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"exposed_{ENTITY}") is not None
