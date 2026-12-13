"""Regenerate the RAG PDF fixtures (dev tool; NOT imported by tests).

  adis_note_en.pdf     -- hand-built minimal ASCII PDF (no deps)
  555_timer_note_zh.pdf -- matplotlib (Agg) + a system CJK TTF

Why matplotlib for the Chinese sample: it subsets with fontTools and writes a
proper TrueType (Type-42) font with a /ToUnicode CMap, so BOTH the rendered
glyphs and the extractable text are correct. Two pitfalls avoided:
  * reportlab 3.6.x wrote the CJK subset as an 8-bit simple font with no
    /Encoding -> viewers drew wrong glyphs (text layer still ok).
  * matplotlib defaults to pdf.fonttype=3 (Type 3, poor extraction) -> we force
    pdf.fonttype=42.

Usage:  python gen_pdfs.py          (run from this directory)
Requires for the Chinese sample: matplotlib, and DroidSansFallbackFull.ttf.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
# AR PL UMing: TrueType outlines (glyf) with Latin + CJK coverage -> embeds
# cleanly as Type-42 (Noto CJK is CFF/OpenType and triggers a font-type/embedded
# mismatch; DroidSansFallback lacks some Latin glyphs like 'n'/'b').
CJK_TTF = "/usr/share/fonts/truetype/arphic/uming.ttc"


def build_en(path: Path) -> None:
    lines = [
        "ADIS16470 SPI interface notes",
        "SPI SCLK must stay at or below about 1 MHz for the ADIS16470.",
        "Keep chip-select (CS) and data-ready (DRDY) dedicated per device.",
        "Each redundant IMU must use an independent power domain.",
    ]
    content = "\n".join(["BT", "/F1 12 Tf"] +
                        [f"1 0 0 1 72 {720 - 20 * i} Tm ({ln}) Tj" for i, ln in enumerate(lines)] +
                        ["ET"]).encode("latin-1")
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        b"<</Length %d>>stream\n" % len(content) + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    n = len(objs) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % n
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (n, xref)
    path.write_bytes(out)


def build_zh(path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 42  # TrueType subset (NOT Type3)
    from matplotlib import pyplot as plt
    from matplotlib.font_manager import FontProperties

    fp = FontProperties(fname=CJK_TTF)
    fig = plt.figure(figsize=(8.27, 11.69))  # A4
    fig.text(0.08, 0.92, "555 定时电路笔记", fontproperties=fp, fontsize=15, va="top")
    fig.text(0.08, 0.87,
             "呼吸灯周期 t = 1.1 x R x C。本案例 RA=100k、RB=1.5M、CT=1uF，周期约 2.15 秒。",
             fontproperties=fp, fontsize=12, va="top")
    fig.text(0.08, 0.82,
             "去耦：每个 IC 电源脚至少 100nF；电源轨需要 1uF 以上的 bulk 电容。",
             fontproperties=fp, fontsize=12, va="top")
    fig.savefig(str(path), format="pdf", metadata={"CreationDate": None})
    plt.close(fig)


if __name__ == "__main__":
    build_en(HERE / "adis_note_en.pdf")
    build_zh(HERE / "555_timer_note_zh.pdf")
    print("regenerated:", *sorted(p.name for p in HERE.glob("*.pdf")))
