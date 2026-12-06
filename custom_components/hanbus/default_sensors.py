"""Baseline E-Redes HAN sensors created together with a new HANbus hub.

Each entry is stored verbatim as the data of a ``sensor`` config subentry, so it
uses the same keys and value types the sensor subentry flow produces. Users can
reconfigure or delete any of them afterwards from the UI.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import CONF_STATE_CLASS, SensorStateClass
from homeassistant.const import (
    CONF_ADDRESS,
    CONF_COUNT,
    CONF_DEVICE_CLASS,
    CONF_NAME,
    CONF_OFFSET,
    CONF_SCAN_INTERVAL,
    CONF_SLAVE,
    CONF_STRUCTURE,
    CONF_UNIT_OF_MEASUREMENT,
)

from .const import (
    CALL_TYPE_REGISTER_INPUT,
    CONF_DATA_TYPE,
    CONF_INPUT_TYPE,
    CONF_PRECISION,
    CONF_SCALE,
    DataType,
)


def _sensor(
    name: str,
    address: int,
    scan_interval: int,
    *,
    data_type: DataType,
    structure: str | None = None,
    precision: int | None = None,
    scale: float = 1.0,
    unit: str | None = None,
    device_class: str | None = None,
    state_class: str | None = None,
) -> dict[str, Any]:
    """Build subentry data for an E-Redes HAN input register on slave 1."""
    data: dict[str, Any] = {
        CONF_NAME: name,
        CONF_SLAVE: 1,
        CONF_ADDRESS: address,
        CONF_INPUT_TYPE: CALL_TYPE_REGISTER_INPUT,
        CONF_DATA_TYPE: data_type.value,
        CONF_SCAN_INTERVAL: scan_interval,
        CONF_SCALE: scale,
        CONF_OFFSET: 0.0,
    }
    if structure is not None:
        data[CONF_COUNT] = 1
        data[CONF_STRUCTURE] = structure
    if precision is not None:
        data[CONF_PRECISION] = precision
    if unit is not None:
        data[CONF_UNIT_OF_MEASUREMENT] = unit
    if device_class is not None:
        data[CONF_DEVICE_CLASS] = device_class
    if state_class is not None:
        data[CONF_STATE_CLASS] = state_class
    return data


_CUSTOM = DataType.CUSTOM
_UINT16 = DataType.UINT16
_TOTAL_INCREASING = SensorStateClass.TOTAL_INCREASING.value

DEFAULT_SENSORS: tuple[dict[str, Any], ...] = (
    # 0x01 - clock
    _sensor("e_redes_clock", 1, 10, data_type=_CUSTOM, structure=">HBBBBBBBhB", precision=0),
    # 0x6C - instantaneous voltage
    _sensor("e_redes_voltage", 108, 15, data_type=_UINT16, precision=1, scale=0.1, unit="V", device_class="voltage"),
    # 0x6D - instantaneous current
    _sensor("e_redes_current", 109, 15, data_type=_UINT16, precision=1, scale=0.1, unit="A", device_class="current"),
    # 0x79 - active power
    _sensor("e_redes_active_power", 121, 15, data_type=_CUSTOM, structure=">L", precision=1, unit="W", device_class="power"),
    # 0x7B - power factor
    _sensor("e_redes_power_factor", 123, 30, data_type=_UINT16, precision=3, scale=0.001, device_class="power_factor"),
    # 0x7F - frequency
    _sensor("e_redes_frequency", 127, 30, data_type=_UINT16, precision=1, scale=0.1, unit="Hz"),
    # 0x26 / 0x27 / 0x28 - tariff totals
    _sensor("e_redes_total_off_peak", 38, 30, data_type=_CUSTOM, structure=">L", precision=3, scale=0.001, unit="kWh", device_class="energy", state_class=_TOTAL_INCREASING),
    _sensor("e_redes_total_peak", 39, 30, data_type=_CUSTOM, structure=">L", precision=3, scale=0.001, unit="kWh", device_class="energy", state_class=_TOTAL_INCREASING),
    _sensor("e_redes_total_full", 40, 30, data_type=_CUSTOM, structure=">L", precision=3, scale=0.001, unit="kWh", device_class="energy", state_class=_TOTAL_INCREASING),
    # 0x16 - imported active energy
    _sensor("e_redes_imported_power", 22, 30, data_type=_CUSTOM, structure=">L", precision=3, scale=0.001, unit="kWh", device_class="energy", state_class=_TOTAL_INCREASING),
    # 0x18 - reactive energy Q1
    _sensor("e_redes_reactive_energy_q1", 24, 30, data_type=_CUSTOM, structure=">L", precision=3, scale=0.001, unit="kVAr"),
    # 0x84 - disconnector state: 0 disconnected, 1 connected, 2 ready to reconnect
    _sensor("e_redes_disconnector_state", 132, 30, data_type=_CUSTOM, structure=">Bx"),
    _sensor("e_redes_disconnector_q_param", 133, 60, data_type=_CUSTOM, structure=">L"),
    _sensor("e_redes_disconnector_k_param", 134, 60, data_type=_CUSTOM, structure=">L"),
    # Meter identification and firmware
    _sensor("e_redes_meter_dev_id_1", 2, 60, data_type=_CUSTOM, structure="10s"),
    _sensor("e_redes_meter_dev_id_2", 3, 60, data_type=_CUSTOM, structure="6s"),
    _sensor("e_redes_meter_fw_core", 4, 30, data_type=_CUSTOM, structure="6s"),
    _sensor("e_redes_meter_fw_app", 5, 30, data_type=_CUSTOM, structure="6s"),
    _sensor("e_redes_meter_fw_com", 6, 30, data_type=_CUSTOM, structure="6s"),
)
