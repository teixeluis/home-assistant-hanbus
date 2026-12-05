"""Support for Modbus switches."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_UNIQUE_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HanbusConfigEntry
from .entity import ModbusToggleEntity
from .validators import normalize_entity_config

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HanbusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Modbus switches from a config entry."""
    hub = config_entry.runtime_data
    for subentry in config_entry.get_subentries_of_type(Platform.SWITCH.value):
        entry = normalize_entity_config(Platform.SWITCH, dict(subentry.data))
        if not entry.get(CONF_UNIQUE_ID):
            entry[CONF_UNIQUE_ID] = f"{config_entry.entry_id}_{subentry.subentry_id}"
        async_add_entities(
            [ModbusSwitch(hass, hub, entry)], config_subentry_id=subentry.subentry_id
        )


class ModbusSwitch(ModbusToggleEntity, SwitchEntity):
    """Base class representing a Modbus switch."""

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set switch on."""
        await self.async_turn(self.command_on)
