# home-assistant-hanbus

![Energy Meter](docs/images/energy_meter.jpg)

Home Assistant component for modbus devices with large registers


## Overview

This project begins as a fork of the modbus built-in integration from Home Assistant core. The scope here is to provide an
integration eclectic enough to cover the customizations and extensions to the original protocol, while leveraging the custom
data type, allowing any sequence of bytes in the modbus payload to be converted to a Python struct.

This project aims to bring back the ability to handle registers of arbitrary length, and potentially other features that 
may be in violation of the original Modbus protocol, but which are de facto present in real world equipment.

## The EDP HAN bus

The particular case that motivated the introduction of this custom integration project was the Portuguese smart meter InovGrid scenario. 
When the utility company EDP started planning the transition to an all digital smart meter network,it decided that the 
communication between the equipment and the user client, as well as other equipment in the grid, had to follow strict 
protocol guidelines that they defined in this document:

[DEF-C44-509.pdf](docs/specs/DEF-C44-509.pdf)

This specification takes the Modbus specification as the baseline, and complies with it regarding the structuring of the frames and all 
the definitions related to the communication, but extends it by allowing individual registers to have a variable length, instead of the 
fixed 16 bits of the original Modbus specification.

The EDP HAN specification does not define a specific limit to how many bytes a single register can have, but the ultimate constraint 
is the 256 bytes maximum length of the Modbus frame.

This integration therefore extends the original modbus integration that is bundled with HA, extending its validations
to leverage the ability provided by the modbus lib to define register values with custom length and structure.

As such with this capability it becomes possible via configuration to support the data types that EDP defined in their 
specification.

### Structure of the request / response:

To better understand the difference between a regular Modbus payload and the HAN bus message, we have the following:

#### Standard Modbus:

**Request:**

| Byte 0        | Byte 1                 | Byte 2                 | Byte 3                            | Byte 4                           |
|:--------------|:-----------------------|:-----------------------|:----------------------------------|:---------------------------------|
| Function code | Starting Address (MSB) | Starting Address (LSB) | Quantity of Input Registers (MSB) |Quantity of Input Registers (LSB) |

**Response:**

| Byte 0        | Byte 1         | Byte 2      | Byte 3      |
|:--------------|:---------------|:------------|:------------|
| Function code | Byte Count (m) | Data byte 1 | Data byte 0 |



#### HAN bus:

**Request:**

| Byte 0        | Byte 1                 | Byte 2                 | Byte 3                            | Byte 4                           |
|:--------------|:-----------------------|:-----------------------|:----------------------------------|:---------------------------------|
| Function code | Starting Address (MSB) | Starting Address (LSB) | Quantity of Input Registers (MSB) |Quantity of Input Registers (LSB) |

**Response:**

| Byte 0        | Byte 1         | Byte 2      | Byte 3          |   Byte 4    | ...       | Byte n      |
|:--------------|:---------------|:------------|:----------------|:------------|:----------|-------------|
| Function code | Byte Count (m) | Data byte m | Data byte m - 1 | ...         | ...       | Data byte 0 |

**Constraints:**

```
n < 256 bytes
m <= n - 2
m % 2 == 0
```

According to the HAN specification, if m (register size), is not an even number, then the value needs to be padded with an extra byte (0x00) at the end.

## Installation

### Marketplace (recommended)

Click on:

<a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=teixeluis&repository=home-assistant-hanbus&category=integration" target="_blank"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store." /></a>

