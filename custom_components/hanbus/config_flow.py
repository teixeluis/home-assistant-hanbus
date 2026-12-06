"""Config flow, options flow, and subentry flows for HANbus integration."""

from __future__ import annotations

import copy
from typing import Any

import voluptuous as vol

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import (
    CONF_STATE_CLASS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.components.switch import SwitchDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_ADDRESS,
    CONF_COMMAND_OFF,
    CONF_COMMAND_ON,
    CONF_COUNT,
    CONF_DELAY,
    CONF_DEVICE_CLASS,
    CONF_HOST,
    CONF_METHOD,
    CONF_NAME,
    CONF_OFFSET,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SLAVE,
    CONF_STRUCTURE,
    CONF_TIMEOUT,
    CONF_TYPE,
    CONF_UNIQUE_ID,
    CONF_UNIT_OF_MEASUREMENT,
    Platform,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    CALL_TYPE_COIL,
    CALL_TYPE_DISCRETE,
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_REGISTER_INPUT,
    CALL_TYPE_X_COILS,
    CALL_TYPE_X_REGISTER_HOLDINGS,
    CONF_BAUDRATE,
    CONF_BYTESIZE,
    CONF_CONVERSION,
    CONF_DATA_TYPE,
    CONF_DEVICE_ADDRESS,
    CONF_INPUT_TYPE,
    CONF_MAX_VALUE,
    CONF_MIN_VALUE,
    CONF_MSG_WAIT,
    CONF_NAN_VALUE,
    CONF_PARITY,
    CONF_PRECISION,
    CONF_SCALE,
    CONF_SLAVE_COUNT,
    CONF_STATE_OFF,
    CONF_STATE_ON,
    CONF_STOPBITS,
    CONF_SWAP,
    CONF_SWAP_BYTE,
    CONF_SWAP_WORD,
    CONF_SWAP_WORD_BYTE,
    CONF_VERIFY,
    CONF_VIRTUAL_COUNT,
    CONF_WRITE_TYPE,
    CONF_ZERO_SUPPRESS,
    DEFAULT_BAUDRATE,
    DEFAULT_BYTESIZE,
    DEFAULT_DELAY,
    DEFAULT_HUB,
    DEFAULT_METHOD,
    DEFAULT_MSG_WAIT,
    DEFAULT_PARITY,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE,
    DEFAULT_STOPBITS,
    DEFAULT_TIMEOUT,
    DOMAIN,
    PLATFORMS,
    RTUOVERTCP,
    SERIAL,
    TCP,
    UDP,
    Conversion,
    DataType,
)
from .modbus import async_test_connection
from .default_sensors import DEFAULT_SENSORS
from .validators import nan_validator, struct_validator

SECTION_ADVANCED = "advanced"
SECTION_VERIFY = "verify"

CONF_VERIFY_ENABLED = "verify_enabled"
CONF_ADD_DEFAULT_SENSORS = "add_default_sensors"

CONNECTION_TYPES = [TCP, UDP, RTUOVERTCP, SERIAL]
SERIAL_METHODS = ["rtu", "ascii"]
SERIAL_BAUDRATES = ["1200", "2400", "4800", "9600", "19200", "38400", "57600", "115200"]
SERIAL_BYTESIZES = ["5", "6", "7", "8"]
SERIAL_PARITIES = ["N", "E", "O"]
SERIAL_STOPBITS = ["1", "2"]

REGISTER_INPUT_TYPES = [CALL_TYPE_REGISTER_HOLDING, CALL_TYPE_REGISTER_INPUT]
BINARY_INPUT_TYPES = [
    CALL_TYPE_COIL,
    CALL_TYPE_DISCRETE,
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_REGISTER_INPUT,
]
TOGGLE_WRITE_TYPES = [
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_COIL,
    CALL_TYPE_X_COILS,
    CALL_TYPE_X_REGISTER_HOLDINGS,
]
VERIFY_INPUT_TYPES = [
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_DISCRETE,
    CALL_TYPE_REGISTER_INPUT,
    CALL_TYPE_COIL,
    CALL_TYPE_X_COILS,
    CALL_TYPE_X_REGISTER_HOLDINGS,
]
DATA_TYPE_OPTIONS = [dt.value for dt in DataType]
CONVERSION_OPTIONS = [conv.value for conv in Conversion]
SWAP_OPTIONS = [CONF_SWAP_BYTE, CONF_SWAP_WORD, CONF_SWAP_WORD_BYTE]

