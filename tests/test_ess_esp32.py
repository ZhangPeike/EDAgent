"""E2: ESP32 second target (ESP-IDF generator, build gate honest)."""
from __future__ import annotations

import json
import shutil

from hwagent.cli import main
from hwagent.project import Project

SIGNALS = {
    "0": {"signal": "BTN1", "net": "BTN1", "mode": "INPUT_PULLUP"},
    "1": {"signal": "UART0_TX", "net": "UART0_TX", "mode": "AF_PP", "alternate": "UART0"},
    "2": {"signal": "LED1", "net": "LED_K", "mode": "OUTPUT_PP"},
    "3": {"signal": "UART0_RX", "net": "UART0_RX", "mode": "INPUT_FLOATING", "alternate": "UART0"},
}


def _make_esp_project(tmp_path):
    p = Project.create(tmp_path / "esp1", "esp1", "ESP32 最小系统")
    board = {"schema_version": 1, "kind": "board-model",
             "board": {"name": "esp1"},
             "instances": {"U1": {"kind": "mcu", "mpn": "ESP32",
                                  "signals": SIGNALS}},
             "nets": {s["net"]: [f"U1.{pin}"] for pin, s in SIGNALS.items()},
             "nc_pins": ["U1.4"]}
    pin_map = {pin: s["net"] for pin, s in SIGNALS.items()}
    p.write_doc("board", board)
    p.write_json("netlist", {"pin_map": {"U1": pin_map},
                             "nc_pins": ["U1.4"],
                             "nets": board["nets"]})
    return p


def test_fw_init_esp32_generates_idf_project(tmp_path, capsys):
    p = _make_esp_project(tmp_path)
    rc = main(["fw", "init", str(p.root), "--mcu", "ESP32", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["mcu"] == "ESP32"
    main_c = (p.root / "firmware/main/app_main.c").read_text()
    assert "esp_idf" not in main_c  # guard against placeholder
    assert "xTaskCreate(task_comm" in main_c
    assert "xTaskCreate(task_ctrl" in main_c
    assert "HWAGENT BOOT" in main_c
    assert (p.root / "firmware/CMakeLists.txt").exists()
    assert "CONFIG_FREERTOS_HZ=1000" in (p.root / "firmware/sdkconfig.defaults").read_text()
    silicon = (p.root / "silicon.yaml").read_text()
    assert "family: esp32" in silicon
    assert "gpio_num" in main_c or "LED_GPIO" in main_c


def test_fw_build_esp32_without_idf_is_unverified(tmp_path, capsys, monkeypatch):
    p = _make_esp_project(tmp_path)
    main(["fw", "init", str(p.root), "--mcu", "ESP32", "--json"])
    capsys.readouterr()
    monkeypatch.setattr(shutil, "which", lambda _: None)
    rc = main(["fw", "build", str(p.root), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "unverified"
    assert any("idf.py" in u for u in payload["unverified"])
