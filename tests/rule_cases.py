"""Per-rule positive/negative board models (op-level, tailored per rule).

Each value is ``(positive_board, negative_board)``:
  - positive: the rule's op must return [] (no violation)
  - negative: the rule's op must return >= 1 violation
"""


def _b(instances=None, nets=None, peripherals=None, rails=None, protection=False, **extra):
    board = {"name": "t"}
    if protection:
        board["protection_required"] = True
    doc = {
        "schema_version": 1,
        "kind": "board-model",
        "board": board,
        "instances": instances or {},
        "nets": nets or {},
        "peripherals": peripherals or [],
    }
    if rails is not None:
        doc["supply"] = {"rails": rails}
    doc.update(extra)
    return doc


_UART = {"J2": {"kind": "connector", "uart": {"tx": "2", "rx": "3"}},
         "U1": {"kind": "ic", "uart": {"tx": "2", "rx": "3"}}}


CASES = {
    # ---- decoupling
    "DEC-001": (
        _b(instances={"U1": {"kind": "ic"}},
           peripherals=[{"kind": "decoupling", "for": "U1", "value": "100nF"}]),
        _b(instances={"U1": {"kind": "ic"}}, peripherals=[]),
    ),
    "DEC-002": (
        _b(instances={"U1": {"kind": "ic"}},
           peripherals=[{"kind": "decoupling", "for": "U1", "value": "100nF", "distance_mm": 2.0}]),
        _b(instances={"U1": {"kind": "ic"}},
           peripherals=[{"kind": "decoupling", "for": "U1", "value": "100nF", "distance_mm": 5.0}]),
    ),
    "DEC-003": (
        _b(instances={"U1": {"kind": "mcu"}},
           peripherals=[{"kind": "decoupling", "for": "U1", "value": "100nF"}]),
        _b(instances={"U1": {"kind": "mcu"}}, peripherals=[]),
    ),
    "DEC-004": (
        _b(rails=[{"name": "+5V"}], peripherals=[{"kind": "bulk", "net": "+5V", "value": "1uF"}]),
        _b(rails=[{"name": "+5V"}], peripherals=[]),
    ),
    # ---- level
    "LVL-001": (
        _b(level_pairs=[{"net": "N", "driver_v": 5, "receiver_v": 3.3, "converted": True}]),
        _b(level_pairs=[{"net": "N", "driver_v": 5, "receiver_v": 3.3}]),
    ),
    "LVL-002": (
        _b(level_pairs=[{"net": "N", "vol": 0.4, "vil": 0.8}]),
        _b(level_pairs=[{"net": "N", "vol": 0.4, "vil": 0.3}]),
    ),
    "LVL-003": (
        _b(level_pairs=[{"net": "N", "voh": 2.4, "vih": 2.0}]),
        _b(level_pairs=[{"net": "N", "voh": 2.4, "vih": 3.0}]),
    ),
    # ---- pullup
    "PUD-001": (
        _b(instances={"R1": {"kind": "resistor", "value_ohm": 4700}},
           nets={"SDA": ["U1.1", "R1.1"], "+5V": ["R1.2"]}, i2c_nets=["SDA"]),
        _b(instances={}, nets={"SDA": ["U1.1"]}, i2c_nets=["SDA"]),
    ),
    "PUD-002": (
        _b(instances={"R1": {"kind": "resistor", "value_ohm": 5100}},
           nets={"CC1": ["J1.A5", "R1.1"], "GND": ["R1.2"]}),
        _b(instances={"R1": {"kind": "resistor", "value_ohm": 1000}},
           nets={"CC1": ["J1.A5", "R1.1"], "GND": ["R1.2"]}),
    ),
    "PUD-003": (
        _b(instances={"R1": {"kind": "resistor"}},
           nets={"BOOT": ["U1.BOOT0", "R1.1"]}, strap_pins=[{"ref": "U1", "pin": "BOOT0"}]),
        _b(instances={}, nets={"BOOT": ["U1.BOOT0"]}, strap_pins=[{"ref": "U1", "pin": "BOOT0"}]),
    ),
    # ---- timer
    "TMR-001": (
        _b(peripherals=[{"kind": "timing_rc", "for": "U4", "RA": "100k", "RB": "1.5M",
                         "CT": "1uF", "period_s": 2.15}]),
        _b(peripherals=[{"kind": "timing_rc", "for": "U4", "RA": "100k", "RB": "1.5M",
                         "CT": "10uF", "period_s": 2.15}]),
    ),
    "TMR-002": (
        _b(peripherals=[{"kind": "timing_rc", "for": "U4", "RA": "100k", "RB": "1.5M"}]),
        _b(peripherals=[{"kind": "timing_rc", "for": "U4", "RA": "1M", "RB": "100k"}]),
    ),
    "TMR-003": (
        _b(instances={"Q1": {"kind": "mosfet"}}, nets={"CAP": ["U4.2", "Q1.1"]}, timer_nets=["CAP"]),
        _b(instances={"Q1": {"kind": "bjt"}}, nets={"CAP": ["U4.2", "Q1.1"]}, timer_nets=["CAP"]),
    ),
    "TMR-004": (
        _b(peripherals=[{"kind": "led_drive", "led": "D1", "vs": 4.2, "vf": 1.9, "r_ohm": 150}]),
        _b(peripherals=[{"kind": "led_drive", "led": "D1", "vs": 4.2, "vf": 1.9, "r_ohm": 68}]),
    ),
    # ---- uart / bus
    "BUS-001": (
        _b(instances=_UART, nets={"TX": ["J2.2", "U1.3"], "RX": ["J2.3", "U1.2"]},
           uart_links=[{"a": "J2", "b": "U1"}]),
        _b(instances=_UART, nets={"TX": ["J2.2", "U1.2"], "RX": ["J2.3", "U1.3"]},
           uart_links=[{"a": "J2", "b": "U1"}]),
    ),
    "BUS-002": (
        _b(buses=[{"type": "rs485", "net": "RS485", "termination_ohm": 120}]),
        _b(buses=[{"type": "rs485", "net": "RS485"}]),
    ),
    "BUS-003": (
        _b(level_pairs=[{"net": "N", "driver_v": 3.3, "receiver_v": 5, "converted": True}]),
        _b(level_pairs=[{"net": "N", "driver_v": 3.3, "receiver_v": 5}]),
    ),
    # ---- power
    "PWR-001": (
        _b(rails=[{"name": "+5V", "capacity_ma": 1000}],
           instances={"U1": {"kind": "ic", "rail": "+5V", "current_ma": 500}}),
        _b(rails=[{"name": "+5V", "capacity_ma": 1000}],
           instances={"U1": {"kind": "ic", "rail": "+5V", "current_ma": 1500}}),
    ),
    "PWR-002": (
        _b(instances={"U1": {"kind": "regulator", "rated_mA": 1500, "load_mA": 1000}}),
        _b(instances={"U1": {"kind": "regulator", "rated_mA": 1000, "load_mA": 1000}}),
    ),
    "PWR-003": (
        _b(protection=True, peripherals=[{"kind": "fuse"}, {"kind": "tvs"}, {"kind": "reverse_diode"}]),
        _b(protection=True, peripherals=[]),
    ),
    # ---- spi
    "SPI-001": (
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "sclk_hz": 1000000, "sclk_max_hz": 1000000}}),
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "sclk_hz": 5000000, "sclk_max_hz": 1000000}}),
    ),
    "SPI-002": (
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "cs_net": "CS1"},
                      "U2": {"kind": "sensor", "bus": "spi", "cs_net": "CS2"}}),
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "cs_net": "CSX"},
                      "U2": {"kind": "sensor", "bus": "spi", "cs_net": "CSX"}}),
    ),
    "SPI-003": (
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "drdy_net": "D1"},
                      "U2": {"kind": "sensor", "bus": "spi", "drdy_net": "D2"}}),
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "drdy_net": "D"},
                      "U2": {"kind": "sensor", "bus": "spi", "drdy_net": "D"}}),
    ),
    "SPI-004": (
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "power_domain": 1},
                      "U2": {"kind": "sensor", "bus": "spi", "power_domain": 2}}),
        _b(instances={"U1": {"kind": "sensor", "bus": "spi", "power_domain": 1},
                      "U2": {"kind": "sensor", "bus": "spi", "power_domain": 1}}),
    ),
    "SPI-005": (
        _b(instances={"U1": {"kind": "module", "size_mm": {"l": 20, "w": 20}}}),
        _b(instances={"U1": {"kind": "module", "size_mm": {"l": 42.2, "w": 33.4}}}),
    ),
    # ---- hsi (high-speed / signal integrity)
    "HSI-001": (
        _b(net_attributes={"USB_DP": {"net_class": "usb_diff", "impedance_ohm": 90}}),
        _b(net_attributes={"USB_DP": {"net_class": "usb_diff", "impedance_ohm": 70}}),
    ),
    "HSI-002": (
        _b(net_attributes={"CLK": {"length_mm": 300, "rise_time_ps": 3500,
                                    "termination": "source"}}),
        _b(net_attributes={"CLK": {"length_mm": 300, "rise_time_ps": 3500,
                                    "termination": "none"}}),
    ),
    "HSI-003": (
        _b(net_attributes={"TX": {"termination": "source", "series_r_ohm": 40}}),
        _b(net_attributes={"TX": {"termination": "source", "series_r_ohm": 10}}),
    ),
    "HSI-004": (
        _b(net_attributes={"D_P": {"pair": "D1", "length_mm": 100.0},
                            "D_N": {"pair": "D1", "length_mm": 100.1}}),
        _b(net_attributes={"D_P": {"pair": "D1", "length_mm": 100.0},
                            "D_N": {"pair": "D1", "length_mm": 101.0}}),
    ),
    "HSI-005": (
        _b(net_attributes={"VIA1": {"stub_mm": 5.0}}),
        _b(net_attributes={"VIA1": {"stub_mm": 20.0}}),
    ),
    "HSI-006": (
        _b(stackup={"layer_count": 4, "layers": [
            {"layer": 1, "type": "signal"}, {"layer": 2, "type": "plane"},
            {"layer": 3, "type": "plane"}, {"layer": 4, "type": "signal"}]}),
        _b(stackup={"layer_count": 3, "layers": [
            {"layer": 1, "type": "signal"}, {"layer": 2, "type": "signal"},
            {"layer": 3, "type": "plane"}]}),
    ),
    "HSI-007": (
        _b(stackup={"layer_count": 4, "layers": [
            {"layer": 1, "type": "signal"}, {"layer": 2, "type": "plane"},
            {"layer": 3, "type": "plane"}, {"layer": 4, "type": "signal"}]}),
        _b(stackup={"layer_count": 3, "layers": [
            {"layer": 1, "type": "signal"}, {"layer": 2, "type": "plane"},
            {"layer": 3, "type": "signal"}]}),
    ),
    "HSI-008": (
        _b(rails=[{"name": "+3V3", "target_z_mohm": 100}]),
        _b(rails=[{"name": "+3V3", "target_z_mohm": 150}]),
    ),
    "HSI-009": (
        _b(net_attributes={"N1": {"trace_width_mm": 0.2, "spacing_mm": 0.6,
                                   "parallel_len_mm": 10}}),
        _b(net_attributes={"N1": {"trace_width_mm": 0.2, "spacing_mm": 0.4,
                                   "parallel_len_mm": 10}}),
    ),
}
