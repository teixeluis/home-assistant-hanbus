"""Support for Modbus Coil and Discrete Input sensors."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import (
    CONF_DEVICE_CLASS,
    CONF_NAME,
    CONF_UNIQUE_ID,
    STATE_ON,
    Platform,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from . import HanbusConfigEntry
from .const import (
    _LOGGER,
    CALL_TYPE_COIL,
    CALL_TYPE_DISCRETE,
    CONF_SLAVE_COUNT,
    CONF_VIRTUAL_COUNT,
)
from .entity import ModbusBaseEntity
from .modbus import ModbusHub
from .validators import normalize_entity_config

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HanbusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Modbus binary sensors from a config entry."""
    hub = config_entry.runtime_data
    for subentry in config_entry.get_subentries_of_type(Platform.BINARY_SENSOR.value):
        entry = normalize_entity_config(Platform.BINARY_SENSOR, dict(subentry.data))
        if not entry.get(CONF_UNIQUE_ID):
            entry[CONF_UNIQUE_ID] = f"{config_entry.entry_id}_{subentry.subentry_id}"
        slave_count = entry.get(CONF_SLAVE_COUNT) or entry.get(CONF_VIRTUAL_COUNT, 0)
        sensor = ModbusBinarySensor(hass, hub, entry, slave_count)
        entities: list[ModbusBinarySensor | SlaveSensor] = [sensor]
        if slave_count > 0:
            entities.extend(
                await sensor.async_setup_slaves(hass, slave_count, entry, config_entry)
            )
        async_add_entities(entities, config_subentry_id=subentry.subentry_id)


class ModbusBinarySensor(ModbusBaseEntity, RestoreEntity, BinarySensorEntity):
    """Modbus binary sensor."""

    def __init__(
        self,
        hass: HomeAssistant,
        hub: ModbusHub,
        entry: dict[str, Any],
        slave_count: int,
    ) -> None:
        """Initialize the Modbus binary sensor."""
        self._count = slave_count + 1
        self._coordinator: DataUpdateCoordinator[list[int] | None] | None = None
        self._result: list[int] = []
        super().__init__(hass, hub, entry)

    async def async_setup_slaves(
        self,
        hass: HomeAssistant,
        slave_count: int,
        entry: dict[str, Any],
        config_entry: HanbusConfigEntry | None = None,
    ) -> list[SlaveSensor]:
        """Add slaves as needed (1 read for multiple sensors)."""

        # Add a dataCoordinator for each sensor that have slaves
        # this ensures that idx = bit position of value in result
        # polling is done with the base class
        name = self._attr_name if self._attr_name else "modbus_sensor"
        self._coordinator = DataUpdateCoordinator(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=name,
        )

        return [
            SlaveSensor(self._coordinator, idx, entry, self._attr_device_info)
            for idx in range(slave_count)
        ]

    async def async_added_to_hass(self) -> None:
        """Handle entity which will be added."""
        await self.async_base_added_to_hass()
        if state := await self.async_get_last_state():
            self._attr_is_on = state.state == STATE_ON

    async def _async_update(self) -> None:
        """Update the state of the sensor."""

        # do not allow multiple active calls to the same platform
        result = await self._hub.async_pb_call(
            self._device_address, self._address, self._count, self._input_type
        )
        if result is None:
            self._attr_available = False
            self._result = []
        else:
            self._attr_available = True
            if self._input_type in (CALL_TYPE_COIL, CALL_TYPE_DISCRETE):
                self._result = [int(bit) for bit in result.bits]
            else:
                self._result = result.registers
            self._attr_is_on = bool(self._result[0] & 1)

        if self._coordinator:
            self._coordinator.async_set_updated_data(self._result)


class SlaveSensor(
    CoordinatorEntity[DataUpdateCoordinator[list[int] | None]],
    RestoreEntity,
    BinarySensorEntity,
):
    """Modbus slave binary sensor."""

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[list[int] | None],
        idx: int,
        entry: dict[str, Any],
        device_info: DeviceInfo | None = None,
    ) -> None:
        """Initialize the Modbus binary sensor."""
        idx += 1
        self._attr_name = f"{entry[CONF_NAME]} {idx}"
        self._attr_device_class = entry.get(CONF_DEVICE_CLASS)
        self._attr_unique_id = entry.get(CONF_UNIQUE_ID)
        if self._attr_unique_id:
            self._attr_unique_id = f"{self._attr_unique_id}_{idx}"
        self._attr_device_info = device_info
        self._attr_available = False
        self._result_inx = idx
        super().__init__(coordinator)

    async def async_added_to_hass(self) -> None:
        """Handle entity which will be added."""
        if state := await self.async_get_last_state():
            self._attr_is_on = state.state == STATE_ON
        await super().async_added_to_hass()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        result = self.coordinator.data
        if not result or self._result_inx >= len(result):
            self._attr_is_on = None
        else:
            self._attr_is_on = bool(result[self._result_inx] & 1)
        super()._handle_coordinator_update()
