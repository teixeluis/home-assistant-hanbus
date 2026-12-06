"""Support for Modbus."""

from __future__ import annotations

import asyncio
from collections import namedtuple
from typing import Any

from pymodbus.client import (
    AsyncModbusSerialClient,
    AsyncModbusTcpClient,
    AsyncModbusUdpClient,
)
from pymodbus.exceptions import ModbusException
from pymodbus.framer import FramerType
from pymodbus.pdu import ModbusPDU
import voluptuous as vol

from homeassistant.const import (
    ATTR_STATE,
    CONF_DELAY,
    CONF_HOST,
    CONF_METHOD,
    CONF_NAME,
    CONF_PORT,
    CONF_TIMEOUT,
    CONF_TYPE,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util.hass_dict import HassKey

from .const import (
    _LOGGER,
    ATTR_ADDRESS,
    ATTR_HUB,
    ATTR_SLAVE,
    ATTR_UNIT,
    ATTR_VALUE,
    CALL_TYPE_COIL,
    CALL_TYPE_DISCRETE,
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_REGISTER_INPUT,
    CALL_TYPE_WRITE_COIL,
    CALL_TYPE_WRITE_COILS,
    CALL_TYPE_WRITE_REGISTER,
    CALL_TYPE_WRITE_REGISTERS,
    CONF_BAUDRATE,
    CONF_BYTESIZE,
    CONF_MSG_WAIT,
    CONF_PARITY,
    CONF_STOPBITS,
    DEFAULT_DELAY,
    DEFAULT_HUB,
    DEFAULT_TIMEOUT,
    DEVICE_ID,
    DOMAIN,
    RTUOVERTCP,
    SERIAL,
    SERVICE_RESTART,
    SERVICE_STOP,
    SERVICE_WRITE_COIL,
    SERVICE_WRITE_REGISTER,
    SIGNAL_STOP_ENTITY,
    TCP,
    UDP,
)

DATA_MODBUS_HUBS: HassKey[dict[str, ModbusHub]] = HassKey(DOMAIN)

PRIMARY_RECONNECT_DELAY = 60

ConfEntry = namedtuple("ConfEntry", "call_type attr func_name value_attr_name")  # noqa: PYI024
RunEntry = namedtuple("RunEntry", "attr func value_attr_name")  # noqa: PYI024
PB_CALL = [
    ConfEntry(
        CALL_TYPE_COIL,
        "bits",
        "read_coils",
        "count",
    ),
    ConfEntry(
        CALL_TYPE_DISCRETE,
        "bits",
        "read_discrete_inputs",
        "count",
    ),
    ConfEntry(
        CALL_TYPE_REGISTER_HOLDING,
        "registers",
        "read_holding_registers",
        "count",
    ),
    ConfEntry(
        CALL_TYPE_REGISTER_INPUT,
        "registers",
        "read_input_registers",
        "count",
    ),
    ConfEntry(
        CALL_TYPE_WRITE_COIL,
        "bits",
        "write_coil",
        "value",
    ),
    ConfEntry(
        CALL_TYPE_WRITE_COILS,
        "count",
        "write_coils",
        "values",
    ),
    ConfEntry(
        CALL_TYPE_WRITE_REGISTER,
        "registers",
        "write_register",
        "value",
    ),
    ConfEntry(
        CALL_TYPE_WRITE_REGISTERS,
        "count",
        "write_registers",
        "values",
    ),
]


_PB_CLASS = {
    SERIAL: AsyncModbusSerialClient,
    TCP: AsyncModbusTcpClient,
    UDP: AsyncModbusUdpClient,
    RTUOVERTCP: AsyncModbusTcpClient,
}


def build_pb_client_args(
    client_config: dict[str, Any], *, timeout_override: float | None = None, retries: int = 3
) -> tuple[type, dict[str, Any]]:
    """Build pymodbus client class and keyword parameters from hub config."""
    config_type = client_config[CONF_TYPE]
    timeout = (
        timeout_override
        if timeout_override is not None
        else client_config.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)
    )
    pb_params: dict[str, Any] = {
        "port": client_config[CONF_PORT],
        "timeout": timeout,
        "retries": retries,
    }
    if config_type == SERIAL:
        if client_config[CONF_METHOD] == "ascii":
            pb_params["framer"] = FramerType.ASCII
        else:
            pb_params["framer"] = FramerType.RTU
        pb_params.update(
            {
                "baudrate": client_config[CONF_BAUDRATE],
                "stopbits": client_config[CONF_STOPBITS],
                "bytesize": client_config[CONF_BYTESIZE],
                "parity": client_config[CONF_PARITY],
            }
        )
    else:
        pb_params["host"] = client_config[CONF_HOST]
        if config_type == RTUOVERTCP:
            pb_params["framer"] = FramerType.RTU
        else:
            pb_params["framer"] = FramerType.SOCKET
    return _PB_CLASS[config_type], pb_params