SENSOR_ADVANCED_KEYS = {
    CONF_SWAP,
    CONF_VIRTUAL_COUNT,
    CONF_MIN_VALUE,
    CONF_MAX_VALUE,
    CONF_NAN_VALUE,
    CONF_ZERO_SUPPRESS,
    CONF_UNIQUE_ID,
}
BINARY_ADVANCED_KEYS = {CONF_VIRTUAL_COUNT, CONF_UNIQUE_ID}

INT_FIELDS = {
    CONF_PORT,
    CONF_DELAY,
    CONF_TIMEOUT,
    CONF_MSG_WAIT,
    CONF_BAUDRATE,
    CONF_BYTESIZE,
    CONF_STOPBITS,
    CONF_ADDRESS,
    CONF_SLAVE,
    CONF_COUNT,
    CONF_SCAN_INTERVAL,
    CONF_PRECISION,
    CONF_VIRTUAL_COUNT,
    CONF_COMMAND_ON,
    CONF_COMMAND_OFF,
}

FLOAT_FIELDS = {
    CONF_SCALE,
    CONF_OFFSET,
    CONF_MIN_VALUE,
    CONF_MAX_VALUE,
    CONF_ZERO_SUPPRESS,
}

def _int_box(min_val: int = 0, max_val: int = 65535) -> selector.NumberSelector:
    """Create an integer number box selector."""
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=min_val,
            max=max_val,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _float_box(min_val: float | None = None) -> selector.NumberSelector:
    """Create an unrestricted or bounded float number box selector."""
    kwargs: dict[str, Any] = {
        "step": "any",
        "mode": selector.NumberSelectorMode.BOX,
    }
    if min_val is not None:
        kwargs["min"] = min_val
    return selector.NumberSelector(selector.NumberSelectorConfig(**kwargs))


def _dropdown(
    options: list[str],
    *,
    custom_value: bool = False,
    sort: bool = False,
    translation_key: str | None = None,
) -> selector.SelectSelector:
    """Create a dropdown select selector."""
    config = selector.SelectSelectorConfig(
        options=options,
        mode=selector.SelectSelectorMode.DROPDOWN,
        custom_value=custom_value,
        sort=sort,
    )
    if translation_key is not None:
        config["translation_key"] = translation_key
    return selector.SelectSelector(config)


def _coerce_and_clean(
    raw: dict[str, Any], *, keep_int_port: bool = True
) -> dict[str, Any]:
    """Strip empty optional values and coerce numeric selector outputs."""
    cleaned: dict[str, Any] = {}
    for key, val in raw.items():
        if val is None or val == "":
            continue
        if key in INT_FIELDS:
            if key == CONF_PORT and not keep_int_port:
                cleaned[key] = str(val)
            else:
                cleaned[key] = int(val)
        elif key in FLOAT_FIELDS:
            cleaned[key] = float(val)
        else:
            cleaned[key] = val
    return cleaned


def _parse_int_list_str(raw: str | list[int]) -> list[int]:
    """Parse a comma-separated string of non-negative integers into a list."""
    if isinstance(raw, list):
        return [int(x) for x in raw]
    parts = [part.strip() for part in str(raw).split(",") if part.strip()]
    if not parts:
        raise ValueError("Empty integer list")
    values = [int(part) for part in parts]
    if any(v < 0 for v in values):
        raise ValueError("Values must be non-negative")
    return values


def _format_int_list(value: Any) -> str:
    """Format an int or list of ints into a comma-separated string."""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def _hub_endpoint_key(data: dict[str, Any]) -> str:
    """Return a canonical endpoint key for duplicate hub detection."""
    if data.get(CONF_TYPE) == SERIAL:
        return str(data[CONF_PORT])
    return f"{data[CONF_HOST]}_{data[CONF_PORT]}"


def _hub_options_schema() -> vol.Schema:
    """Return schema for hub communication/timing options."""
    return vol.Schema(
        {
            vol.Optional(CONF_DELAY, default=DEFAULT_DELAY): _int_box(0, 600),
            vol.Optional(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): _int_box(1, 120),
            vol.Optional(CONF_MSG_WAIT, default=DEFAULT_MSG_WAIT): _int_box(
                0, 60000
            ),
        }
    )


def _hub_options_from_input(cleaned: dict[str, Any]) -> dict[str, Any]:
    """Build hub timing options from cleaned form input, falling back to defaults."""
    return {
        CONF_DELAY: cleaned.get(CONF_DELAY, DEFAULT_DELAY),
        CONF_TIMEOUT: cleaned.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
        CONF_MSG_WAIT: cleaned.get(CONF_MSG_WAIT, DEFAULT_MSG_WAIT),
    }


def _default_sensor_subentries() -> list[ConfigSubentryData]:
    """Return the baseline E-Redes sensor subentries for a new hub."""
    return [
        ConfigSubentryData(
            data=dict(sensor),
            subentry_type=Platform.SENSOR.value,
            title=sensor[CONF_NAME],
            unique_id=None,
        )
        for sensor in DEFAULT_SENSORS
    ]


