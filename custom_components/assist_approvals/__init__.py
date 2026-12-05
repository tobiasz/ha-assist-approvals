"""Assist Approvals: sensitive actions of an AI assistant only after a person approves.

The integration registers an LLM tool set ("Assist Approvals", chosen in the conversation agent's AI tools next to
"Device control"). The model can only propose actions on protected devices (entities and labels in the settings)
with `propose_action`: Home Assistant sends a request with Approve/Reject buttons to the approvers' phones (Home
Assistant app) and performs the action only after approval, in the approver's context. A request expires after
the configured time. Only a user on the approver list can approve: a button on a phone that received the request,
or the `assist_approvals.approve` action called with that user's context. Every request and decision is written to
the logbook and fired as `assist_approvals_requested` / `assist_approvals_decided` events; a sensor lists pending
requests.

Protected entities should not be exposed to voice assistants (local commands and Device control would bypass the
approval): the integration reports that in Repairs. Do not give the agent the "Home Assistant" (admin) tool set,
which can call any action, including the approval itself.
"""

from __future__ import annotations

from datetime import timedelta

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, llm
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .llm_api import ApprovalsAPI
from .manager import ApprovalManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]
SERVICE_SCHEMA = probatio.Schema({probatio.Required("id"): str})


def _manager(hass: HomeAssistant) -> ApprovalManager:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("Assist Approvals is not set up")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Approve and reject actions (for chat cards and dashboards)."""

    async def decide(call: ServiceCall, approve: bool) -> dict:
        result = await _manager(hass).async_decide(call.data["id"], approve, call.context.user_id, via="action")
        if not result["ok"]:
            raise ServiceValidationError(result["error"])
        return result["proposal"]

    async def approve(call: ServiceCall) -> dict:
        return await decide(call, True)

    async def reject(call: ServiceCall) -> dict:
        return await decide(call, False)

    hass.services.async_register(DOMAIN, "approve", approve, SERVICE_SCHEMA, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "reject", reject, SERVICE_SCHEMA, SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """LLM tools, notification buttons, sensor, repairs."""
    manager = ApprovalManager(hass, entry)
    entry.runtime_data = manager
    entry.async_on_unload(
        llm.async_register_api(hass, ApprovalsAPI(hass=hass, id=DOMAIN, name="Assist Approvals", manager=manager))
    )
    entry.async_on_unload(
        hass.bus.async_listen("mobile_app_notification_action", manager.async_handle_notification_action)
    )
    entry.async_on_unload(entry.add_update_listener(_reload))
    entry.async_on_unload(async_track_time_interval(hass, manager.async_check_exposed, timedelta(minutes=30)))
    entry.async_on_unload(manager.async_shutdown)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_check_exposed()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the sensor; the rest unloads through async_on_unload."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
