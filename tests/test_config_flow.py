"""Setup and options flows."""

from __future__ import annotations

import pytest

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.assist_approvals.const import DOMAIN

from .conftest import ENTITY

pytestmark = pytest.mark.usefixtures("base")


async def test_setup_flow(hass: HomeAssistant, users: dict) -> None:
    """The form asks for approvers and creates one entry with the settings as options."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"entities": [ENTITY], "approvers": []}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"approvers": "no_approvers"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"entities": [ENTITY], "approvers": [users["anna"].id], "timeout": 90}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["approvers"] == [users["anna"].id]
    assert result["options"]["timeout"] == 90


async def test_only_one_entry(hass: HomeAssistant, users: dict) -> None:
    """A second setup is aborted."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    await hass.config_entries.flow.async_configure(result["flow_id"], {"approvers": [users["anna"].id]})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow(hass: HomeAssistant, users: dict) -> None:
    """Settings can be changed later."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"approvers": [users["anna"].id]})
    entry = result["result"]
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"approvers": [users["anna"].id, users["kid"].id], "timeout": 120}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["timeout"] == 120
    assert users["kid"].id in entry.options["approvers"]
