"""Deterministic interface-check ops.

Each op: ``fn(board: BoardModel, params: dict) -> list[finding]``.
A finding is a dict: {scope, expected, measured, explanation, alternatives?}.
An op returns [] when the board has no applicable data (not-applicable == pass).
"""
from __future__ import annotations

import re

from ..tools import calc


# ----------------------------------------------------------------- helpers
def _parse_cap_nF(v):
    if isinstance(v, (int, float)):
        return float(v)
    if v is None:
        return None
    s = str(v).strip().lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    m = re.fullmatch(r"([0-9.]+)(pf|nf|uf|f)", s)
    if not m:
        return None
    n, u = float(m.group(1)), m.group(2)
    return {"pf": n / 1000.0, "nf": n, "uf": n * 1000.0, "f": n * 1e9}[u]


def _parse_ohm(v):
    if isinstance(v, (int, float)):
        return float(v)
    if v is None:
        return None
    s = str(v).strip().lower().replace("Ω", "").replace("ω", "").replace("ohm", "").replace(" ", "")
    m = re.fullmatch(r"([0-9.]+)([kmr]?)", s)
    if not m:
        return None
    n, u = float(m.group(1)), m.group(2)
    return {"": n, "r": n, "k": n * 1e3, "m": n * 1e6}[u]


def _inst_ohm(inst):
    return inst.get("value_ohm") if "value_ohm" in inst else _parse_ohm(inst.get("value"))


def _inst_cap_nF(inst):
    return inst.get("value_nF") if "value_nF" in inst else _parse_cap_nF(inst.get("value"))


def finding(scope, expected=None, measured=None, explanation="", alternatives=None, severity=None):
    d = {"scope": scope, "expected": expected, "measured": measured, "explanation": explanation}
    if alternatives is not None:
        d["alternatives"] = alternatives
    if severity:
        d["severity"] = severity
    return d


# --------------------------------------------------------------------- ops
def _pins_on(board, net, ref):
    return {m.split(".", 1)[1] for m in board.net_members(net)
            if m.split(".", 1)[0] == ref and "." in m}


def _cap_on_net_to_gnd(board, ref, net, min_nF):
    """A cited cap must physically bridge ``net`` (or a rail) and GND."""
    inst = board.inst(ref)
    if inst.get("kind") != "cap":
        return False
    nF = _inst_cap_nF(inst)
    if nF is None or nF < min_nF:
        return False
    gnd_pins = _pins_on(board, "GND", ref)
    if not gnd_pins:
        return False
    if net:
        rails = [net]
    else:
        rails = [r.get("name") for r in board.rails]
    for rail in rails:
        if rail and rail != "GND" and any(
                rp != gp for rp in _pins_on(board, rail, ref) for gp in gnd_pins):
            return True
    return False


def op_decoupling_present(board, params):
    min_nF = float(params.get("min_nF", 100))
    max_mm = params.get("max_mm")
    targets = params.get("targets")
    kinds = tuple(params.get("instance_kinds", ["ic", "mcu", "sensor"]))
    credited: dict[str, str] = {}   # cap ref -> the one IC it decouples
    viol = []
    for ref, inst in board.instances.items():
        if inst.get("kind") not in kinds:
            continue
        if targets is not None and ref not in targets:
            continue
        caps = [p for p in board.peripheral("decoupling") if p.get("for") == ref]
        ok = False
        for c in caps:
            nF = _parse_cap_nF(c.get("value_nF", c.get("value")))
            if nF is None or nF < min_nF:
                continue
            src = c.get("source_ref")
            if src:
                # A cited instance must really sit on this rail and GND, and a
                # single cap may not be credited to two ICs.
                if src in credited:
                    continue
                if not _cap_on_net_to_gnd(board, src, c.get("net"), min_nF):
                    continue
            if max_mm is not None:
                d = c.get("distance_mm")
                if d is None or float(d) > float(max_mm):
                    continue
            if src:
                credited[src] = ref
            ok = True
            break
        if not ok:
            exp = f">={min_nF}nF" + (f" @<={max_mm}mm" if max_mm is not None else "")
            viol.append(finding(ref, expected={"decoupling_nF": min_nF, "max_mm": max_mm},
                                measured={"caps": [c.get("value_nF", c.get("value")) for c in caps]},
                                explanation=f"{ref} 缺少满足要求的就近去耦"))
    return viol