def _network_schema(include_options: bool) -> vol.Schema:
    """Return schema for TCP/UDP/RTUoverTCP hub parameters."""
    fields: dict[Any, Any] = {
        vol.Required(CONF_HOST): selector.TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_PORT): _int_box(1, 65535),
    }
    if include_options:
        fields.update(_hub_options_schema().schema)
    return vol.Schema(fields)


def _serial_schema(include_options: bool) -> vol.Schema:
    """Return schema for serial hub parameters."""
    fields: dict[Any, Any] = {
        vol.Required(CONF_PORT): selector.TextSelector(),
        vol.Required(CONF_METHOD, default=DEFAULT_METHOD): _dropdown(SERIAL_METHODS),
        vol.Required(CONF_BAUDRATE, default=str(DEFAULT_BAUDRATE)): _dropdown(
            SERIAL_BAUDRATES, custom_value=True
        ),
        vol.Required(CONF_BYTESIZE, default=str(DEFAULT_BYTESIZE)): _dropdown(
            SERIAL_BYTESIZES
        ),
        vol.Required(CONF_PARITY, default=DEFAULT_PARITY): _dropdown(SERIAL_PARITIES),
        vol.Required(CONF_STOPBITS, default=str(DEFAULT_STOPBITS)): _dropdown(
            SERIAL_STOPBITS
        ),
    }
    if include_options:
        fields.update(_hub_options_schema().schema)
    return vol.Schema(fields)


