"""Sensor: how many proposals wait for approval (the list is in the attributes, for dashboards and chat cards)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .manager import ApprovalManager


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One sensor per entry."""
    async_add_entities([PendingApprovalsSensor(entry, entry.runtime_data)])


class PendingApprovalsSensor(SensorEntity):
    """Number of pending approvals."""

    _attr_has_entity_name = True
    _attr_translation_key = "pending"
    _attr_icon = "mdi:shield-check-outline"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, manager: ApprovalManager) -> None:
        """Sensor without a device."""
        self._manager = manager
        self._attr_unique_id = f"{entry.entry_id}_pending"

    async def async_added_to_hass(self) -> None:
        """Update on every proposal change."""
        self.async_on_remove(self._manager.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> int:
        """How many wait."""
        return sum(p.status == "pending" for p in self._manager.proposals.values())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Pending proposals and the last decision."""
        props = sorted(self._manager.proposals.values(), key=lambda p: p.created, reverse=True)
        pending = [p.as_dict() for p in props if p.status == "pending"]
        last = next((p.as_dict() for p in props if p.status != "pending"), None)
        return {"pending": pending, "last_decision": last}
