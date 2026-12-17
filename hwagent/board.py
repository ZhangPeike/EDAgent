"""Board model: read/validate a board-model YAML and provide query helpers."""
from __future__ import annotations

from pathlib import Path

from .errors import SchemaError
from .knowledge.loader import detect_kind, load_file, validate_doc


class BoardModel:
    """Thin, read-only wrapper over a board-model document.

    A board model extends design §5.2 with:
      - ``instances``: {ref: {kind, value, ...}}
      - ``nets``:      {net: ["REF.PIN", ...]}
      - ``peripherals``: [{kind, for, value, ...}]  (design §5.2 shape)
    """

    def __init__(self, doc: dict):
        self.doc = doc

    # sections ------------------------------------------------------------
    @property
    def instances(self) -> dict:
        return self.doc.get("instances", {}) or {}

    @property
    def nets(self) -> dict:
        return self.doc.get("nets", {}) or {}

    @property
    def peripherals(self) -> list:
        return self.doc.get("peripherals", []) or []

    @property
    def supply(self) -> dict:
        return self.doc.get("supply", {}) or {}

    @property
    def rails(self) -> list:
        return (self.supply.get("rails") or [])

    @property
    def net_attributes(self) -> dict:
        """Per-net high-speed attributes (optional; absent => not analysed).

        Shape: {net: {net_class, pair, impedance_ohm, length_mm,
        intra_pair_skew_mm, stub_mm, reference_plane, termination,
        series_r_ohm, fmax_hz, rise_time_ps, ...}}
        """
        return self.doc.get("net_attributes", {}) or {}

    @property
    def stackup(self) -> dict:
        """Optional PCB stackup description (layer_count, layers[], impedance_targets[])."""
        return self.doc.get("stackup", {}) or {}

    # queries -------------------------------------------------------------
    def inst(self, ref: str) -> dict:
        return self.instances.get(ref, {}) or {}

    def net_members(self, net: str) -> list:
        return list(self.nets.get(net, []) or [])

    def refs_on_net(self, net: str) -> list:
        refs: list[str] = []
        for member in self.nets.get(net, []) or []:
            ref = member.split(".")[0]
            if ref not in refs:
                refs.append(ref)
        return refs

    def pin_net(self, ref: str, pin) -> str | None:
        needle = f"{ref}.{pin}"
        for net, members in self.nets.items():
            if needle in members:
                return net
        return None

    def nets_of_ref(self, ref: str) -> list:
        out = []
        for net, members in self.nets.items():
            if any(m.split(".")[0] == ref for m in members):
                out.append(net)
        return out

    def refs_of_kind(self, *kinds: str) -> list:
        return [r for r, i in self.instances.items() if i.get("kind") in kinds]

    def peripheral(self, kind: str) -> list:
        return [p for p in self.peripherals if p.get("kind") == kind]


def load_board(path: str | Path) -> BoardModel:
    doc = load_file(path)
    if not isinstance(doc, dict):
        raise SchemaError(f"{path}: not a mapping")
    kind = detect_kind(doc)
    if kind == "board-model":
        validate_doc(doc, "board-model")
    elif kind == "board-record":
        # A knowledge board record is not a checkable board model.
        raise SchemaError(f"{path}: board-record is not a board-model; add kind: board-model")
    else:
        raise SchemaError(f"{path}: not a board model (kind={kind})")
    return BoardModel(doc)


def board_from_dict(doc: dict) -> BoardModel:
    validate_doc(doc, "board-model") if doc.get("kind") == "board-model" else None
    return BoardModel(doc)
