"""JSON Schema for requirements + design intent (design §5.13 L1)."""
from __future__ import annotations

from jsonschema import Draft202012Validator

from ..errors import SchemaError

SUPPORTED_CIRCUITS = ("ne555_blinker_v1", "ch340n_usb_uart_v1",
                      "stm32f103_min_v1")

REQUIRED_SPEC_FIELDS = (
    "input", "loads", "interfaces", "environment", "dimensions",
    "cost", "certification", "mounting", "lifecycle",
)

DESIGN_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["circuit"],
    "properties": {
        "circuit": {"type": "string", "enum": list(SUPPORTED_CIRCUITS)},
        "params": {
            "type": "object",
            "properties": {
                "period_s": {"type": "number", "exclusiveMinimum": 0},
                "led_color": {"type": "string"},
                "indicators": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": True,
        },
    },
    "additionalProperties": False,
}

REQUIREMENTS_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["schema_version", "kind", "spec", "design"],
    "properties": {
        "schema_version": {"type": "integer"},
        "kind": {"const": "spec"},
        "spec": {
            "type": "object",
            "required": list(REQUIRED_SPEC_FIELDS),
            "properties": {
                "input": {"type": "object"},
                "loads": {"type": "array", "minItems": 1},
                "interfaces": {"type": "array", "minItems": 1},
                "environment": {"type": "object"},
                "dimensions": {
                    "type": "object",
                    "required": ["max_mm"],
                    "properties": {
                        "max_mm": {"type": "array", "items": {"type": "number"},
                                   "minItems": 2, "maxItems": 2},
                        "layers": {"type": "integer", "minimum": 1},
                    },
                    "additionalProperties": True,
                },
                "cost": {
                    "type": "object",
                    "required": ["cny_max"],
                    "properties": {"cny_max": {"type": "number", "exclusiveMinimum": 0}},
                    "additionalProperties": True,
                },
                "certification": {"type": "array"},
                "mounting": {"type": "object"},
                "lifecycle": {"type": "object"},
            },
            "additionalProperties": True,
        },
        "design": DESIGN_SCHEMA,
        "assumptions": {"type": "array"},
        "provenance": {"type": "object"},
    },
    "additionalProperties": True,
}

_VALIDATOR = Draft202012Validator(REQUIREMENTS_SCHEMA)


def validate_requirements(doc: dict) -> None:
    errors = sorted(_VALIDATOR.iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        loc = "/".join(map(str, first.path)) or "<root>"
        raise SchemaError(f"{loc}: {first.message}")
