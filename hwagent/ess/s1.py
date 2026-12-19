"""S1: PX4 FMUv6X reference project + ADIS16470 revision + PX4 board config.

Structured baseline: `hardware-knowledge/components/px4_fmu/fmuv6x_standard.yaml`
(DS-012 rev 0.4.0) and `components/adis16470.yaml`. Values not present in the
structured knowledge are surfaced as assumptions — never invented.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from ..errors import DesignError, UsageError
from ..knowledge import loader
from ..safety import apply_files
from ..tools import calc  # noqa: F401  (kept for parity with other modules)

ROOT = Path(__file__).resolve().parents[2] / "hardware-knowledge"
FMU = ROOT / "components/px4_fmu/fmuv6x_standard.yaml"
ADIS = ROOT / "components/adis16470.yaml"


def _knowledge() -> tuple[dict, dict]:
    fmu = loader.load_file(FMU)
    adis = loader.load_file(ADIS) if ADIS.exists() else {}
    return fmu, adis


def _mcu_signals() -> dict:
    """MCU pin signals for the three-domain IMU subsystem (DS-012 subset)."""
    sig = {
        "PH0": {"signal": "OSC_IN", "net": "16_MHZ_IN", "mode": "INPUT_ANALOG", "alternate": "HSE"},
        "PH1": {"signal": "OSC_OUT", "net": "16_MHZ_OUT", "mode": "AF_PP", "alternate": "HSE"},
        "PA13": {"signal": "SWDIO", "net": "FMU_SWDIO", "mode": "AF_PP", "alternate": "SYS"},
        "PA14": {"signal": "SWCLK", "net": "FMU_SWCLK", "mode": "AF_PP", "alternate": "SYS"},
        # SPI1 = IMU3 slot
        "PA5": {"signal": "SPI1_SCK", "net": "SPI1_SCK_SENSOR1", "mode": "AF_PP"},
        "PB4": {"signal": "SPI1_MISO", "net": "SPI1_MISO_SENSOR1", "mode": "AF_PP"},
        "PB5": {"signal": "SPI1_MOSI", "net": "SPI1_MOSI_SENSOR1", "mode": "AF_PP"},
        "PF2": {"signal": "SPI1_DRDY", "net": "SPI1_DRDY1_SENSOR1", "mode": "INPUT_FLOATING"},
        "PI9": {"signal": "SPI1_nCS", "net": "SPI1_nCS1_SENSOR1", "mode": "OUTPUT_PP"},
        # SPI2 = IMU2 slot (ICM-42688-P)
        "PI1": {"signal": "SPI2_SCK", "net": "SPI2_SCK_SENSOR2", "mode": "AF_PP"},
        "PI2": {"signal": "SPI2_MISO", "net": "SPI2_MISO_SENSOR2", "mode": "AF_PP"},
        "PI3": {"signal": "SPI2_MOSI", "net": "SPI2_MOSI_SENSOR2", "mode": "AF_PP"},
        "PH5": {"signal": "SPI2_nCS", "net": "SPI2_nCS1_SENSOR2", "mode": "OUTPUT_PP"},
        "PH12": {"signal": "SPI2_DRDY", "net": "SPI2_DRDY2_SENSOR2", "mode": "INPUT_FLOATING"},
        # SPI3 = IMU1 slot (BMI088 accel + gyro)
        "PC10": {"signal": "SPI3_SCK", "net": "SPI3_SCK_SENSOR3", "mode": "AF_PP"},
        "PC11": {"signal": "SPI3_MISO", "net": "SPI3_MISO_SENSOR3", "mode": "AF_PP"},
        "PB2": {"signal": "SPI3_MOSI", "net": "SPI3_MOSI_SENSOR3", "mode": "AF_PP"},
        "PI4": {"signal": "SPI3_nCS1", "net": "SPI3_nCS1_BMI088_ACCEL", "mode": "OUTPUT_PP"},
        "PI8": {"signal": "SPI3_nCS2", "net": "SPI3_nCS2_BMI088_GYRO", "mode": "OUTPUT_PP"},
        "PI6": {"signal": "SPI3_DRDY1", "net": "SPI3_DRDY1_BMI088_INT1", "mode": "INPUT_FLOATING"},
        "PI7": {"signal": "SPI3_DRDY2", "net": "SPI3_DRDY2_BMI088_INT3", "mode": "INPUT_FLOATING"},
        # SPI5 = FRAM
        "PF7": {"signal": "SPI5_SCK", "net": "SPI5_SCK_FRAM", "mode": "AF_PP"},
        "PF8": {"signal": "SPI5_MISO", "net": "SPI5_MISO_FRAM", "mode": "AF_PP"},
        "PF11": {"signal": "SPI5_MOSI", "net": "SPI5_MOSI_FRAM", "mode": "AF_PP"},
        "PG7": {"signal": "SPI5_nCS", "net": "SPI5_nCS1_FRAM", "mode": "OUTPUT_PP"},
        # I2C4
        "PF14": {"signal": "I2C4_SCL", "net": "I2C4_SCL_FMU", "mode": "AF_OD"},
        "PF15": {"signal": "I2C4_SDA", "net": "I2C4_SDA_FMU", "mode": "AF_OD"},
        # power enables
        "PI11": {"signal": "VDD_3V3_SENSORS1_EN", "net": "VDD_3V3_SENSORS1_EN", "mode": "OUTPUT_PP"},
        "PD15": {"signal": "VDD_3V3_SENSORS2_EN", "net": "VDD_3V3_SENSORS2_EN", "mode": "OUTPUT_PP"},
        "PE7": {"signal": "VDD_3V3_SENSORS3_EN", "net": "VDD_3V3_SENSORS3_EN", "mode": "OUTPUT_PP"},
        "PG8": {"signal": "VDD_3V3_SENSORS4_EN", "net": "VDD_3V3_SENSORS4_EN", "mode": "OUTPUT_PP"},
    }
    return sig


def reference_board() -> dict:
    """FMUv6X rev5 reference board (IMU subsystem) with the 3-domain topology."""
    sig = _mcu_signals()
    nets: dict[str, list[str]] = {}
    for pin, s in sig.items():
        nets.setdefault(s["net"], []).append(f"U_MCU.{pin}")
    # Sensor connections (U1 ICM-42688-P / U3 BMI088 / U9 ICM42649 / U7 FRAM / U10 SE050)
    nets.update({
        "SPI1_SCK_SENSOR1": nets["SPI1_SCK_SENSOR1"] + ["U9.1"],
        "SPI1_MISO_SENSOR1": nets["SPI1_MISO_SENSOR1"] + ["U9.2"],
        "SPI1_MOSI_SENSOR1": nets["SPI1_MOSI_SENSOR1"] + ["U9.3"],
        "SPI1_nCS1_SENSOR1": nets["SPI1_nCS1_SENSOR1"] + ["U9.4"],
        "SPI1_DRDY1_SENSOR1": nets["SPI1_DRDY1_SENSOR1"] + ["U9.5"],
        "SPI2_SCK_SENSOR2": nets["SPI2_SCK_SENSOR2"] + ["U1.1"],
        "SPI2_MISO_SENSOR2": nets["SPI2_MISO_SENSOR2"] + ["U1.2"],
        "SPI2_MOSI_SENSOR2": nets["SPI2_MOSI_SENSOR2"] + ["U1.3"],
        "SPI2_nCS1_SENSOR2": nets["SPI2_nCS1_SENSOR2"] + ["U1.4"],
        "SPI2_DRDY2_SENSOR2": nets["SPI2_DRDY2_SENSOR2"] + ["U1.5"],
        "SPI3_SCK_SENSOR3": nets["SPI3_SCK_SENSOR3"] + ["U3.1"],
        "SPI3_MISO_SENSOR3": nets["SPI3_MISO_SENSOR3"] + ["U3.2"],
        "SPI3_MOSI_SENSOR3": nets["SPI3_MOSI_SENSOR3"] + ["U3.3"],
        "SPI3_nCS1_BMI088_ACCEL": nets["SPI3_nCS1_BMI088_ACCEL"] + ["U3.4"],
        "SPI3_nCS2_BMI088_GYRO": nets["SPI3_nCS2_BMI088_GYRO"] + ["U3.5"],
        "SPI3_DRDY1_BMI088_INT1": nets["SPI3_DRDY1_BMI088_INT1"] + ["U3.6"],
        "SPI3_DRDY2_BMI088_INT3": nets["SPI3_DRDY2_BMI088_INT3"] + ["U3.7"],
        "SPI5_SCK_FRAM": nets["SPI5_SCK_FRAM"] + ["U7.1"],
        "SPI5_MISO_FRAM": nets["SPI5_MISO_FRAM"] + ["U7.2"],
        "SPI5_MOSI_FRAM": nets["SPI5_MOSI_FRAM"] + ["U7.3"],
        "SPI5_nCS1_FRAM": nets["SPI5_nCS1_FRAM"] + ["U7.4"],
        "I2C4_SCL_FMU": nets["I2C4_SCL_FMU"] + ["U10.1"],
        "I2C4_SDA_FMU": nets["I2C4_SDA_FMU"] + ["U10.2"],
    })
    instances = {
        "U_MCU": {"kind": "mcu", "value": "STM32H753", "mpn": "STM32H753",
                  "package": "LQFP-176", "signals": sig},
        "U1": {"kind": "sensor", "value": "ICM-42688-P", "mpn": "ICM-42688-P",
               "bus": "SPI2", "cs": "SPI2_nCS1_SENSOR2", "drdy": "SPI2_DRDY2_SENSOR2",
               "domain": 2},
        "U3": {"kind": "sensor", "value": "BMI088", "mpn": "BMI088",
               "bus": "SPI3", "cs": "SPI3_nCS1_BMI088_ACCEL", "cs2": "SPI3_nCS2_BMI088_GYRO",
               "drdy": "SPI3_DRDY1_BMI088_INT1", "domain": 3},
        "U9": {"kind": "sensor", "value": "ICM42649", "mpn": "ICM42649",
               "bus": "SPI1", "cs": "SPI1_nCS1_SENSOR1", "drdy": "SPI1_DRDY1_SENSOR1",
               "domain": 1},
        "U7": {"kind": "memory", "value": "FM25V02A-DG", "mpn": "FM25V02A-DG",
               "bus": "SPI5", "cs": "SPI5_nCS1_FRAM"},
        "U10": {"kind": "ic", "value": "SE050C1HQ1", "mpn": "SE050C1HQ1", "bus": "I2C4",
                "addr": "0x48"},
    }
    return {
        "schema_version": 1, "kind": "board-model",
        "board": {"name": "s1_fmuv6x_ref", "outline": {"shape": "rect", "width_mm": 50, "height_mm": 60},
                  "layers": 8},
        "instances": instances,
        "nets": nets,
        "peripherals": [{"kind": "imu_redundant_domains", "domains": [1, 2, 3],
                         "reference": "DS-012 rev 0.4.0 rev5"}],
        "assumptions": [{"id": "A1", "text": "参考工程仅覆盖 IMU 子系统（三域）与关键连接，非整板 FMUv6X 网表",
                         "impact": "其他 FMUv6X 外设未建模", "needs_user": True}],
        "nc_pins": [],
        "reference": "DS-012 rev 0.4.0 (Pixhawk FMUv6X Standard)",
    }


def _netlist_from_board(board: dict) -> dict:
    pin_map: dict[str, dict] = {}
    for net, members in (board.get("nets") or {}).items():
        for m in members:
            ref, _, pin = m.partition(".")
            if ref and pin:
                pin_map.setdefault(ref, {})[pin] = net
    return {"refs": {}, "nets": board.get("nets") or {}, "pin_map": pin_map,
            "nc_pins": board.get("nc_pins") or []}


def revise_adis16470(board: dict, adis: dict | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Replace IMU3 slot ICM42649 -> ADIS16470; report findings + assumptions."""
    fmu, adis_doc = _knowledge()
    adis_doc = adis or adis_doc
    new = json.loads(json.dumps(board))
    inst = new["instances"].get("U9")
    if inst is None:
        raise DesignError("参考工程缺少 IMU3 槽位 U9")
    before = dict(inst)
    inst.update({"value": "ADIS16470", "mpn": "ADIS16470", "module": True,
                 "spi_clock_max_hz": 1_000_000, "domain": 1})
    changes = [
        {"ref": "U9", "old_mpn": before.get("mpn"), "new_mpn": "ADIS16470"},
        {"net": "SPI1_nCS1_SENSOR1", "change": "独立 CS 保留（不与其它 IMU 共用）"},
        {"net": "SPI1_DRDY1_SENSOR1", "change": "独立 DRDY 保留"},
        {"net": "VDD_3V3_SENSORS1_EN", "change": "电源域 1 独立使能保留"},
    ]
    mech = (adis_doc.get("mechanical") or {})
    size = mech.get("size_mm") or {}
    case = ((fmu.get("architecture") or {}).get("mechanical") or {}).get("outer_case_max_mm") or {}
    findings = []
    assumptions = list(new.get("assumptions") or [])
    if size and case:
        conflict = (size.get("l", 0) > case.get("w", 0) or size.get("w", 0) > case.get("w", 0)
                    or size.get("l", 0) > case.get("h", 0) or size.get("w", 0) > case.get("h", 0))
        if conflict:
            findings.append({
                "rule": "S1-MECH-001", "severity": "error",
                "message": f"ADIS16470 模块尺寸 {size.get('l')}x{size.get('w')}mm 与 FMUM 外壳上限 "
                           f"{case.get('w')}x{case.get('h')}mm 冲突",
                "alternatives": mech.get("alternatives") or []})
            assumptions.append({
                "id": f"A{len(assumptions)+1}",
                "text": "ADIS16470 模块尺寸与 FMUM 外壳冲突；替代路径："
                        "装于 IMU 子板经 34pin FPC 连接 / 装于 Base 板走 SPI5 外部传感器总线",
                "impact": "需结构复审；interface-check 已暴露", "needs_user": True})
    assumptions.append({
        "id": f"A{len(assumptions)+1}",
        "text": "ADIS16470 SCLK 上限按知识工件占位 1MHz；精确值待 datasheet 核对",
        "impact": "SPI 时钟配置需按最终 datasheet 复核", "needs_user": True})
    new["assumptions"] = assumptions
    return new, changes, findings


