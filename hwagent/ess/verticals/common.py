"""Shared helpers for industry templates."""
from __future__ import annotations

import json


def manifest(template: str, integrates: list[str], not_implemented: list[str],
             unverified: list[str]) -> str:
    return json.dumps({
        "schema_version": 1,
        "template": template,
        "level": "demo",
        "integrates": integrates,
        "not_implemented": not_implemented,
        "unverified": unverified,
        "honesty": "演示级模板；算法栈集成现成，不自研算法，非量产产品",
    }, ensure_ascii=False, indent=2) + "\n"


def readme(title: str, hardware: str, files: list[str], boundaries: list[str]) -> str:
    listing = "\n".join(f"- `{f}`" for f in files)
    bounds = "\n".join(f"- {b}" for b in boundaries)
    return f"""# {title}

> 演示级模板（非量产产品）；算法栈集成现成（不自研算法）。

## 硬件参考方向

{hardware}

## 生成文件

{listing}

## 诚实边界

{bounds}
"""