async def async_test_connection(client_config: dict[str, Any]) -> bool:
    """Test whether a Modbus hub connection can be established."""
    timeout = min(float(client_config.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)), 5.0)
    client_cls, pb_params = build_pb_client_args(
        client_config, timeout_override=timeout, retries=1
    )
    client = client_cls(**pb_params)
    try:
        return bool(await asyncio.wait_for(client.connect(), timeout=timeout + 1.0))
    except (ModbusException, OSError, TimeoutError):
        return False
    finally:
        try:
            client.close()
        except ModbusException:
            pass


def async_register_services(hass: HomeAssistant) -> None:
    """Register HANbus domain services."""
    hass.data.setdefault(DATA_MODBUS_HUBS, {})

    async def async_stop_modbus(event: Event) -> None:
        """Stop all active Modbus hubs on Home Assistant stop."""
        for client in list(hass.data.get(DATA_MODBUS_HUBS, {}).values()):
            await client.async_close()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, async_stop_modbus)

    def _resolve_hub(hub_name: str) -> ModbusHub:
        hubs = hass.data.get(DATA_MODBUS_HUBS, {})
        if hub_name in hubs:
            return hubs[hub_name]
        if len(hubs) == 1 and hub_name == DEFAULT_HUB:
            return next(iter(hubs.values()))
        raise ServiceValidationError(f"Unknown HANbus hub: {hub_name}")

    def _get_service_call_details(
        service: ServiceCall,
    ) -> tuple[ModbusHub, int, int]:
        """Return the details required to process the service call."""
        device_address = service.data.get(ATTR_SLAVE, service.data.get(ATTR_UNIT, 1))
        address = service.data[ATTR_ADDRESS]
        hub = _resolve_hub(service.data[ATTR_HUB])
        return (hub, device_address, address)

    async def async_write_register(service: ServiceCall) -> None:
        """Write Modbus registers."""
        hub, device_address, address = _get_service_call_details(service)

        value = service.data[ATTR_VALUE]
        if isinstance(value, list):
            await hub.async_pb_call(
                device_address, address, value, CALL_TYPE_WRITE_REGISTERS
            )
        else:
            await hub.async_pb_call(
                device_address, address, value, CALL_TYPE_WRITE_REGISTER
            )

    async def async_write_coil(service: ServiceCall) -> None:
        """Write Modbus coil."""
        hub, device_address, address = _get_service_call_details(service)

        state = service.data[ATTR_STATE]

        if isinstance(state, list):
            await hub.async_pb_call(
                device_address, address, state, CALL_TYPE_WRITE_COILS
            )
        else:
            await hub.async_pb_call(
                device_address, address, state, CALL_TYPE_WRITE_COIL
            )

    for x_write in (
        (SERVICE_WRITE_REGISTER, async_write_register, ATTR_VALUE, cv.positive_int),
        (SERVICE_WRITE_COIL, async_write_coil, ATTR_STATE, cv.boolean),
    ):
        if not hass.services.has_service(DOMAIN, x_write[0]):
            hass.services.async_register(
                DOMAIN,
                x_write[0],
                x_write[1],
                schema=vol.Schema(
                    {
                        vol.Optional(ATTR_HUB, default=DEFAULT_HUB): cv.string,
                        vol.Exclusive(ATTR_SLAVE, "unit"): cv.positive_int,
                        vol.Exclusive(ATTR_UNIT, "unit"): cv.positive_int,
                        vol.Required(ATTR_ADDRESS): cv.positive_int,
                        vol.Required(x_write[2]): vol.Any(
                            cv.positive_int, vol.All(cv.ensure_list, [x_write[3]])
                        ),
                    }
                ),
            )

    async def async_stop_hub(service: ServiceCall) -> None:
        """Stop Modbus hub."""
        hub = _resolve_hub(service.data[ATTR_HUB])
        async_dispatcher_send(hass, f"{SIGNAL_STOP_ENTITY}_{hub.name}")
        await hub.async_close()

    if not hass.services.has_service(DOMAIN, SERVICE_STOP):
        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP,
            async_stop_hub,
            schema=vol.Schema({vol.Optional(ATTR_HUB, default=DEFAULT_HUB): cv.string}),
        )

    async def async_restart_hub(service: ServiceCall) -> None:
        """Restart Modbus hub."""
        hub = _resolve_hub(service.data[ATTR_HUB])
        if hub.entry_id:
            await hass.config_entries.async_reload(hub.entry_id)
        else:
            await hub.async_restart()

    if not hass.services.has_service(DOMAIN, SERVICE_RESTART):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RESTART,
            async_restart_hub,
            schema=vol.Schema({vol.Optional(ATTR_HUB, default=DEFAULT_HUB): cv.string}),
        )