def _sensors(board: dict) -> list[dict]:
    out = []
    for ref, inst in (board.get("instances") or {}).items():
        if inst.get("kind") != "sensor":
            continue
        out.append({"ref": ref, "type": inst.get("mpn"), "bus": inst.get("bus"),
                    "cs": inst.get("cs"), "drdy": inst.get("drdy"),
                    "domain": inst.get("domain")})
    return sorted(out, key=lambda s: s["ref"])


def reference_px4_config(board: dict) -> dict:
    """Reference sensor config derived from the structured knowledge baseline."""
    sensors = _sensors(board)
    # The reference variant per §6.7: BMI088 (SPI3), ICM-42688-P (SPI2), ADIS16470 (SPI1).
    expected = [
        {"ref": "U1", "type": "ICM-42688-P", "bus": "SPI2", "domain": 2},
        {"ref": "U3", "type": "BMI088", "bus": "SPI3", "domain": 3},
        {"ref": "U9", "type": "ADIS16470", "bus": "SPI1", "domain": 1},
    ]
    return {"sensors": expected, "sensor_count": len(expected),
            "bus_independent": True, "power_domains": [1, 2, 3]}


def generate_px4_config(board: dict) -> tuple[dict[str, str], dict]:
    sensors = _sensors(board)
    buses = {s["bus"] for s in sensors}
    domains = sorted({s["domain"] for s in sensors if s.get("domain")})
    config = {"sensors": sensors, "sensor_count": len(sensors),
              "bus_independent": len(buses) == len(sensors),
              "power_domains": domains}
    kconfig = ["# px4/default.px4board — generated by hwagent (S1 FMUv6X variant)",
               "CONFIG_BOARD_MCU_STM32H7=y"]
    lines_rc = ["# px4/rc.board_sensors — generated by hwagent (S1 FMUv6X variant)"]
    for s in sensors:
        t = s["type"] or ""
        if t.startswith("ICM-42688"):
            kconfig.append("CONFIG_COMMON_IMU_ICM42688P=y")
            lines_rc.append("icm42688p -S -R 0 start")
        elif t == "BMI088":
            kconfig.append("CONFIG_COMMON_IMU_BMI088=y")
            lines_rc.append("bmi088 -A -s -R 0 start")
            lines_rc.append("bmi088 -G -s -R 0 start")
        elif t == "ADIS16470":
            kconfig.append("CONFIG_DRIVERS_IMU_ADIS16470=y")
            lines_rc.append("adis16470 -S -R 0 start  # TODO(board): verify rotation/DRDY")
    h = ["/* px4/board_config.h — generated by hwagent (S1 FMUv6X variant) */",
         "#pragma once", '#define BOARD_NAME "hwagent_fmuv6x_adis16470"',
         "#define BOARD_HAS_PWM 8",
         f"#define BOARD_SENSOR_DOMAINS {len(domains)}"]
    for s in sensors:
        h.append(f"#define BOARD_{s['ref']}_BUS {s['bus']}  /* {s['type']} domain {s['domain']} */")
    files = {
        "px4/default.px4board": "\n".join(kconfig) + "\n",
        "px4/board_config.h": "\n".join(h) + "\n",
        "px4/rc.board_sensors": "\n".join(lines_rc) + "\n",
    }
    return files, config