def op_bulk_present(board, params):
    min_nF = float(params.get("min_nF", 1000))
    rails = params.get("rails") or [r.get("name") for r in board.rails]
    bulks = board.peripheral("bulk")
    viol = []
    for rail in rails:
        ok = False
        for b in bulks:
            if b.get("net") not in (rail, None) and b.get("rail") not in (rail, None):
                continue
            nF = _parse_cap_nF(b.get("value_nF", b.get("value")))
            if nF is not None and nF >= min_nF:
                ok = True
                break
        if not ok:
            viol.append(finding(rail, expected={"bulk_nF": min_nF}, measured={"bulks": len(bulks)},
                                explanation=f"轨 {rail} 缺少 bulk 电容(>={min_nF}nF)"))
    return viol


def op_level_pairs(board, params):
    pairs = board.doc.get("level_pairs") or params.get("pairs") or []
    want = params.get("checks")  # None => all sub-checks; else subset of domain/vol/voh
    viol = []
    for p in pairs:
        if want is None or "domain" in want:
            dv, rv = p.get("driver_v"), p.get("receiver_v")
            if dv is not None and rv is not None and abs(float(dv) - float(rv)) > 1e-9:
                if not p.get("converted") and not p.get("series_r"):
                    viol.append(finding(p.get("net"), expected="电平转换或串联电阻",
                                        measured={"driver_v": dv, "receiver_v": rv},
                                        explanation=f"驱动 {dv}V 直连接收 {rv}V，需要电平转换/串阻"))
        if want is None or "vol" in want:
            vol, vil = p.get("vol"), p.get("vil")
            if vol is not None and vil is not None and float(vol) > float(vil):
                viol.append(finding(p.get("net"), expected={"vol_le_vil": True},
                                    measured={"vol": vol, "vil": vil},
                                    explanation="驱动 Vol 高于接收 Vil，逻辑电平不兼容"))
        if want is None or "voh" in want:
            voh, vih = p.get("voh"), p.get("vih")
            if voh is not None and vih is not None and float(voh) < float(vih):
                viol.append(finding(p.get("net"), expected={"voh_ge_vih": True},
                                    measured={"voh": voh, "vih": vih},
                                    explanation="驱动 Voh 低于接收 Vih，高电平不可靠"))
    return viol


def op_pullup_range(board, params):
    nets = params.get("nets") or board.doc.get("i2c_nets") or []
    lo = float(params.get("min_ohm", 1000))
    hi = float(params.get("max_ohm", 10000))
    rail = params.get("rail")
    viol = []
    for net in nets:
        ok = False
        for m in board.net_members(net):
            ref = m.split(".")[0]
            inst = board.inst(ref)
            if inst.get("kind") != "resistor":
                continue
            r = _inst_ohm(inst)
            others = [n for n in board.nets_of_ref(ref) if n != net]
            if rail and rail not in others:
                continue
            if r is not None and lo <= r <= hi:
                ok = True
                break
        if not ok:
            viol.append(finding(net, expected={"min_ohm": lo, "max_ohm": hi},
                                explanation=f"{net} 缺少范围 {lo}-{hi}Ω 的上拉"))
    return viol


def op_cc_pulldown(board, params):
    nets = params.get("nets", ["CC1", "CC2"])
    lo = float(params.get("min_ohm", 4700))
    hi = float(params.get("max_ohm", 5600))
    gnd = params.get("gnd", "GND")
    viol = []
    for net in nets:
        if net not in board.nets:
            continue
        ok = False
        for m in board.net_members(net):
            ref = m.split(".")[0]
            inst = board.inst(ref)
            if inst.get("kind") != "resistor":
                continue
            r = _inst_ohm(inst)
            if gnd in board.nets_of_ref(ref) and r is not None and lo <= r <= hi:
                ok = True
                break
        if not ok:
            viol.append(finding(net, expected={"pulldown_ohm": [lo, hi], "to": gnd},
                                explanation=f"Type-C {net} 需要 {lo}-{hi}Ω 下拉到 {gnd}"))
    return viol


