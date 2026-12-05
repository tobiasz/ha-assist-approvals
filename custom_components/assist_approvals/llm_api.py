"""LLM tools: propose an action, check approvals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, override

import probatio

from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .const import DOMAIN
from .manager import ApprovalManager

API_PROMPT = (
    "The devices below need a person's approval. Control them ONLY with propose_action. "
    "Calling it does NOT perform the action: Home Assistant asks an approver on their phone "
    "and performs it only after a person approves. After proposing, tell the user in one short "
    "sentence that approval is needed and where it was sent; never say the action was done "
    "until approval_status reports status \"approved\". Never use other tools for these devices. "
    "Do not propose an action the user did not ask for."
)


class ProposeActionTool(llm.Tool):
    """Propose an action on a device that needs approval."""

    name = "propose_action"
    title = "Propose an action that needs approval"
    integration = DOMAIN
    annotations = llm.ToolAnnotations(read_only=False, destructive=False, idempotent=False, open_world=False)

    def __init__(self, manager: ApprovalManager, devices: list[dict[str, Any]]) -> None:
        """Schema from the current list of devices."""
        self._manager = manager
        ids = [d["entity_id"] for d in devices]
        actions = sorted({a for d in devices for a in d["actions"]})
        self.description = (
            "Ask a person to approve an action on a protected device (lock, gate, door, alarm, protected "
            "script). Use the entity_id and one of that device's actions from the list in the instructions. "
            "Returns status \"pending\" and where the request was sent; nothing happens without approval."
        )
        self.parameters = probatio.Schema(
            {
                probatio.Required("entity_id", description="Device from the list"): probatio.In(ids) if ids else str,
                probatio.Required("action", description="One of the actions listed for this device"): (
                    probatio.In(actions) if actions else str
                ),
                probatio.Optional("reason", description="Short reason in the user's words, e.g. courier arriving"): str,
            }
        )

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Store the proposal."""
        args = self.parameters(tool_input.tool_args)
        result = await self._manager.async_propose(
            args["entity_id"], args["action"], llm_context, args.get("reason")
        )
        return llm.ToolResult(data=result, error="error" in result)


class ApprovalStatusTool(llm.Tool):
    """Status of proposals: pending, approved, rejected, expired."""

    name = "approval_status"
    title = "Check approvals"
    integration = DOMAIN
    description = (
        "Check what happened with proposed actions: pending, approved (performed), failed, rejected or "
        "expired, and each device's state now (it may have changed since). Without id returns the recent ones."
    )
    annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)
    parameters = probatio.Schema({probatio.Optional("id", description="Approval id from propose_action"): str})

    def __init__(self, manager: ApprovalManager) -> None:
        """The tool only reads."""
        self._manager = manager

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Return proposals with the device state now."""
        args = self.parameters(tool_input.tool_args)
        props = self._manager.proposals

        def with_state(p: Any) -> dict[str, Any]:
            state = hass.states.get(p.entity_id)
            return {**p.as_dict(), "device_state_now": state.state if state else None}

        if pid := args.get("id"):
            p = props.get(pid)
            return llm.ToolResult(data={"proposal": with_state(p)} if p else {"error": "unknown id"}, error=p is None)
        recent = sorted(props.values(), key=lambda p: p.created, reverse=True)[:10]
        return llm.ToolResult(data={"proposals": [with_state(p) for p in recent]})


@dataclass(kw_only=True)
class ApprovalsAPI(llm.API):
    """The "Assist Approvals" tool set."""

    manager: ApprovalManager

    @override
    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """Tools and the list of protected devices for this conversation."""
        devices = self.manager.describe()
        lines = [
            f"- {d['name']} ({d['entity_id']}), state {d['state']}, actions: {', '.join(d['actions'])}"
            for d in devices
        ] or ["- (no devices configured)"]
        return llm.APIInstance(
            api=self,
            api_prompt=API_PROMPT + "\nDevices that need approval:\n" + "\n".join(lines),
            llm_context=llm_context,
            tools=[ProposeActionTool(self.manager, devices), ApprovalStatusTool(self.manager)],
        )