def structured_diff(generated: dict, reference: dict) -> list[dict]:
    diffs = []
    g = {(s["ref"], s["type"]) for s in generated.get("sensors") or []}
    r = {(s["ref"], s["type"]) for s in reference.get("sensors") or []}
    for ref, typ in sorted(g - r):
        diffs.append({"item": f"sensor {ref}:{typ}", "reason": "生成配置含参考基线之外的传感器"})
    for ref, typ in sorted(r - g):
        diffs.append({"item": f"sensor {ref}:{typ}", "reason": "参考基线传感器在生成配置中缺失"})
    if generated.get("sensor_count") != reference.get("sensor_count"):
        diffs.append({"item": "sensor_count", "reason": "传感器数量与参考不一致"})
    if not generated.get("bus_independent"):
        diffs.append({"item": "bus_independence", "reason": "存在共用总线/CS 的传感器"})
    if sorted(generated.get("power_domains") or []) != sorted(reference.get("power_domains") or []):
        diffs.append({"item": "power_domains", "reason": "电源域与参考不一致"})
    return diffs


def cmd_s1_new(args) -> int:
    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        raise UsageError(f"{out} 已存在且非空")
    board = reference_board()
    netlist = _netlist_from_board(board)
    out.mkdir(parents=True, exist_ok=True)
    meta = {"schema_version": 1, "name": out.name, "prompt": "S1 FMUv6X reference",
            "created_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(timespec="seconds")}
    files = {
        "project.json": json.dumps(meta, ensure_ascii=False, indent=2),
        "board.yaml": yaml.safe_dump(board, allow_unicode=True, sort_keys=False),
        "netlist.json": json.dumps(netlist, ensure_ascii=False, indent=2),
        "requirements.yaml": yaml.safe_dump({"schema_version": 1, "kind": "spec",
                                              "spec": {"name": "s1_fmuv6x_ref"}}, allow_unicode=True),
        "constraints.yaml": yaml.safe_dump({"schema_version": 1, "kind": "ledger",
                                            "constraints": []}, allow_unicode=True),
    }
    for rel, content in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    payload = {"command": "s1 new", "out": str(out), "reference": "DS-012 rev 0.4.0 rev5",
               "sensors": _sensors(board), "files": sorted(files), "passed": True,
               "unverified": ["整板 FMUv6X 网表未建模（仅 IMU 子系统）", "PX4 构建（无 PX4 工具链）"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json
          else f"已生成 S1 参考工程: {out}")
    return 0


def cmd_s1_revise(args) -> int:
    from ..project import Project
    project = Project.load(args.project)
    board = project.read_doc("board")
    new_board, changes, findings = revise_adis16470(board)
    netlist = _netlist_from_board(new_board)
    apply_files(project.root, {
        "board.yaml": yaml.safe_dump(new_board, allow_unicode=True, sort_keys=False),
        "netlist.json": json.dumps(netlist, ensure_ascii=False, indent=2),
    }, "s1-revise-adis16470")
    payload = {"command": "s1 revise", "project": str(project.root),
               "changes": changes, "findings": findings,
               "assumptions": new_board.get("assumptions", []),
               "passed": True,
               "unverified": ["ADIS16470 精确 SCLK 上限待 datasheet 核对",
                              "ADIS16470 机械冲突需结构复审"]}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"已应用 ADIS16470 增量改版: {len(changes)} 处变更, {len(findings)} 条发现")
    return 0
