"""Settings: what needs approval, who approves, how long."""

from __future__ import annotations

from typing import Any, override

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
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
)


async def _schema(hass: HomeAssistant) -> probatio.Schema:
    users = [u for u in await hass.auth.async_get_users() if not u.system_generated and u.is_active]
    people = [selector.SelectOptionDict(value=u.id, label=u.name or u.id) for u in users]
    return probatio.Schema(
        {
            probatio.Optional(CONF_ENTITIES, default=[]): selector.EntitySelector(
                selector.EntitySelectorConfig(multiple=True, domain=list(ACTIONS))
            ),
            probatio.Optional(CONF_LABELS, default=[]): selector.LabelSelector(
                selector.LabelSelectorConfig(multiple=True)
            ),
            probatio.Required(CONF_APPROVERS): selector.SelectSelector(
                selector.SelectSelectorConfig(options=people, multiple=True, mode=selector.SelectSelectorMode.LIST)
            ),
            probatio.Optional(CONF_DEVICES, default=[]): selector.DeviceSelector(
                selector.DeviceSelectorConfig(integration="mobile_app", multiple=True)
            ),
            probatio.Optional(CONF_SELF_APPROVE, default=True): selector.BooleanSelector(),
            probatio.Optional(CONF_REQUIRE_UNLOCK, default=False): selector.BooleanSelector(),
            probatio.Optional(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=15, max=600, step=5, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
    )


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    return {**user_input, CONF_TIMEOUT: int(user_input.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))}


class AssistApprovalsConfigFlow(ConfigFlow, domain=DOMAIN):
    """A single entry per installation."""

    VERSION = 1

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """First setup."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_APPROVERS):
                errors[CONF_APPROVERS] = "no_approvers"
            else:
                return self.async_create_entry(title="Assist Approvals", data={}, options=_clean(user_input))
        return self.async_show_form(step_id="user", data_schema=await _schema(self.hass), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Change the settings."""
        return AssistApprovalsOptionsFlow()


class AssistApprovalsOptionsFlow(OptionsFlow):
    """The same fields as the setup."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Settings form."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_APPROVERS):
                errors[CONF_APPROVERS] = "no_approvers"
            else:
                return self.async_create_entry(data=_clean(user_input))
        schema = self.add_suggested_values_to_schema(await _schema(self.hass), dict(self.config_entry.options))
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
