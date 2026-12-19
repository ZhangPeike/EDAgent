"""Task 9: simulation profiles + HIL backends (fake runner / monkeypatched PATH)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from hwagent.ess.hil import (HostBackend, QemuBackend, simulation_profile,
                             run_fw_tests)


def test_g431_has_no_qemu_machine():
    p = simulation_profile({"mcu": {"part": "STM32G431CB", "family": "stm32g4"},
                            "sim_profiles": {"qemu": {"available": False,
                                                      "reason": "无 STM32G431CB 的 QEMU 机器模型"}}})
    assert p["available"] is False
    assert "G431" in p["reason"]


def test_f103_sim_profile_is_honest():
    silicon = {"mcu": {"part": "STM32F103C8T6", "family": "stm32f1"},
               "sim_profiles": {"qemu": {
                   "available": True, "machine": "stm32vldiscovery",
                   "cpu": "cortex-m3", "ram_kb": 8, "flash_kb": 128,
                   "dma": "disabled", "console": "semihosting",
                   "limitations": ["DMA1 未建模"]}}}
    p = simulation_profile(silicon)
    assert p["available"] is True
    assert p["machine"] == "stm32vldiscovery"
    assert p["ram_kb"] == 8 and p["dma"] == "disabled"
    assert any("DMA1" in x for x in p["limitations"])


def test_missing_qemu_is_unverified(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _: None)

    class P:
        root = tmp_path

    r = QemuBackend().run(P(), "sim")
    assert r.status == "unverified" and not r.passed
    assert any("qemu" in u for u in r.unverified)


def test_missing_sim_elf_is_unverified(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/qemu-system-arm")
    (tmp_path / "silicon.yaml").write_text(
        "mcu: {part: STM32F103C8T6, family: stm32f1}\n"
        "sim_profiles:\n  qemu: {available: true, machine: stm32vldiscovery, cpu: cortex-m3}\n")

    class P:
        root = tmp_path

    r = QemuBackend().run(P(), "sim")
    assert r.status == "unverified" and not r.passed
    assert any("firmware.elf" in u for u in r.unverified)


def test_qemu_timeout_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/qemu-system-arm")
    (tmp_path / "silicon.yaml").write_text(
        "mcu: {part: STM32F103C8T6, family: stm32f1}\n"
        "sim_profiles:\n  qemu: {available: true, machine: stm32vldiscovery, cpu: cortex-m3}\n")
    elf = tmp_path / "firmware/build/sim"
    elf.mkdir(parents=True)
    (elf / "firmware.elf").write_text("x")

    class P:
        root = tmp_path

    def runner(cmd, cwd, timeout_s=30):
        raise TimeoutError("timeout")

    r = QemuBackend().run(P(), "sim", runner=runner)
    assert r.status == "fail" and not r.passed


def test_host_backend_runs_suite(tmp_path):
    build_dir = tmp_path / "firmware/build/host"
    build_dir.mkdir(parents=True)
    (build_dir / "fw_tests_host.elf").write_text("fake")

    class P:
        root = tmp_path

    def runner(cmd, cwd, timeout_s=60):
        if cmd[0] == "cmake":
            return 0, "", ""
        lines = "".join(f"HWAGENT_TEST:{i}:PASS\n" for i in
                        ("T-RING-001","T-FSM-001","T-PROTO-001",
                         "T-SCHED-001","T-BUS-001","T-WDG-001"))
        return 0, lines + "HWAGENT_METRIC:sched.jitter_ms=0\nHWAGENT_SIM_DONE\n", ""

    r = HostBackend().run(P(), "host", runner=runner)
    assert r.status == "pass" and r.passed
    assert r.summary["passed"] == 6
    assert r.metrics["sched.jitter_ms"] == 0


def test_run_fw_tests_dispatches(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _: None)

    class P:
        root = tmp_path

    out = run_fw_tests(P(), "sim")
    assert out["command"] == "fw test" and out["target"] == "sim"
    assert out["status"] == "unverified"


def test_probe_backends_reports_tools():
    from hwagent.ess.hil import probe_backends
    probes = probe_backends()
    assert {"renode", "qemu-system-arm", "qemu-system-xtensa",
            "openocd", "pyocd"} <= set(probes)
    assert all(isinstance(v["found"], bool) for v in probes.values())


def test_run_fw_tests_hil_is_unverified_with_backends(tmp_path, monkeypatch):
    from hwagent.ess.hil import run_fw_tests
    monkeypatch.setattr(shutil, "which", lambda _: None)

    class P:
        root = tmp_path

    out = run_fw_tests(P(), "hil")
    assert out["status"] == "unverified" and out["target"] == "hil"
    assert any("openocd" in u or "调试器" in u for u in out["unverified"])
    assert "backends" in out