def op_pulled_defined(board, params):
    pins = params.get("pins") or board.doc.get("strap_pins") or []
    viol = []
    for p in pins:
        ref, pin = p.get("ref"), p.get("pin")
        net = board.pin_net(ref, pin) if ref is not None else None
        has_r = False
        if net:
            has_r = any(board.inst(m.split(".")[0]).get("kind") == "resistor"
                        for m in board.net_members(net))
        if not net or not has_r:
            viol.append(finding(f"{ref}.{pin}", expected="确定的上/下拉电平",
                                explanation="strap/boot 脚未定义电平(悬空)"))
    return viol


def op_rc_timing_period(board, params):
    tol = float(params.get("tol", 0.10))
    viol = []
    for p in board.peripheral("timing_rc"):
        ra = _parse_ohm(p.get("RA", p.get("RA_ohm")))
        rb = _parse_ohm(p.get("RB", p.get("RB_ohm")))
        c = _parse_cap_nF(p.get("CT", p.get("C_nF")))
        expected = p.get("period_s")
        if None in (ra, rb, c) or expected is None:
            continue
        period = calc.astable_period(ra, rb, c * 1e-9)
        if not calc.period_ok(period, float(expected), tol):
            viol.append(finding(p.get("for"), measured={"period_s": round(period, 4)},
                                expected={"period_s": expected, "tol": tol},
                                explanation="555 定时周期与设计不符"))
    return viol


def op_rc_duty(board, params):
    lo = float(params.get("min", 0.45))
    hi = float(params.get("max", 0.55))
    viol = []
    for p in board.peripheral("timing_rc"):
        ra = _parse_ohm(p.get("RA", p.get("RA_ohm")))
        rb = _parse_ohm(p.get("RB", p.get("RB_ohm")))
        if None in (ra, rb):
            continue
        duty = calc.astable_duty(ra, rb)
        if not lo <= duty <= hi:
            viol.append(finding(p.get("for"), measured={"duty": round(duty, 4)},
                                expected={"duty_range": [lo, hi]},
                                explanation="555 占空比超出需求区间"))
    return viol


def op_timer_no_dc_load(board, params):
    nets = params.get("nets") or board.doc.get("timer_nets") or []
    kinds = tuple(params.get("dc_load_kinds", ["bjt"]))
    viol = []
    for net in nets:
        for ref in board.refs_on_net(net):
            if board.inst(ref).get("kind") in kinds:
                viol.append(finding(net, measured={"loaded_by": ref},
                                    expected="仅高阻栅极/CMOS(零直流)",
                                    explanation="555 定时节点挂直流负载会导致振荡锁死(案例 L1)"))
    return viol


def op_led_current(board, params):
    max_ma = float(params.get("max_ma", 20))
    rail_v = params.get("rail_v")
    viol = []
    for p in board.peripheral("led_drive"):
        vs = p.get("vs", rail_v)
        vf = p.get("vf")
        r = _parse_ohm(p.get("r_ohm", p.get("r")))
        if vs is None or vf is None or not r:
            continue
        i_ma = calc.led_current_a(float(vs), float(vf), r) * 1000.0
        if i_ma > max_ma:
            viol.append(finding(p.get("led"), measured={"mA": round(i_ma, 2)},
                                expected={"max_mA": max_ma},
                                explanation="LED 限流电流超额定"))
    return viol


def op_uart_cross(board, params):
    links = params.get("links") or board.doc.get("uart_links") or []
    viol = []
    for link in links:
        a, b = link.get("a"), link.get("b")
        ia = board.inst(a).get("uart") or {}
        ib = board.inst(b).get("uart") or {}
        if not ia or not ib:
            continue
        atx, arx = board.pin_net(a, ia.get("tx")), board.pin_net(a, ia.get("rx"))
        btx, brx = board.pin_net(b, ib.get("tx")), board.pin_net(b, ib.get("rx"))
        if None in (atx, arx, btx, brx):
            continue
        if not (atx == brx and arx == btx):
            viol.append(finding(f"{a}<->{b}", measured={"a_tx": atx, "b_rx": brx},
                                expected="TX->RX 交叉",
                                explanation="UART TX/RX 未交叉连接"))
    return viol


def op_termination(board, params):
    buses = board.doc.get("buses") or []
    viol = []
    for b in buses:
        if b.get("type") == "rs485" and not b.get("termination_ohm"):
            viol.append(finding(b.get("net", "rs485"), expected={"termination_ohm": 120},
                                explanation="RS485 缺少终端电阻"))
    return viol