Or go to Settings > Marketplace, and on the top right corner menu, click on "Custom repositories". Press the "Add from link" button, and input the address
of this repository (https://github.com/teixeluis/home-assistant-hanbus).

Then go back to the Marketplace main screen and search for `HANbus`. Install
its latest version.

### Manual

1. Clone this repository in your Home Assistant instance
2. Locate the `custom_components` directory in your Home Assistant configuration directory. It may need to be created.
3. Copy the `custom_components/hanbus` directory into the `custom_components` directory.
4. Restart Home Assistant.

## Configuration

HANbus is configured directly from the Home Assistant UI using the **Config Flow** (no `configuration.yaml` editing required).

> **Upgrading from an older YAML configuration?**
> If you still have a `hanbus:` section in your `configuration.yaml`, HANbus will automatically import your hubs and entities into the UI on startup and display a repair notice reminding you to remove the deprecated YAML block.

### 1. Add a HANbus Hub

1. Go to **Settings** -> **Devices & services**.
2. Click **+ Add integration** and search for **HANbus**.
3. Enter a **Hub name** (e.g. `my_energy_meter`) and select the **Connection type** (`tcp`, `udp`, `rtuovertcp`, or `serial`). Leave **Create baseline E-Redes sensors** ticked to have the standard E-Redes HAN sensors (see [the table below](#example-edp--e-redes-han-sensor-registers)) created together with the hub.

<img src="docs/images/hanbus_add_hub.png" alt="HANbus Add Hub" width="70%">

4. Click **Submit**.

5. Network connection screen will appear. Enter your connection details:
   - **Network (`tcp` / `udp` / `rtuovertcp`)**: **Host / IP address**, **Port** (for example, Elfin EW11 gateways typically listen on port `9988`), and timing parameters (**Initial connection delay**, **Request timeout**, **Wait between messages (ms)**), pre-filled with `1` s, `5` s and `1000` ms respectively.
   - **Serial (`serial`)**: **Serial port** (e.g. `/dev/ttyUSB0`), **Method** (`rtu` or `ascii`), **Baud rate**, **Byte size**, **Parity**, **Stop bits**, and timing parameters.

<img src="docs/images/hanbus_connection.png" alt="Connection Details" width="70%">

5. Click **Submit**.

6. Finally if the connection to the meter is established, you will be asked to assign the integration to a given area:

<img src="docs/images/hanbus_assign_to_area.png" alt="Assign to area" width="70%">

5. Click **Finish** and you are all set. 

### Adding or configuring entities

If you want, you can also add your own entity, in case you find another register or coil in the modbus interface of your meter which you would like to monitor, besides the set of entities that are  already pre-configured with this integration. Go to 
the integration main screen end press one of the available buttons:

<img src="docs/images/hanbus_add_entity.png" alt="Add Entity" width="70%">

You may also configure an existing entity by pressing its settings button, and 
making changes through the form that is presented:

<img src="docs/images/hanbus_edit_entity.png" alt="Edit Entity" width="70%">

### Gateway configuration

If you are interested in details on how to configure an Elfin EW11 RS-485 gateway, check out:

 * [Elfin setup](docs/howto/Elfin_EW11.md)

### 2. Add Arbitrary Registers / Entities

Once the hub is added, open the **HANbus** integration entry in **Settings** -> **Devices & services**. You can add any number of arbitrary registers or controls directly under the hub using subentries (**Add Sensor**, **Add Binary sensor**, **Add Switch**).

For example, to add an EDP / E-Redes HAN sensor register:

1. Click **Add Sensor** on the HANbus hub entry.
2. Fill in the register fields (for standard numeric types like `uint16`, leave **Register count** and **Python struct format** blank; for `custom` HANbus registers, set **Register count** e.g. `1` and **Python struct format** e.g. `>L` or `>HBBBBBBBhB`).
3. Click **Submit**. The new entity will be created immediately under the hub device.

### 3. Modifying Existing Settings

Every part of your configuration can be edited later from the UI without editing YAML:

* **Edit hub connection (`name`, `type`, `host`, `port`, serial parameters):** Open the hub entry's 3-dot menu (`⋮`) and click **Reconfigure**.
* **Edit hub timing options (`delay`, `timeout`, `message_wait_milliseconds`):** Click **Configure** on the hub entry.
* **Edit or delete any register / entity:** Open the 3-dot menu (`⋮`) next to that entity's subentry under the hub and click **Reconfigure** to modify any of its fields, or **Delete** to remove it.

### Example EDP / E-Redes HAN Sensor Registers

The `energy` sensors also set **State class** `total_increasing`, so they can be used in the Energy dashboard. All of the registers below except `e_redes_tariff_l1` are created automatically when a hub is added with **Create baseline E-Redes sensors** ticked. Look up additional registers in the [HAN specification document](docs/specs/DEF-C44-509.pdf) and configure them as **Sensor** subentries with `input_type: input` and `slave: 1`:

| Name | Address | Data Type | Count | Structure | Precision | Scale | Unit | Device Class | Scan Interval (s) |
|:---|---:|:---|---:|:---|---:|---:|:---|:---|---:|
| `e_redes_clock` | 1 | `custom` | 1 | `>HBBBBBBBhB` | 0 | 1 | — | — | 10 |
| `e_redes_voltage` | 108 | `uint16` | — | — | 1 | 0.1 | `V` | `voltage` | 15 |
| `e_redes_current` | 109 | `uint16` | — | — | 1 | 0.1 | `A` | `current` | 15 |
| `e_redes_active_power` | 121 | `custom` | 1 | `>L` | 1 | 1 | `W` | `power` | 15 |
| `e_redes_power_factor` | 123 | `uint16` | — | — | 3 | 0.001 | — | `power_factor` | 30 |
| `e_redes_frequency` | 127 | `uint16` | — | — | 1 | 0.1 | `Hz` | — | 30 |
| `e_redes_total_off_peak` | 38 | `custom` | 1 | `>L` | 3 | 0.001 | `kWh` | `energy` | 30 |
| `e_redes_total_peak` | 39 | `custom` | 1 | `>L` | 3 | 0.001 | `kWh` | `energy` | 30 |
| `e_redes_total_full` | 40 | `custom` | 1 | `>L` | 3 | 0.001 | `kWh` | `energy` | 30 |
| `e_redes_imported_power` | 22 | `custom` | 1 | `>L` | 3 | 0.001 | `kWh` | `energy` | 30 |
| `e_redes_reactive_energy_q1` | 24 | `custom` | 1 | `>L` | 3 | 0.001 | `kVAr` | — | 30 |
| `e_redes_disconnector_state` | 132 | `custom` | 1 | `>Bx` | — | 1 | — | — | 30 |
| `e_redes_disconnector_q_param` | 133 | `custom` | 1 | `>L` | — | 1 | — | — | 60 |
| `e_redes_disconnector_k_param` | 134 | `custom` | 1 | `>L` | — | 1 | — | — | 60 |
| `e_redes_tariff_l1` | 11 | `custom` | 1 | `>Bx` | — | 1 | — | — | 30 |
| `e_redes_meter_dev_id_1` | 2 | `custom` | 1 | `10s` | — | 1 | — | — | 60 |
| `e_redes_meter_dev_id_2` | 3 | `custom` | 1 | `6s` | — | 1 | — | — | 60 |
| `e_redes_meter_fw_core` | 4 | `custom` | 1 | `6s` | — | 1 | — | — | 30 |
| `e_redes_meter_fw_app` | 5 | `custom` | 1 | `6s` | — | 1 | — | — | 30 |
| `e_redes_meter_fw_com` | 6 | `custom` | 1 | `6s` | — | 1 | — | — | 30 |

If you are not familiar with Python struct formats (such as `>L` or `>HBBBBBBBhB`), take a look at the official documentation, which explains in detail how Python structs convert byte data to Python types:

[Python struct](https://docs.python.org/3/library/struct.html)

### Converting the clock register to a date/time

The `e_redes_clock` register decodes to a list of values such as `2026,12,6,7,12,27,44,255,-32768,0` (year, month, day, weekday, hour, minute, second, hundredths, deviation, clock status). To get a proper date/time instead, open the sensor's **Reconfigure** form and set **Value conversion** to **Date/time (E-Redes clock)**. The sensor then becomes a `timestamp` sensor (e.g. `2026-12-06T12:27:44+00:00`, interpreted as UTC). The conversion requires the `custom` data type and cannot be combined with a unit, state class or virtual count.

Once configured, your newly created entities will appear under the HANbus hub device:

![Entities](docs/images/entities.png)