def _sensor_schema() -> vol.Schema:
    """Return schema for configuring an arbitrary Modbus/HANbus sensor."""
    return vol.Schema(
        {
            vol.Required(CONF_NAME): selector.TextSelector(),
            vol.Required(CONF_ADDRESS): _int_box(0, 65535),
            vol.Optional(CONF_SLAVE, default=DEFAULT_SLAVE): _int_box(0, 255),
            vol.Optional(CONF_INPUT_TYPE, default=CALL_TYPE_REGISTER_HOLDING): _dropdown(
                REGISTER_INPUT_TYPES
            ),
            vol.Optional(CONF_DATA_TYPE, default=DataType.INT16.value): _dropdown(
                DATA_TYPE_OPTIONS
            ),
            vol.Optional(CONF_COUNT): _int_box(1, 128),
            vol.Optional(CONF_STRUCTURE): selector.TextSelector(),
            vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): _int_box(
                0, 86400
            ),
            vol.Optional(CONF_UNIT_OF_MEASUREMENT): selector.TextSelector(),
            vol.Optional(CONF_DEVICE_CLASS): _dropdown(
                [dc.value for dc in SensorDeviceClass], custom_value=True, sort=True
            ),
            vol.Optional(CONF_STATE_CLASS): _dropdown(
                [sc.value for sc in SensorStateClass], sort=True
            ),
            vol.Optional(CONF_PRECISION): _int_box(0, 10),
            vol.Optional(CONF_SCALE, default=1.0): _float_box(),
            vol.Optional(CONF_OFFSET, default=0.0): _float_box(),
            vol.Optional(CONF_CONVERSION, default=Conversion.NONE.value): _dropdown(
                CONVERSION_OPTIONS, translation_key=CONF_CONVERSION
            ),
            vol.Required(SECTION_ADVANCED): section(
                vol.Schema(
                    {
                        vol.Optional(CONF_SWAP): _dropdown(SWAP_OPTIONS),
                        vol.Optional(CONF_VIRTUAL_COUNT): _int_box(1, 100),
                        vol.Optional(CONF_MIN_VALUE): _float_box(),
                        vol.Optional(CONF_MAX_VALUE): _float_box(),
                        vol.Optional(CONF_NAN_VALUE): selector.TextSelector(),
                        vol.Optional(CONF_ZERO_SUPPRESS): _float_box(0.0),
                        vol.Optional(CONF_UNIQUE_ID): selector.TextSelector(),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _binary_sensor_schema() -> vol.Schema:
    """Return schema for configuring a binary sensor."""
    return vol.Schema(
        {
            vol.Required(CONF_NAME): selector.TextSelector(),
            vol.Required(CONF_ADDRESS): _int_box(0, 65535),
            vol.Optional(CONF_SLAVE, default=DEFAULT_SLAVE): _int_box(0, 255),
            vol.Optional(CONF_INPUT_TYPE, default=CALL_TYPE_COIL): _dropdown(
                BINARY_INPUT_TYPES
            ),
            vol.Optional(CONF_DEVICE_CLASS): _dropdown(
                [dc.value for dc in BinarySensorDeviceClass],
                custom_value=True,
                sort=True,
            ),
            vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): _int_box(
                0, 86400
            ),
            vol.Required(SECTION_ADVANCED): section(
                vol.Schema(
                    {
                        vol.Optional(CONF_VIRTUAL_COUNT): _int_box(1, 100),
                        vol.Optional(CONF_UNIQUE_ID): selector.TextSelector(),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _switch_schema() -> vol.Schema:
    """Return schema for switch subentries."""
    fields: dict[Any, Any] = {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Required(CONF_ADDRESS): _int_box(0, 65535),
        vol.Optional(CONF_SLAVE, default=DEFAULT_SLAVE): _int_box(0, 255),
        vol.Optional(CONF_WRITE_TYPE, default=CALL_TYPE_REGISTER_HOLDING): _dropdown(
            TOGGLE_WRITE_TYPES
        ),
        vol.Optional(CONF_COMMAND_ON, default=1): _int_box(0, 65535),
        vol.Optional(CONF_COMMAND_OFF, default=0): _int_box(0, 65535),
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): _int_box(
            0, 86400
        ),
    }
    fields[vol.Optional(CONF_DEVICE_CLASS)] = _dropdown(
        [dc.value for dc in SwitchDeviceClass], custom_value=True, sort=True
    )
    fields[vol.Optional(CONF_UNIQUE_ID)] = selector.TextSelector()
    fields[vol.Required(SECTION_VERIFY)] = section(
        vol.Schema(
            {
                vol.Optional(CONF_VERIFY_ENABLED, default=False): selector.BooleanSelector(),
                vol.Optional(CONF_ADDRESS): _int_box(0, 65535),
                vol.Optional(CONF_INPUT_TYPE): _dropdown(VERIFY_INPUT_TYPES),
                vol.Optional(CONF_STATE_ON): selector.TextSelector(),
                vol.Optional(CONF_STATE_OFF): selector.TextSelector(),
                vol.Optional(CONF_DELAY, default=0): _int_box(0, 600),
            }
        ),
        {"collapsed": True},
    )
    return vol.Schema(fields)


class HanbusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HANbus."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize config flow state."""
        self._hub_step_data: dict[str, Any] = {}
        self._add_default_sensors: bool = True

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the options flow."""
        return HanbusOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the subentry types supported by HANbus."""
        return {
            Platform.SENSOR.value: SensorSubentryFlow,
            Platform.BINARY_SENSOR.value: BinarySensorSubentryFlow,
            Platform.SWITCH.value: SwitchSubentryFlow,
        }

    def _find_duplicate_hub(
        self,
        *,
        name: str | None = None,
        endpoint_key: str | None = None,
        exclude_entry_id: str | None = None,
    ) -> str | None:
        """Check existing config entries for duplicate hub name or endpoint."""
        for entry in self._async_current_entries():
            if exclude_entry_id and entry.entry_id == exclude_entry_id:
                continue
            if name and entry.data.get(CONF_NAME) == name:
                return "duplicate_hub_name"
            if endpoint_key and _hub_endpoint_key(dict(entry.data)) == endpoint_key:
                return "already_configured"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step: hub name and connection type."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            conn_type = user_input[CONF_TYPE]
            if not name:
                errors[CONF_NAME] = "invalid_hub_name"
            elif dup_err := self._find_duplicate_hub(name=name):
                errors[CONF_NAME] = dup_err
            else:
                self._hub_step_data = {CONF_NAME: name, CONF_TYPE: conn_type}
                self._add_default_sensors = user_input.get(
                    CONF_ADD_DEFAULT_SENSORS, True
                )
                if conn_type == SERIAL:
                    return await self.async_step_serial()
                return await self.async_step_network()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_HUB): selector.TextSelector(),
                vol.Required(CONF_TYPE, default=TCP): _dropdown(CONNECTION_TYPES),
                vol.Optional(
                    CONF_ADD_DEFAULT_SENSORS, default=True
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    def _create_hub_entry(
        self, data: dict[str, Any], options: dict[str, Any]
    ) -> ConfigFlowResult:
        """Create the hub entry, with the baseline sensors if requested."""
        return self.async_create_entry(
            title=data[CONF_NAME],
            data=data,
            options=options,
            subentries=(
                _default_sensor_subentries() if self._add_default_sensors else []
            ),
        )

    async def async_step_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle TCP/UDP/RTUoverTCP hub configuration."""
        errors: dict[str, str] = {}
        if user_input is not None:
            cleaned = _coerce_and_clean(user_input, keep_int_port=True)
            data = {
                **self._hub_step_data,
                CONF_HOST: cleaned[CONF_HOST].strip(),
                CONF_PORT: cleaned[CONF_PORT],
            }
            options = _hub_options_from_input(cleaned)

            if dup_err := self._find_duplicate_hub(endpoint_key=_hub_endpoint_key(data)):
                errors["base"] = dup_err
            elif not await async_test_connection({**data, **options}):
                errors["base"] = "cannot_connect"
            else:
                return self._create_hub_entry(data, options)

        return self.async_show_form(
            step_id="network",
            data_schema=_network_schema(include_options=True),
            errors=errors,
            description_placeholders={"name": self._hub_step_data[CONF_NAME]},
        )

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle serial hub configuration."""
        errors: dict[str, str] = {}
        if user_input is not None:
            cleaned = _coerce_and_clean(user_input, keep_int_port=False)
            data = {
                **self._hub_step_data,
                CONF_PORT: cleaned[CONF_PORT].strip(),
                CONF_METHOD: cleaned[CONF_METHOD],
                CONF_BAUDRATE: cleaned[CONF_BAUDRATE],
                CONF_BYTESIZE: cleaned[CONF_BYTESIZE],
                CONF_PARITY: cleaned[CONF_PARITY],
                CONF_STOPBITS: cleaned[CONF_STOPBITS],
            }
            options = _hub_options_from_input(cleaned)

            if dup_err := self._find_duplicate_hub(endpoint_key=_hub_endpoint_key(data)):
                errors["base"] = dup_err
            elif not await async_test_connection({**data, **options}):
                errors["base"] = "cannot_connect"
            else:
                return self._create_hub_entry(data, options)

        return self.async_show_form(
            step_id="serial",
            data_schema=_serial_schema(include_options=True),
            errors=errors,
            description_placeholders={"name": self._hub_step_data[CONF_NAME]},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of hub name and connection type."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            conn_type = user_input[CONF_TYPE]
            if not name:
                errors[CONF_NAME] = "invalid_hub_name"
            elif dup_err := self._find_duplicate_hub(
                name=name, exclude_entry_id=reconfigure_entry.entry_id
            ):
                errors[CONF_NAME] = dup_err
            else:
                self._hub_step_data = {CONF_NAME: name, CONF_TYPE: conn_type}
                if conn_type == SERIAL:
                    return await self.async_step_reconfigure_serial()
                return await self.async_step_reconfigure_network()

        schema = self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(CONF_NAME): selector.TextSelector(),
                    vol.Required(CONF_TYPE): _dropdown(CONNECTION_TYPES),
                }
            ),
            reconfigure_entry.data,
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_reconfigure_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of TCP/UDP/RTUoverTCP hub settings."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            cleaned = _coerce_and_clean(user_input, keep_int_port=True)
            new_data = {
                **self._hub_step_data,
                CONF_HOST: cleaned[CONF_HOST].strip(),
                CONF_PORT: cleaned[CONF_PORT],
            }
            if dup_err := self._find_duplicate_hub(
                endpoint_key=_hub_endpoint_key(new_data),
                exclude_entry_id=reconfigure_entry.entry_id,
            ):
                errors["base"] = dup_err
            elif not await async_test_connection({**reconfigure_entry.options, **new_data}):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    title=new_data[CONF_NAME],
                    data=new_data,
                )

        suggested = (
            dict(reconfigure_entry.data)
            if reconfigure_entry.data.get(CONF_TYPE) != SERIAL
            else {}
        )
        schema = self.add_suggested_values_to_schema(
            _network_schema(include_options=False), suggested
        )
        return self.async_show_form(
            step_id="reconfigure_network",
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": self._hub_step_data[CONF_NAME]},
        )

    async def async_step_reconfigure_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of serial hub settings."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            cleaned = _coerce_and_clean(user_input, keep_int_port=False)
            new_data = {
                **self._hub_step_data,
                CONF_PORT: cleaned[CONF_PORT].strip(),
                CONF_METHOD: cleaned[CONF_METHOD],
                CONF_BAUDRATE: cleaned[CONF_BAUDRATE],
                CONF_BYTESIZE: cleaned[CONF_BYTESIZE],
                CONF_PARITY: cleaned[CONF_PARITY],
                CONF_STOPBITS: cleaned[CONF_STOPBITS],
            }
            if dup_err := self._find_duplicate_hub(
                endpoint_key=_hub_endpoint_key(new_data),
                exclude_entry_id=reconfigure_entry.entry_id,
            ):
                errors["base"] = dup_err
            elif not await async_test_connection({**reconfigure_entry.options, **new_data}):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    title=new_data[CONF_NAME],
                    data=new_data,
                )

        suggested: dict[str, Any] = {}
        if reconfigure_entry.data.get(CONF_TYPE) == SERIAL:
            suggested = {
                **reconfigure_entry.data,
                CONF_BAUDRATE: str(reconfigure_entry.data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)),
                CONF_BYTESIZE: str(reconfigure_entry.data.get(CONF_BYTESIZE, DEFAULT_BYTESIZE)),
                CONF_STOPBITS: str(reconfigure_entry.data.get(CONF_STOPBITS, DEFAULT_STOPBITS)),
            }
        schema = self.add_suggested_values_to_schema(
            _serial_schema(include_options=False), suggested
        )
        return self.async_show_form(
            step_id="reconfigure_serial",
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": self._hub_step_data[CONF_NAME]},
        )

    async def async_step_import(
        self, import_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Import a hub and its entities from legacy configuration.yaml."""
        hub_name = import_data.get(CONF_NAME, DEFAULT_HUB)
        conn_type = import_data[CONF_TYPE]

        if conn_type == SERIAL:
            data: dict[str, Any] = {
                CONF_NAME: hub_name,
                CONF_TYPE: SERIAL,
                CONF_PORT: str(import_data[CONF_PORT]),
                CONF_METHOD: import_data[CONF_METHOD],
                CONF_BAUDRATE: int(import_data[CONF_BAUDRATE]),
                CONF_BYTESIZE: int(import_data[CONF_BYTESIZE]),
                CONF_PARITY: import_data[CONF_PARITY],
                CONF_STOPBITS: int(import_data[CONF_STOPBITS]),
            }
        else:
            data = {
                CONF_NAME: hub_name,
                CONF_TYPE: conn_type,
                CONF_HOST: import_data[CONF_HOST],
                CONF_PORT: int(import_data[CONF_PORT]),
            }

        if self._find_duplicate_hub(
            name=hub_name, endpoint_key=_hub_endpoint_key(data)
        ):
            return self.async_abort(reason="already_configured")

        options: dict[str, Any] = {
            CONF_DELAY: int(import_data.get(CONF_DELAY, DEFAULT_DELAY)),
            CONF_TIMEOUT: int(import_data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)),
        }
        if CONF_MSG_WAIT in import_data and import_data[CONF_MSG_WAIT] is not None:
            options[CONF_MSG_WAIT] = int(import_data[CONF_MSG_WAIT])

        subentries: list[ConfigSubentryData] = []
        for platform, conf_key in PLATFORMS:
            for entity_conf in import_data.get(conf_key, []):
                entity_data = _strip_computed_fields(platform, entity_conf)
                subentries.append(
                    ConfigSubentryData(
                        data=entity_data,
                        subentry_type=platform.value,
                        title=entity_data[CONF_NAME],
                        unique_id=None,
                    )
                )

        return self.async_create_entry(
            title=hub_name,
            data=data,
            options=options,
            subentries=subentries,
        )


def _strip_computed_fields(
    platform: Platform, entity_conf: dict[str, Any]
) -> dict[str, Any]:
    """Strip validator-computed fields before storing an entity in subentry data."""
    data = copy.deepcopy(dict(entity_conf))
    if platform == Platform.SENSOR:
        data_type = data.get(CONF_DATA_TYPE, DataType.INT16.value)
        if hasattr(data_type, "value"):
            data_type = data_type.value
            data[CONF_DATA_TYPE] = data_type
        if data_type != DataType.CUSTOM.value:
            data.pop(CONF_STRUCTURE, None)
            if data_type != DataType.STRING.value:
                data.pop(CONF_COUNT, None)
        if data.get(CONF_SWAP) is None:
            data.pop(CONF_SWAP, None)
    return data


def _validate_conversion(cleaned: dict[str, Any], errors: dict[str, str]) -> None:
    """Check the value conversion fits the rest of the sensor configuration."""
    if cleaned.get(CONF_CONVERSION, Conversion.NONE) == Conversion.NONE:
        cleaned.pop(CONF_CONVERSION, None)
        return
    if cleaned.get(CONF_DATA_TYPE) != DataType.CUSTOM:
        errors[CONF_CONVERSION] = "conversion_requires_custom"
    elif (
        CONF_UNIT_OF_MEASUREMENT in cleaned
        or CONF_STATE_CLASS in cleaned
        or CONF_VIRTUAL_COUNT in cleaned
    ):
        errors[CONF_CONVERSION] = "conversion_datetime_conflict"


class HanbusOptionsFlow(OptionsFlow):
    """Handle hub runtime options flow (delay, timeout, message_wait_milliseconds)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage hub communication options."""
        if user_input is not None:
            cleaned = _coerce_and_clean(user_input, keep_int_port=True)
            return self.async_create_entry(data=_hub_options_from_input(cleaned))

        schema = self.add_suggested_values_to_schema(
            _hub_options_schema(), self.config_entry.options
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class BaseHanbusSubentryFlow(ConfigSubentryFlow):
    """Shared base class for HANbus entity subentry flows."""

    platform: Platform

    def _existing_entity_names(self, exclude_subentry_id: str | None = None) -> set[str]:
        """Return existing entity names for this platform in the parent hub."""
        entry = self._get_entry()
        return {
            sub.data.get(CONF_NAME, sub.title)
            for sub in entry.subentries.values()
            if sub.subentry_type == self.platform.value
            and sub.subentry_id != exclude_subentry_id
        }

    def _validate_unique_name(
        self, name: str, errors: dict[str, str], *, is_reconfigure: bool
    ) -> bool:
        """Check that the entity name is non-empty and unique within the hub/platform."""
        if not name:
            errors[CONF_NAME] = "invalid_entity_name"
            return False
        exclude_id = (
            self._get_reconfigure_subentry().subentry_id if is_reconfigure else None
        )
        if name in self._existing_entity_names(exclude_id):
            errors[CONF_NAME] = "duplicate_entity_name"
            return False
        return True

    def _finish(
        self, title: str, data: dict[str, Any], *, is_reconfigure: bool
    ) -> SubentryFlowResult:
        """Create or update the subentry."""
        if is_reconfigure:
            # The hub's update listener reloads the entry when a subentry changes.
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)

    @staticmethod
    def _base_suggested_data(subentry: ConfigSubentry) -> dict[str, Any]:
        """Return normalized suggested values from an existing subentry."""
        suggested = copy.deepcopy(dict(subentry.data))
        if CONF_SLAVE not in suggested and CONF_DEVICE_ADDRESS in suggested:
            suggested[CONF_SLAVE] = suggested[CONF_DEVICE_ADDRESS]
        if CONF_VIRTUAL_COUNT not in suggested and CONF_SLAVE_COUNT in suggested:
            suggested[CONF_VIRTUAL_COUNT] = suggested[CONF_SLAVE_COUNT]
        return suggested


class SensorSubentryFlow(BaseHanbusSubentryFlow):
    """Subentry flow for configuring an arbitrary Modbus/HANbus sensor."""

    platform = Platform.SENSOR

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new sensor subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=False)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing sensor subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=True)

    async def _async_handle_step(
        self, user_input: dict[str, Any] | None, *, is_reconfigure: bool
    ) -> SubentryFlowResult:
        """Validate and save sensor configuration."""
        errors: dict[str, str] = {}
        error_detail = ""

        if user_input is not None:
            flat_input = dict(user_input)
            advanced = flat_input.pop(SECTION_ADVANCED, {})
            flat_input.update(advanced)
            cleaned = _coerce_and_clean(flat_input)
            cleaned[CONF_NAME] = cleaned.get(CONF_NAME, "").strip()

            if self._validate_unique_name(
                cleaned[CONF_NAME], errors, is_reconfigure=is_reconfigure
            ):
                if CONF_NAN_VALUE in cleaned:
                    try:
                        nan_validator(cleaned[CONF_NAN_VALUE])
                    except vol.Invalid as err:
                        errors[CONF_NAN_VALUE] = "invalid_nan_value"
                        error_detail = str(err)

                if not errors:
                    try:
                        struct_validator(copy.deepcopy(cleaned))
                    except vol.Invalid as err:
                        error_detail = str(err)
                        msg = error_detail.lower()
                        if "`count`" in msg:
                            errors[CONF_COUNT] = "invalid_struct"
                        elif "`structure`" in msg or "structure format" in msg:
                            errors[CONF_STRUCTURE] = "invalid_struct"
                        else:
                            errors["base"] = "invalid_struct"

                if not errors:
                    _validate_conversion(cleaned, errors)

                if not errors:
                    return self._finish(
                        cleaned[CONF_NAME], cleaned, is_reconfigure=is_reconfigure
                    )

        suggested: dict[str, Any] = {}
        if user_input is not None:
            suggested = user_input
        elif is_reconfigure:
            base = self._base_suggested_data(self._get_reconfigure_subentry())
            if CONF_NAN_VALUE in base and base[CONF_NAN_VALUE] is not None:
                base[CONF_NAN_VALUE] = str(base[CONF_NAN_VALUE])
            adv = {k: base.pop(k) for k in list(base) if k in SENSOR_ADVANCED_KEYS}
            suggested = {**base, SECTION_ADVANCED: adv}

        schema = self.add_suggested_values_to_schema(_sensor_schema(), suggested)
        return self.async_show_form(
            step_id="reconfigure" if is_reconfigure else "user",
            data_schema=schema,
            errors=errors,
            description_placeholders={"error_detail": error_detail},
        )


class BinarySensorSubentryFlow(BaseHanbusSubentryFlow):
    """Subentry flow for configuring a Modbus binary sensor."""

    platform = Platform.BINARY_SENSOR

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new binary sensor subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=False)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing binary sensor subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=True)

    async def _async_handle_step(
        self, user_input: dict[str, Any] | None, *, is_reconfigure: bool
    ) -> SubentryFlowResult:
        """Validate and save binary sensor configuration."""
        errors: dict[str, str] = {}
        if user_input is not None:
            flat_input = dict(user_input)
            flat_input.update(flat_input.pop(SECTION_ADVANCED, {}))
            cleaned = _coerce_and_clean(flat_input)
            cleaned[CONF_NAME] = cleaned.get(CONF_NAME, "").strip()

            if self._validate_unique_name(
                cleaned[CONF_NAME], errors, is_reconfigure=is_reconfigure
            ):
                return self._finish(
                    cleaned[CONF_NAME], cleaned, is_reconfigure=is_reconfigure
                )

        suggested: dict[str, Any] = {}
        if user_input is not None:
            suggested = user_input
        elif is_reconfigure:
            base = self._base_suggested_data(self._get_reconfigure_subentry())
            adv = {k: base.pop(k) for k in list(base) if k in BINARY_ADVANCED_KEYS}
            suggested = {**base, SECTION_ADVANCED: adv}

        schema = self.add_suggested_values_to_schema(_binary_sensor_schema(), suggested)
        return self.async_show_form(
            step_id="reconfigure" if is_reconfigure else "user",
            data_schema=schema,
            errors=errors,
        )


class SwitchSubentryFlow(BaseHanbusSubentryFlow):
    """Subentry flow for Modbus switch entities."""

    platform = Platform.SWITCH

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new switch subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=False)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing switch subentry."""
        return await self._async_handle_step(user_input, is_reconfigure=True)

    async def _async_handle_step(
        self, user_input: dict[str, Any] | None, *, is_reconfigure: bool
    ) -> SubentryFlowResult:
        """Validate and save switch configuration."""
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_main = dict(user_input)
            verify_raw = raw_main.pop(SECTION_VERIFY, {})
            cleaned = _coerce_and_clean(raw_main)
            cleaned[CONF_NAME] = cleaned.get(CONF_NAME, "").strip()

            if self._validate_unique_name(
                cleaned[CONF_NAME], errors, is_reconfigure=is_reconfigure
            ):
                if verify_raw.get(CONF_VERIFY_ENABLED):
                    verify_conf: dict[str, Any] = {}
                    verify_cleaned = _coerce_and_clean(
                        {
                            k: v
                            for k, v in verify_raw.items()
                            if k != CONF_VERIFY_ENABLED
                        }
                    )
                    for list_key in (CONF_STATE_ON, CONF_STATE_OFF):
                        if list_key in verify_cleaned:
                            try:
                                verify_conf[list_key] = _parse_int_list_str(
                                    verify_cleaned[list_key]
                                )
                            except ValueError:
                                errors["base"] = "invalid_int_list"
                    for opt_key in (CONF_ADDRESS, CONF_INPUT_TYPE, CONF_DELAY):
                        if opt_key in verify_cleaned:
                            verify_conf[opt_key] = verify_cleaned[opt_key]
                    if not errors:
                        cleaned[CONF_VERIFY] = verify_conf

                if not errors:
                    return self._finish(
                        cleaned[CONF_NAME], cleaned, is_reconfigure=is_reconfigure
                    )

        suggested: dict[str, Any] = {}
        if user_input is not None:
            suggested = user_input
        elif is_reconfigure:
            base = self._base_suggested_data(self._get_reconfigure_subentry())
            verify_data = base.pop(CONF_VERIFY, None)
            verify_sec: dict[str, Any] = {CONF_VERIFY_ENABLED: verify_data is not None}
            if isinstance(verify_data, dict):
                for key in (CONF_ADDRESS, CONF_INPUT_TYPE, CONF_DELAY):
                    if key in verify_data:
                        verify_sec[key] = verify_data[key]
                for list_key in (CONF_STATE_ON, CONF_STATE_OFF):
                    if list_key in verify_data:
                        verify_sec[list_key] = _format_int_list(verify_data[list_key])
            suggested = {**base, SECTION_VERIFY: verify_sec}

        schema = self.add_suggested_values_to_schema(_switch_schema(), suggested)
        return self.async_show_form(
            step_id="reconfigure" if is_reconfigure else "user",
            data_schema=schema,
            errors=errors,
        )