def op_power_budget(board, params):
    caps = {r.get("name"): r.get("capacity_ma") for r in board.rails}
    usage = {}
    for ref, inst in board.instances.items():
        rail, cur = inst.get("rail"), inst.get("current_ma")
        if rail and cur is not None:
            usage[rail] = usage.get(rail, 0.0) + float(cur)
    viol = []
    for rail, used in usage.items():
        cap = caps.get(rail)
        if cap is not None and used > float(cap):
            viol.append(finding(rail, measured={"used_ma": round(used, 2)},
                                expected={"capacity_ma": cap},
                                explanation="轨电流合计超电源能力"))
    return viol


def op_regulator_derating(board, params):
    margin = float(params.get("margin", 0.3))
    viol = []
    for ref, inst in board.instances.items():
        if inst.get("kind") not in ("ldo", "buck", "regulator"):
            continue
        rated, load = inst.get("rated_mA"), inst.get("load_mA")
        if rated is None or load is None:
            continue
        if not calc.derating_ok(float(rated), float(load), margin):
            viol.append(finding(ref, measured={"rated_mA": rated, "load_mA": load},
                                expected={"min_rated_mA": round((1 + margin) * float(load), 1)},
                                explanation="稳压器降额不足(需 >=1+margin)"))
    return viol


def op_reverse_protection(board, params):
    if not (board.doc.get("board", {}) or {}).get("protection_required"):
        return []
    required = params.get("required", ["fuse", "tvs", "reverse_diode"])
    have = {p.get("kind") for p in board.peripherals}
    missing = [k for k in required if k not in have]
    if missing:
        return [finding("power_input", expected={"peripherals": required},
                        measured={"have": sorted(x for x in have if x)},
                        explanation="电源输入缺少反接/浪涌保护: " + ",".join(missing))]
    return []


def op_spi_clock_limit(board, params):
    max_hz = params.get("max_hz")
    viol = []
    for ref, inst in board.instances.items():
        if inst.get("bus") != "spi":
            continue
        sclk = inst.get("sclk_hz")
        if sclk is None:
            continue
        lim = inst.get("sclk_max_hz", max_hz)
        if lim is not None and float(sclk) > float(lim):
            viol.append(finding(ref, measured={"sclk_hz": sclk}, expected={"max_hz": lim},
                                explanation="SPI SCLK 超过器件 datasheet 上限"))
    return viol


def op_spi_independence(board, params):
    field = params.get("field", "cs_net")
    seen: dict = {}
    for ref, inst in board.instances.items():
        if inst.get("bus") != "spi":
            continue
        net = inst.get(field)
        if net:
            seen.setdefault(net, []).append(ref)
    viol = []
    for net, devs in seen.items():
        if len(devs) > 1:
            viol.append(finding(net, measured={"shared_by": devs},
                                expected=f"每器件独立 {field}",
                                explanation=f"SPI {field} 被多器件共用"))
    return viol


def op_spi_power_domain(board, params):
    seen: dict = {}
    for ref, inst in board.instances.items():
        if inst.get("bus") != "spi":
            continue
        dom = inst.get("power_domain")
        if dom is not None:
            seen.setdefault(dom, []).append(ref)
    viol = []
    for dom, devs in seen.items():
        if len(devs) > 1:
            viol.append(finding(f"domain:{dom}", measured={"shared_by": devs},
                                expected="冗余域每器件独立电源域",
                                explanation="SPI 冗余器件共用电源域"))
    return viol


def op_mechanical_fit(board, params):
    enc = params.get("enclosure_mm") or board.doc.get("enclosure_mm")
    if not enc:
        return []
    w, h = float(enc.get("w")), float(enc.get("h"))
    alts = params.get("alternatives", [])
    viol = []
    for ref, inst in board.instances.items():
        size = inst.get("size_mm")
        if not size:
            continue
        sl = float(size.get("l", size.get("w", 0)))
        sw = float(size.get("w", size.get("h", 0)))
        if not (min(sl, sw) <= min(w, h) and max(sl, sw) <= max(w, h)):
            viol.append(finding(ref, measured={"size_mm": size}, expected={"enclosure_mm": enc},
                                explanation="模块机械尺寸超出安装空间",
                                alternatives=alts))
    return viol


