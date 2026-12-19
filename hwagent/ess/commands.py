"""`hwagent fw` subcommands (design §9 ESS CLI)."""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from ..config import load_config
from ..errors import DesignError, HwagentError, UsageError
from ..fsutil import atomic_write_text
from ..knowledge import loader
from ..report.html import render_report
from ..safety import apply_files
from . import build as build_mod
from . import hil, static_check
from .fwgen import generate_firmware
from .migration import _load_equivalence, apply_migration, plan_migration
from .silicon import (build_silicon, check_dma_irq, check_pin_cross,
                      load_mcu_facts, validate_silicon)
from .spec import derive_firmware_spec, load_firmware_spec, validate_firmware_spec
from .targets import get_target


def _load_silicon(project) -> dict:
    p = Path(project.root) / "silicon.yaml"
    if not p.exists():
        raise UsageError(f"缺少 {p}，请先运行 fw init")
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise DesignError(f"{p} 不是映射")
    return doc


def _ess_summary(silicon: dict) -> dict:
    return {"mcu": silicon.get("mcu"), "clock_tree": silicon.get("clock_tree"),
            "pins": silicon.get("pins"), "dma": silicon.get("dma"),
            "irq": silicon.get("irq"), "sim_profiles": silicon.get("sim_profiles")}


def _read_ess(project) -> dict:
    return project.read_json("ess") or {}


def _write_ess(project, ess: dict) -> None:
    project.write_json("ess.json", ess)


def _render(project, ess: dict | None = None) -> None:
    """Best-effort report refresh; ESS must not break reporting."""
    try:
        board = project.read_doc("board")
        try:
            ledger = project.read_doc("constraints")
        except Exception:  # noqa: BLE001 - report still useful without a ledger
            ledger = {"constraints": []}
        verify = project.read_json("verify") or {
            "passed": False, "complete": False, "checks": [],
            "unverified": ["硬件验证未执行（verify.json 缺失）"],
            "findings": [], "repairs": [], "metrics": {}}
        html = render_report(title=f"{project.name} · hwagent",
                             verify=verify, board=board, ledger=ledger,
                             bom=[], assumptions=board.get("assumptions", []),
                             ess=ess)
        atomic_write_text(project.path("report"), html)
    except Exception:  # noqa: BLE001 - reporting is best effort
        pass


def _fw_payload(command: str, **kw) -> dict:
    return {"command": command, **kw}