class ModbusHub:
    """Thread safe wrapper class for pymodbus."""

    def __init__(
        self,
        hass: HomeAssistant,
        client_config: dict[str, Any],
        *,
        entry_id: str | None = None,
    ) -> None:
        """Initialize the Modbus hub."""

        # generic configuration
        self._client: (
            AsyncModbusSerialClient | AsyncModbusTcpClient | AsyncModbusUdpClient | None
        ) = None
        self._lock = asyncio.Lock()
        self.event_connected = asyncio.Event()
        self.hass = hass
        self.entry_id = entry_id
        self.device: DeviceEntry | None = None
        self.name = client_config[CONF_NAME]
        self.config_type = client_config[CONF_TYPE]
        self._config_type = self.config_type
        self.config_delay = client_config.get(CONF_DELAY, DEFAULT_DELAY)
        self._pb_request: dict[str, RunEntry] = {}
        self._connect_task: asyncio.Task | None = None
        self._last_log_error: str = ""
        self._pb_client_cls, self._pb_params = build_pb_client_args(client_config)

        if client_config.get(CONF_MSG_WAIT):
            self._msg_wait = client_config[CONF_MSG_WAIT] / 1000
        elif self._config_type == SERIAL:
            self._msg_wait = 30 / 1000
        else:
            self._msg_wait = 0

    def _log_error(self, text: str) -> None:
        if text == self._last_log_error:
            return
        self._last_log_error = text
        log_text = f"Pymodbus: {self.name}: {text}"
        _LOGGER.error(log_text)

    async def async_pb_connect(self) -> None:
        """Connect to device, async."""
        while True:
            try:
                if await self._client.connect():  # type: ignore[union-attr]
                    _LOGGER.info(f"modbus {self.name} communication open")
                    break
            except (ModbusException, OSError, TimeoutError) as exception_error:
                self._log_error(
                    f"{self.name} connect failed, please check your configuration ({exception_error!s})"
                )
            _LOGGER.info(
                f"modbus {self.name} connect NOT a success ! retrying in {PRIMARY_RECONNECT_DELAY} seconds"
            )
            await asyncio.sleep(PRIMARY_RECONNECT_DELAY)

        if self.config_delay:
            await asyncio.sleep(self.config_delay)
        self.config_delay = 0
        self.event_connected.set()

    async def async_setup(self) -> bool:
        """Set up pymodbus client."""
        try:
            self._client = self._pb_client_cls(**self._pb_params)
        except (ModbusException, OSError) as exception_error:
            self._log_error(str(exception_error))
            return False

        for entry in PB_CALL:
            func = getattr(self._client, entry.func_name)
            self._pb_request[entry.call_type] = RunEntry(
                entry.attr, func, entry.value_attr_name
            )

        self._connect_task = self.hass.async_create_background_task(
            self.async_pb_connect(), "modbus-connect"
        )
        return True

    async def async_restart(self) -> None:
        """Reconnect client."""
        if self._client:
            await self.async_close()

        await self.async_setup()

    async def async_close(self) -> None:
        """Disconnect client."""
        self.event_connected.set()
        if self._connect_task and not self._connect_task.done():
            self._connect_task.cancel()

        if self._client:
            try:
                self._client.close()
            except ModbusException as exception_error:
                self._log_error(str(exception_error))
            self._client = None
            _LOGGER.info(f"modbus {self.name} communication closed")

    async def low_level_pb_call(
        self, slave: int | None, address: int, value: int | list[int], use_call: str
    ) -> ModbusPDU | None:
        """Call sync. pymodbus."""
        kwargs: dict[str, Any] = (
            {DEVICE_ID: slave} if slave is not None else {DEVICE_ID: 1}
        )
        entry = self._pb_request[use_call]

        if use_call in {"write_registers", "write_coils"}:
            if not isinstance(value, list):
                value = [value]

        kwargs[entry.value_attr_name] = value
        try:
            result: ModbusPDU = await entry.func(address, **kwargs)
        except ModbusException as exception_error:
            error = f"Error: device: {slave} address: {address} -> {exception_error!s}"
            self._log_error(error)
            return None
        if not result:
            error = (
                f"Error: device: {slave} address: {address} -> pymodbus returned None"
            )
            self._log_error(error)
            return None
        if not hasattr(result, entry.attr):
            error = f"Error: device: {slave} address: {address} -> {result!s}"
            self._log_error(error)
            return None
        if result.isError():
            error = f"Error: device: {slave} address: {address} -> pymodbus returned isError True"
            self._log_error(error)
            return None
        # A success ends the error streak, so the next failure is logged again.
        self._last_log_error = ""
        return result

    async def async_pb_call(
        self,
        unit: int | None,
        address: int,
        value: int | list[int],
        use_call: str,
    ) -> ModbusPDU | None:
        """Convert async to sync pymodbus call."""
        if not self._client:
            return None
        async with self._lock:
            result = await self.low_level_pb_call(unit, address, value, use_call)
            if self._msg_wait:
                # small delay until next request/response
                await asyncio.sleep(self._msg_wait)
            return result