# ------------------------------------------------------- high-speed (SI) ops
# Each op reads optional ``net_attributes`` / ``stackup`` fields and returns []
# when the board carries no such data (not-applicable == pass, zero regression).

def _net_attr(board, net, key, default=None):
    return (board.net_attributes.get(net) or {}).get(key, default)


def op_impedance_target(board, params):
    """Check declared impedance against the net class target and tolerance."""
    classes = params.get("net_classes") or {}
    if not classes:
        return []
    viol = []
    for net, attrs in board.net_attributes.items():
        cls = attrs.get("net_class")
        if cls not in classes:
            continue
        spec = classes[cls]
        z0 = spec.get("z0_ohm")
        tol = float(spec.get("tol_pct", 10)) / 100.0
        z = attrs.get("impedance_ohm")
        if z0 is None or z is None:
            continue
        z, z0 = float(z), float(z0)
        if abs(z - z0) / z0 > tol:
            viol.append(finding(net, expected={"z0_ohm": z0, "tol_pct": tol * 100},
                                measured={"z_ohm": z, "net_class": cls},
                                explanation=f"阻抗偏离 {cls} 目标"))
    return viol


def op_transmission_line_termination(board, params):
    """Flag nets long/fast enough to need a transmission-line termination."""
    er = float(params.get("er", 4.0))
    topology = params.get("topology", "microstrip")
    w, h = params.get("trace_width_mm"), params.get("dielectric_height_mm")
    viol = []
    for net, attrs in board.net_attributes.items():
        length = attrs.get("length_mm")
        tr = attrs.get("rise_time_ps")
        fmax = attrs.get("fmax_hz")
        if length is None:
            continue
        if tr is None and fmax:
            tr = 1e12 / float(fmax) * 0.35  # tr = 0.35/fmax
        if tr is None:
            continue
        if attrs.get("termination") not in (None, "none"):
            continue
        if calc.needs_termination(float(length), float(tr), er, topology, w, h):
            viol.append(finding(net, expected={"termination": "source|end|thevenin"},
                                measured={"length_mm": length, "rise_time_ps": tr},
                                explanation="延时 >= 上升时间一半，需端接"))
    return viol


def op_source_series_termination(board, params):
    """Check a series source resistor against R = Z0 - Rdriver."""
    z0 = float(params.get("z0_ohm", 50))
    r_driver = float(params.get("r_driver_ohm", 10))
    tol = float(params.get("tol_pct", 20)) / 100.0
    expect = calc.source_series_r(z0, r_driver)
    viol = []
    for net, attrs in board.net_attributes.items():
        if attrs.get("termination") != "source":
            continue
        r = attrs.get("series_r_ohm")
        if r is None:
            continue
        if abs(float(r) - expect) / expect > tol:
            viol.append(finding(net, expected={"series_r_ohm": round(expect, 1)},
                                measured={"series_r_ohm": r},
                                explanation="源端串联端接电阻不匹配 Z0-Rdriver"))
    return viol


def op_intra_pair_skew(board, params):
    """Check intra-pair skew (length delta within one differential pair)."""
    max_mm = float(params.get("max_skew_mm", 0.15))
    pairs: dict[str, list[float]] = {}
    for net, attrs in board.net_attributes.items():
        pair = attrs.get("pair")
        length = attrs.get("length_mm")
        if pair is None or length is None:
            continue
        pairs.setdefault(str(pair), []).append(float(length))
    viol = []
    for pair, lengths in pairs.items():
        if len(lengths) < 2:
            continue
        skew = max(lengths) - min(lengths)
        if skew > max_mm:
            viol.append(finding(pair, expected={"max_skew_mm": max_mm},
                                measured={"skew_mm": round(skew, 3)},
                                explanation="差分对内等长超差"))
    return viol


def op_stub_length(board, params):
    """Flag via/branch stubs longer than the allowed length."""
    max_mm = float(params.get("max_stub_mm", 12.7))  # 0.5 inch
    viol = []
    for net, attrs in board.net_attributes.items():
        stub = attrs.get("stub_mm")
        if stub is None:
            continue
        if float(stub) > max_mm:
            viol.append(finding(net, expected={"max_stub_mm": max_mm},
                                measured={"stub_mm": stub},
                                explanation="过孔/分支桩线过长"))
    return viol