def cmd_fw_init(args) -> int:
    project = _project(args.project)
    board = project.read_doc("board")
    netlist = project.read_json("netlist")
    if not isinstance(netlist, dict) or not netlist.get("pin_map"):
        raise UsageError("工程缺少 netlist.json，请先 hwagent new")
    mcu_mpn = args.mcu
    facts = load_mcu_facts(mcu_mpn)
    if args.spec:
        spec = load_firmware_spec(args.spec)
    else:
        spec = derive_firmware_spec(board_doc=board, mcu_mpn=mcu_mpn,
                                    family=facts["family"])
    validate_firmware_spec(spec)

    try:
        silicon = build_silicon(board_doc=board, netlist_doc=netlist,
                                mcu_mpn=mcu_mpn, facts=facts, firmware_spec=spec)
    except DesignError as e:
        payload = _fw_payload("fw init", status="fail", errors=[str(e)])
        _emit(args, payload)
        return 1
    errors = (validate_silicon(silicon, facts)
              + check_pin_cross(board, netlist, silicon, facts)
              + check_dma_irq(silicon, facts))
    if errors:
        payload = _fw_payload("fw init", status="fail", errors=errors)
        _emit(args, payload)
        return 1

    adapter = facts.get("target") or "stm32"
    if getattr(args, "target", "auto") == "px4":
        from . import s1 as s1mod
        px4_files, config = s1mod.generate_px4_config(board)
        ref = s1mod.reference_px4_config(board)
        diffs = s1mod.structured_diff(config, ref)
        if diffs:
            payload = _fw_payload("fw init", status="fail",
                                  errors=["PX4 结构化 diff 存在未解释差异: "
                                          + "; ".join(f"{d['item']}: {d['reason']}" for d in diffs)])
            _emit(args, payload)
            return 1
        files = dict(px4_files)
        required = tuple(px4_files)
        files["silicon.yaml"] = yaml.safe_dump(silicon, allow_unicode=True,
                                               sort_keys=False)
        files["firmware-spec.json"] = json.dumps(spec, ensure_ascii=False, indent=2)
        files["proposals/firmware.json"] = json.dumps(
            {"silicon": silicon, "firmware_spec": spec, "px4_diff": diffs},
            ensure_ascii=False, indent=2)

        def _validate_px4(staging: Path) -> None:
            loader.validate_doc(loader.load_file(staging / "silicon.yaml"), "silicon")
            loader.validate_doc(loader.load_file(staging / "firmware-spec.json"),
                                "firmware-spec")
            for rel in required:
                if not (staging / rel).exists():
                    raise DesignError(f"生成产物缺少 {rel}")

        apply_files(project.root, files, "fw-init-px4", validator=_validate_px4)
        ess = _read_ess(project)
        ess.update({"status": "initialized", "silicon": _ess_summary(silicon),
                    "files": len(files), "px4": config,
                    "px4_diff": diffs})
        _write_ess(project, ess)
        _render(project, ess)
        payload = _fw_payload(
            "fw init", status="initialized", passed=True,
            mcu=silicon["mcu"]["part"], target="px4",
            clock={"sysclk_hz": silicon["clock_tree"]["sysclk"]["hz"],
                   "apb1_hz": silicon["clock_tree"]["buses"]["APB1"]["hz"]},
            pins=len(silicon["pins"]), dma=len(silicon["dma"]),
            irq=len(silicon["irq"]), files=len(files),
            px4_diff=diffs,
            unverified=["PX4 构建验证（未安装 PX4 工具链）",
                        "PX4 板级配置与真实 px4_fmu-v6x 仓库 diff（未提供参考仓库）",
                        "实板 HIL（无实板）"])
        _emit(args, payload)
        return 0
    if adapter == "esp32":
        from .espgen import generate_esp32_firmware
        files = generate_esp32_firmware(silicon, spec)
        required = ("firmware/main/app_main.c", "firmware/CMakeLists.txt",
                    "firmware/sdkconfig.defaults")
    else:
        target = get_target(adapter)
        files = generate_firmware(silicon, spec, target)
        required = ("firmware/app/main.c", "firmware/drivers/hal.h",
                    "firmware/bsp/clock.c", "firmware/CMakeLists.txt",
                    "tests/fw/suite.yaml")
    files["silicon.yaml"] = yaml.safe_dump(silicon, allow_unicode=True,
                                           sort_keys=False)
    files["firmware-spec.json"] = json.dumps(spec, ensure_ascii=False, indent=2)
    files["proposals/firmware.json"] = json.dumps(
        {"silicon": silicon, "firmware_spec": spec}, ensure_ascii=False, indent=2)

    def _validate(staging: Path) -> None:
        loader.validate_doc(loader.load_file(staging / "silicon.yaml"), "silicon")
        loader.validate_doc(loader.load_file(staging / "firmware-spec.json"),
                            "firmware-spec")
        for rel in required:
            if not (staging / rel).exists():
                raise DesignError(f"生成产物缺少 {rel}")

    apply_files(project.root, files, "fw-init", validator=_validate)
    ess = _read_ess(project)
    ess.update({"status": "initialized", "silicon": _ess_summary(silicon),
                "files": len(files)})
    _write_ess(project, ess)
    _render(project, ess)
    payload = _fw_payload(
        "fw init", status="initialized", passed=True,
        mcu=silicon["mcu"]["part"],
        clock={"sysclk_hz": silicon["clock_tree"]["sysclk"]["hz"],
               "apb1_hz": silicon["clock_tree"]["buses"]["APB1"]["hz"]},
        pins=len(silicon["pins"]), dma=len(silicon["dma"]),
        irq=len(silicon["irq"]), files=len(files),
        unverified=list(silicon.get("sim_profiles", {}).get("qemu", {})
                        .get("limitations", [])))
    _emit(args, payload)
    return 0


def cmd_fw_build(args) -> int:
    project = _project(args.project)
    silicon = _load_silicon(project)
    result = build_mod.build(project, args.profile, silicon=silicon,
                             config=load_config())
    build_mod.write_report(project, result)
    ess = _read_ess(project)
    ess["build"] = result.to_dict()
    _write_ess(project, ess)
    _render(project, ess)
    _emit(args, result.to_dict())
    return 0 if result.passed else 1


def cmd_fw_check(args) -> int:
    project = _project(args.project)
    result = static_check.run_static_checks(project, args.profile,
                                            strict_warnings=args.strict)
    static_check.write_report(project, result)
    ess = _read_ess(project)
    ess["static"] = result.to_dict()
    _write_ess(project, ess)
    _render(project, ess)
    _emit(args, result.to_dict())
    return 0 if result.passed else 1


def cmd_fw_test(args) -> int:
    project = _project(args.project)
    payload = hil.run_fw_tests(project, args.target)
    project.write_json("firmware/test.json", payload)
    ess = _read_ess(project)
    ess["test"] = payload
    _write_ess(project, ess)
    _render(project, ess)
    _emit(args, payload)
    return 0 if payload.get("passed") else 1


