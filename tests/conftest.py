"""Fixtures for Assist Approvals tests."""

from __future__ import annotations

from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

from custom_components.assist_approvals.const import DOMAIN

pytest_plugins = "pytest_homeassistant_custom_component"

ENTITY = "input_boolean.gate"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Load integrations from custom_components."""


@pytest.fixture
async def base(hass: HomeAssistant) -> None:
    """Core pieces the integration uses and a harmless entity to protect."""
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"gate": {"name": "Gate"}}})
    await hass.async_block_till_done()


@pytest.fixture
async def users(hass: HomeAssistant) -> dict[str, Any]:
    """An approver (Anna) and a family member who is not an approver (Kid)."""
    return {
        "anna": await hass.auth.async_create_user("Anna"),
        "kid": await hass.auth.async_create_user("Kid"),
    }


@pytest.fixture
def notifications(hass: HomeAssistant) -> list[tuple[str, dict[str, Any]]]:
    """Fake Home Assistant app notify services that record what they get."""
    calls: list[tuple[str, dict[str, Any]]] = []

    async def handler(call: ServiceCall) -> None:
        calls.append((call.service, dict(call.data)))

    for service in ("mobile_app_phone_anna", "mobile_app_tablet_kid", "mobile_app_phone_kid"):
        hass.services.async_register("notify", service, handler)
    return calls


@pytest.fixture
def phones(hass: HomeAssistant, users: dict[str, Any]) -> dict[str, str]:
    """Home Assistant app registrations: Anna's phone, Kid's tablet signed in as Anna, Kid's own phone.

    Returns device ids by notify service name.
    """
    devreg = dr.async_get(hass)
    out = {}
    for name, user in (("Phone Anna", "anna"), ("Tablet Kid", "anna"), ("Phone Kid", "kid")):
        entry = MockConfigEntry(domain="mobile_app", data={"user_id": users[user].id, "device_name": name})
        entry.add_to_hass(hass)
        device = devreg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mobile_app", name)})
        out["mobile_app_" + name.lower().replace(" ", "_")] = device.id
    return out


@pytest.fixture
def options(users: dict[str, Any]) -> dict[str, Any]:
    """Default settings: protect the gate, Anna approves."""
    return {
        "entities": [ENTITY],
        "labels": [],
        "approvers": [users["anna"].id],
        "devices": [],
        "self_approve": True,
        "require_unlock": False,
        "timeout": 60,
    }


async def setup_entry(hass: HomeAssistant, options: dict[str, Any]) -> MockConfigEntry:
    """Set up the integration with the given options."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options, title="Assist Approvals")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