def op_stackup_reference_plane(board, params):
    """Every signal layer must have an adjacent reference plane."""
    require = params.get("require_adjacent", True)
    if not require:
        return []
    stackup = board.stackup or {}
    layers = stackup.get("layers") or []
    viol = []
    for i, layer in enumerate(layers):
        if layer.get("type") != "signal":
            continue
        prev_plane = i > 0 and layers[i - 1].get("type") == "plane"
        next_plane = i < len(layers) - 1 and layers[i + 1].get("type") == "plane"
        if not (prev_plane or next_plane):
            viol.append(finding(str(layer.get("layer", i)),
                                expected={"adjacent_plane": True},
                                measured={"prev_plane": prev_plane, "next_plane": next_plane},
                                explanation="信号层缺少相邻参考平面"))
    return viol


def op_stackup_symmetric(board, params):
    """Prefer an even layer count with mirrored copper weight."""
    even = params.get("even_layers", True)
    stackup = board.stackup or {}
    count = stackup.get("layer_count")
    layers = stackup.get("layers") or []
    if count is None and layers:
        count = len(layers)
    viol = []
    if even and count is not None and int(count) % 2 != 0:
        viol.append(finding("stackup", expected={"even_layers": True},
                            measured={"layer_count": count},
                            explanation="奇数层叠层，易翘曲"))
    return viol


def op_pd_target_impedance(board, params):
    """Check the PDN target impedance Z = dV/dI for each rail."""
    dv = float(params.get("delta_v", 0.05))
    di = float(params.get("delta_i", 0.5))
    if di <= 0:
        return []
    limit_mohm = dv / di * 1000.0
    viol = []
    for rail in board.rails:
        target = rail.get("target_z_mohm")
        if target is None:
            continue
        if float(target) > limit_mohm:
            viol.append(finding(rail.get("name", "rail"),
                                expected={"target_z_mohm": round(limit_mohm, 2)},
                                measured={"target_z_mohm": target},
                                explanation="PDN 目标阻抗超标 (Z = dV/dI)"))
    return viol


def op_crosstalk_spacing(board, params):
    """3W rule: parallel runs must be spaced at least 3x trace width."""
    multiple = float(params.get("multiple", 3.0))
    viol = []
    for net, attrs in board.net_attributes.items():
        spacing = attrs.get("spacing_mm")
        w = attrs.get("trace_width_mm")
        parallel = attrs.get("parallel_len_mm")
        if spacing is None or w is None or parallel is None:
            continue
        if float(spacing) < multiple * float(w) - 1e-9:
            viol.append(finding(net, expected={"min_spacing_mm": round(multiple * float(w), 3)},
                                measured={"spacing_mm": spacing, "trace_width_mm": w},
                                explanation="平行走线间距不足 3W"))
    return viol


OP_REGISTRY = {
    "decoupling_present": op_decoupling_present,
    "bulk_present": op_bulk_present,
    "level_pairs": op_level_pairs,
    "pullup_range": op_pullup_range,
    "cc_pulldown": op_cc_pulldown,
    "pulled_defined": op_pulled_defined,
    "rc_timing_period": op_rc_timing_period,
    "rc_duty": op_rc_duty,
    "timer_no_dc_load": op_timer_no_dc_load,
    "led_current": op_led_current,
    "uart_cross": op_uart_cross,
    "termination": op_termination,
    "power_budget": op_power_budget,
    "regulator_derating": op_regulator_derating,
    "reverse_protection": op_reverse_protection,
    "spi_clock_limit": op_spi_clock_limit,
    "spi_independence": op_spi_independence,
    "spi_power_domain": op_spi_power_domain,
    "mechanical_fit": op_mechanical_fit,
    "impedance_target": op_impedance_target,
    "transmission_line_termination": op_transmission_line_termination,
    "source_series_termination": op_source_series_termination,
    "intra_pair_skew": op_intra_pair_skew,
    "stub_length": op_stub_length,
    "stackup_reference_plane": op_stackup_reference_plane,
    "stackup_symmetric": op_stackup_symmetric,
    "pd_target_impedance": op_pd_target_impedance,
    "crosstalk_spacing": op_crosstalk_spacing,
}


def run_op(op: str, board, params: dict) -> list:
    return OP_REGISTRY[op](board, params or {})