def _migrate_cross_arch(args, project, current, facts, spec) -> int:
    from .migration import apply_cross_arch_migration, plan_cross_arch_migration
    plan = plan_cross_arch_migration(current, args.to, facts, spec)
    applied = apply_cross_arch_migration(project, plan, facts, spec)
    silicon_errors = (validate_silicon(plan.new_silicon, facts)
                      + check_dma_irq(plan.new_silicon, facts))
    build_res = build_mod._build_zephyr(project, Path(project.root).resolve())
    checks = [
        {"name": "silicon", "status": "pass" if not silicon_errors else "fail"},
        {"name": "build", "status": build_res.status},
        {"name": "static", "status": "unverified"},
        {"name": "sim", "status": "pass" if build_res.artifacts.get("sim_boot")
         else build_res.status if build_res.status == "unverified" else "unverified"},
    ]
    passed = not silicon_errors and build_res.status != "fail"
    ess = _read_ess(project)
    ess.update({"migration": plan.to_dict(), "silicon": _ess_summary(plan.new_silicon),
                "status": "applied_unverified" if passed else "failed",
                "build": build_res.to_dict()})
    _write_ess(project, ess)
    _render(project, ess)
    applied = {k: v for k, v in applied.items() if k != "command"}
    payload = _fw_payload(
        "fw migrate", status="applied_unverified" if passed else "failed",
        passed=passed, complete=False, **applied, checks=checks,
        unverified=[u.get("reason") for u in plan.unsupported]
        + list(build_res.unverified)
        + (["silicon 校验失败"] if silicon_errors else []))
    if silicon_errors:
        payload["errors"] = silicon_errors
    _emit(args, payload)
    return 0 if passed else 1


def cmd_fw_migrate(args) -> int:
    project = _project(args.project)
    current = _load_silicon(project)
    facts = load_mcu_facts(args.to)
    spec = project.read_json("firmware-spec.json") or derive_firmware_spec(
        board_doc=project.read_doc("board"), mcu_mpn=args.to)
    if getattr(args, "target", "stm32") == "zephyr":
        return _migrate_cross_arch(args, project, current, facts, spec)
    plan = plan_migration(current, args.to, facts, _load_equivalence(), spec,
                          policy=args.clock_policy)
    target = get_target(facts.get("target") or "stm32")
    applied = apply_migration(project, plan, target, spec)

    build_res = build_mod.build(project, "target", silicon=plan.new_silicon,
                                config=load_config())
    build_mod.write_report(project, build_res)
    static_res = static_check.run_static_checks(project, "target")
    static_check.write_report(project, static_res)
    host_res = hil.run_fw_tests(project, "host")
    sim_res = hil.run_fw_tests(project, "sim")

    silicon_errors = (validate_silicon(plan.new_silicon, facts)
                      + check_dma_irq(plan.new_silicon, facts))
    checks = [
        {"name": "silicon",
         "status": "pass" if not silicon_errors else "fail"},
        {"name": "build", "status": build_res.status},
        {"name": "static", "status": static_res.status},
        {"name": "host_suite", "status": host_res.get("status")},
        {"name": "sim", "status": sim_res.get("status")},
    ]
    passed = (not silicon_errors and build_res.passed and static_res.passed
              and host_res.get("passed") is True)
    complete = passed and sim_res.get("passed") is True
    ess = _read_ess(project)
    ess.update({"build": build_res.to_dict(), "static": static_res.to_dict(),
                "test": sim_res, "migration": plan.to_dict(),
                "silicon": _ess_summary(plan.new_silicon),
                "status": "applied_unverified" if passed else "failed"})
    _write_ess(project, ess)
    _render(project, ess)
    applied = {k: v for k, v in applied.items() if k != "command"}
    payload = _fw_payload(
        "fw migrate", status="applied_unverified" if passed else "failed",
        passed=passed, complete=complete,
        **applied, checks=checks,
        unverified=([u.get("reason") for u in plan.unsupported]
                    + (sim_res.get("unverified") or [])))
    _emit(args, payload)
    return 0 if passed else 1


def _project(path: str):
    from ..project import Project
    return Project.load(path)


def _emit(args, payload: dict) -> None:
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_fw(args) -> int:
    return {
        "init": cmd_fw_init,
        "build": cmd_fw_build,
        "check": cmd_fw_check,
        "test": cmd_fw_test,
        "migrate": cmd_fw_migrate,
    }[args.fw_cmd](args)


def cmd_app(args) -> int:
    """`hwagent app new drone-fc|ugv-av -o <dir>` (demo-level skeleton)."""
    import shutil
    from .verticals import build as build_vertical

    template = args.template
    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        raise UsageError(f"{out} 已存在且非空")
    files = build_vertical(template)
    out.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, content)
    if template == "drone-fc":
        tool = "px4" if (shutil.which("px4") or shutil.which("make")) else None
        unverified = [] if tool else ["PX4 构建（未安装 PX4 工具链）"]
    else:
        tool = "ros2" if (shutil.which("ros2") or shutil.which("colcon")) else None
        unverified = [] if tool else ["ROS2/TROS 构建（未安装 ros2/colcon）"]
    payload = {"command": "app new", "template": template, "out": str(out),
               "files": sorted(files), "level": "demo",
               "unverified": unverified + ["实板 HIL（无实板）"],
               "passed": True}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"已生成 {template} 模板: {out}（{len(files)} 个文件，演示级）")
        for u in payload["unverified"]:
            print(f"UNVERIFIED: {u}")
    return 0


def cmd_s1(args) -> int:
    from . import s1
    if args.s1_cmd == "new":
        return s1.cmd_s1_new(args)
    if args.s1_cmd == "revise":
        return s1.cmd_s1_revise(args)
    raise UsageError(f"unknown s1 subcommand: {args.s1_cmd}")
