#!/usr/bin/env python3
"""Offline end-to-end demo for usdzgate.

Demonstrates:
  1. `usdzgate check examples/broken-sofa.usdz --out <new-dir>`
     catching UZ101 (ZIP compression + 64B misalignment), UZ102 (un-embedded ref),
     UZ201 (upAxis=Z + metersPerUnit=0.01), and UZ301 (8192x8192 / 356 MiB VRAM) -> exit 1
  2. `usdzgate parity examples/sofa.glb examples/broken-sofa.usdz`
     catching UZ401 (100x scale drift + Z-up mismatch) and UZ402 (texture parity drift) -> exit 1
  3. `usdzgate check examples/ship-ready-sofa.usdz`
     verifying 64-byte-aligned ZIP_STORED USDZ passes cleanly -> exit 0
  4. `usdzgate parity examples/sofa.glb examples/ship-ready-sofa.usdz`
     verifying 1.00x scale & PBR texture parity -> exit 0

Pass `--write-assets` (requires Pillow locally) to refresh docs/assets/usdzgate-demo-*.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from usdzgate import __version__
from usdzgate.auditor import check_parity, check_usdz
from usdzgate.reporter import write_report_bundle


def _build_svg(
    broken_check: dict[str, Any],
    broken_parity: dict[str, Any],
    clean_check: dict[str, Any],
    clean_parity: dict[str, Any],
) -> str:
    b_hits = broken_parity["summary"]["finding_count"]
    b_ms = broken_parity["elapsed_ms"]
    b_vram = broken_check["usdz"]["total_texture_vram_human"]
    b_ratio = broken_parity["parity"]["scale_ratio"]
    c_ms = clean_parity["elapsed_ms"]
    c_vram = clean_check["usdz"]["total_texture_vram_human"]
    c_ratio = clean_parity["parity"]["scale_ratio"]
    c_members = clean_check["usdz"]["member_count"]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="440" viewBox="0 0 960 440" role="img" aria-label="usdzgate broken USDZ fail vs 64-byte aligned ship-ready USDZ pass overview">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1020"/>
      <stop offset="100%" stop-color="#111933"/>
    </linearGradient>
    <linearGradient id="accentGreen" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#10b981"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
    <linearGradient id="accentRed" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ef4444"/>
      <stop offset="100%" stop-color="#f97316"/>
    </linearGradient>
  </defs>

  <rect width="960" height="440" rx="16" fill="url(#bg)"/>
  <rect x="1.5" y="1.5" width="957" height="437" rx="15" fill="none" stroke="#253252" stroke-width="2"/>

  <!-- Header -->
  <text x="36" y="48" fill="#f8fafc" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="24" font-weight="700">usdzgate</text>
  <rect x="172" y="27" width="164" height="26" rx="13" fill="#1e293b" stroke="#334155"/>
  <text x="254" y="44" text-anchor="middle" fill="#38bdf8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600">v{__version__}</text>
  <text x="36" y="76" fill="#94a3b8" font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="14">Offline static Apple USDZ 64-byte mmap alignment, iOS AR Quick Look VRAM, and GLB&lt;-&gt;USDZ parity gate</text>

  <!-- Left Panel: Broken USDZ + GLB Parity Fail -->
  <rect x="36" y="102" width="420" height="248" rx="12" fill="#0f172a" stroke="#7f1d1d" stroke-width="1.5"/>
  <rect x="52" y="118" width="248" height="24" rx="6" fill="#450a0a"/>
  <text x="176" y="134" text-anchor="middle" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">BROKEN-SOFA.USDZ vs SOFA.GLB</text>
  <text x="52" y="170" fill="#f87171" font-family="ui-monospace, Consolas, monospace" font-size="22" font-weight="700">FAIL (exit 1)</text>
  <rect x="292" y="146" width="148" height="28" rx="8" fill="#7f1d1d"/>
  <text x="366" y="165" text-anchor="middle" fill="#fee2e2" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">{b_hits} hits (UZ101-402)</text>
  <text x="52" y="192" fill="#94a3b8" font-family="ui-monospace, Consolas, monospace" font-size="12">Offline parity gate completed in {b_ms:.2f} ms</text>

  <rect x="52" y="210" width="388" height="12" rx="6" fill="#1e293b"/>
  <rect x="52" y="210" width="388" height="12" rx="6" fill="url(#accentRed)"/>

  <text x="52" y="248" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="12">UZ101-102: ZIP_DEFLATED, mod64!=0, @../ ref leak</text>
  <text x="52" y="272" fill="#fde68a" font-family="ui-monospace, Consolas, monospace" font-size="12">UZ201: upAxis=&quot;Z&quot; + metersPerUnit=0.01 cm trap</text>
  <text x="52" y="296" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="12">UZ301: 8192x8192 PNG ({b_vram} &gt; 128 MiB cap)</text>
  <text x="52" y="320" fill="#fde68a" font-family="ui-monospace, Consolas, monospace" font-size="12">UZ401-402: {b_ratio:.0f}x scale drift + missing normal map</text>

  <!-- Center Arrow -->
  <polygon points="468,214 494,226 468,238" fill="#38bdf8"/>

  <!-- Right Panel: Ship-Ready USDZ -->
  <rect x="504" y="102" width="420" height="248" rx="12" fill="#0f172a" stroke="#134e4a" stroke-width="1.5"/>
  <rect x="520" y="118" width="248" height="24" rx="6" fill="#064e3b"/>
  <text x="644" y="134" text-anchor="middle" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">SHIP-READY-SOFA.USDZ</text>
  <text x="520" y="170" fill="#34d399" font-family="ui-monospace, Consolas, monospace" font-size="22" font-weight="700">PASS (exit 0)</text>
  <rect x="772" y="146" width="136" height="28" rx="8" fill="#065f46"/>
  <text x="840" y="165" text-anchor="middle" fill="#ecfdf5" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">0 findings</text>
  <text x="520" y="192" fill="#94a3b8" font-family="ui-monospace, Consolas, monospace" font-size="12">{c_members} entries | 64B aligned | {c_ms:.2f} ms</text>

  <rect x="520" y="210" width="388" height="12" rx="6" fill="#1e293b"/>
  <rect x="520" y="210" width="388" height="12" rx="6" fill="url(#accentGreen)"/>

  <text x="520" y="248" fill="#cbd5e1" font-family="ui-monospace, Consolas, monospace" font-size="12">ZIP_STORED + 0x1986 64-byte LFH mmap alignment</text>
  <text x="520" y="272" fill="#cbd5e1" font-family="ui-monospace, Consolas, monospace" font-size="12">Y-up, metersPerUnit=1, {c_ratio:.2f}x GLB scale match</text>
  <text x="520" y="296" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12">2x 2048px textures ({c_vram} &lt;= 128 MiB budget)</text>
  <text x="520" y="320" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12">Create-only report.json / report.md / CSP HTML</text>

  <!-- Footer Metrics Strip -->
  <rect x="36" y="370" width="888" height="46" rx="10" fill="#0f172a" stroke="#1e293b"/>
  <text x="56" y="398" fill="#38bdf8" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="600">Python 3.11+ stdlib only</text>
  <text x="242" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="260" y="398" fill="#e2e8f0" font-family="ui-monospace, Consolas, monospace" font-size="12">100% offline deterministic</text>
  <text x="462" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="480" y="398" fill="#e2e8f0" font-family="ui-monospace, Consolas, monospace" font-size="12">USDZ 64B + GLB parity</text>
  <text x="688" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="706" y="398" fill="#34d399" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="600">Exit codes: 0 / 1 / 2</text>
</svg>
"""


def _write_demo_gif(
    gif_path: Path,
    broken_check: dict[str, Any],
    broken_parity: dict[str, Any],
    clean_check: dict[str, Any],
    clean_parity: dict[str, Any],
) -> None:
    """Render a crisp 15-second terminal demo GIF (1000x460, 12 frames = 15,000 ms) using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1000, 460
    font_candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    bold_candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]

    def load_font(paths: list[str], size: int) -> Any:
        for fp in paths:
            if Path(fp).exists():
                return ImageFont.truetype(fp, size)
        return ImageFont.load_default()

    font = load_font(font_candidates, 15)
    font_bold = load_font(bold_candidates, 15)
    font_title = load_font(bold_candidates, 14)
    font_small = load_font(font_candidates, 13)

    bc_ms = broken_check["elapsed_ms"]
    bc_hits = broken_check["summary"]["finding_count"]
    bc_vram = broken_check["usdz"]["total_texture_vram_human"]
    bp_ms = broken_parity["elapsed_ms"]
    bp_hits = broken_parity["summary"]["finding_count"]
    bp_ratio = broken_parity["parity"]["scale_ratio"]
    cc_ms = clean_check["elapsed_ms"]
    cc_vram = clean_check["usdz"]["total_texture_vram_human"]
    cp_ms = clean_parity["elapsed_ms"]
    cp_ratio = clean_parity["parity"]["scale_ratio"]

    c_bg = "#0b1020"
    c_chrome = "#111933"
    c_border = "#253252"
    c_text = "#e2e8f0"
    c_muted = "#94a3b8"
    c_cyan = "#38bdf8"
    c_green = "#34d399"
    c_red = "#f87171"
    c_amber = "#fbbf24"

    scene1_cmd: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ usdzgate check examples/broken-sofa.usdz --out ./usdz-report"),
    ]
    scene1_body: list[tuple[str, bool, str]] = [
        (
            c_red,
            True,
            f"[FAIL] usdzgate check ({bc_ms:.2f} ms) | exit 1 | findings={bc_hits}",
        ),
        (
            c_red,
            False,
            "  - UZ101 [HIGH] usdz-container-compression : 2 member(s) use ZIP_DEFLATED instead of ZIP_STORED",
        ),
        (
            c_red,
            False,
            "  - UZ101 [HIGH] usdz-64byte-alignment      : sofa.usda offset=39 (mod64=39 != 0)",
        ),
        (
            c_red,
            False,
            "  - UZ102 [HIGH] usdz-external-asset-ref    : path-traversal ref @../shared/fabric_normal.png@",
        ),
        (
            c_red,
            False,
            '  - UZ201 [HIGH] usdz-up-axis-mismatch      : upAxis="Z" instead of "Y" (AR Quick Look)',
        ),
        (
            c_red,
            False,
            "  - UZ201 [HIGH] usdz-meters-per-unit-trap  : metersPerUnit=0.01 (0.022m miniature sofa!)",
        ),
        (
            c_red,
            False,
            "  - UZ301 [HIGH] usdz-texture-resolution    : textures/fabric_8k.png is 8192x8192 > 4096px",
        ),
        (
            c_red,
            False,
            f"  - UZ301 [HIGH] usdz-texture-vram-budget   : est. {bc_vram} (1.33x mips) > 128.0 MiB",
        ),
        (c_cyan, False, "  [REPORT] Create-only: report.json, report.md, report.html (zero-script CSP)"),
        (c_red, True, "$ echo $?  -> 1  (Blocked non-compliant USDZ before iOS AR Quick Look!)"),
    ]

    scene2: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ usdzgate parity examples/sofa.glb examples/broken-sofa.usdz"),
        (
            c_red,
            True,
            f"[FAIL] usdzgate parity ({bp_ms:.2f} ms) | exit 1 | findings={bp_hits}",
        ),
        (c_text, False, "  GLB    : examples/sofa.glb | extents=[2.2, 0.85, 0.95] m | 2 PBR textures"),
        (c_text, False, "  USDZ   : examples/broken-sofa.usdz | physical=[0.022, 0.0095, 0.0085] m | 1 tex"),
        (c_red, False, '  - UZ401 [HIGH] parity-up-axis-drift       : glTF Y-up vs USDZ upAxis="Z"'),
        (
            c_red,
            False,
            f"  - UZ401 [HIGH] parity-scale-drift         : {bp_ratio:.2f}x physical scale drift (cap 1.05x)",
        ),
        (
            c_amber,
            False,
            "  - UZ402 [MED]  parity-texture-coverage    : GLB has 2 textures vs USDZ 1 (missing normal)",
        ),
        (c_muted, False, ""),
        (c_red, True, "$ echo $?  -> 1  (Caught 100x cm-vs-m drift & missing normal map!)"),
    ]

    scene3: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ usdzgate check examples/ship-ready-sofa.usdz"),
        (
            c_green,
            True,
            f"[PASS] usdzgate check ({cc_ms:.2f} ms) | exit 0 | stored=True | aligned64=True | findings=0",
        ),
        (c_text, False, f"  Textures : 2 embedded (2048px max) | VRAM={cc_vram} <= 128.0 MiB"),
        (c_muted, False, ""),
        (c_cyan, True, "$ usdzgate parity examples/sofa.glb examples/ship-ready-sofa.usdz"),
        (
            c_green,
            True,
            f"[PASS] usdzgate parity ({cp_ms:.2f} ms) | exit 0 | scale_ratio={cp_ratio:.2f}x | findings=0",
        ),
        (c_text, False, "  Spatial  : GLB [2.2, 0.85, 0.95] m == USDZ [2.2, 0.85, 0.95] m (Y-up)"),
        (c_text, False, "  Material : baseColor + normal embedded & matched across GLB and USDZ"),
        (c_muted, False, ""),
        (c_green, True, "$ echo $?  -> 0  (Cross-platform Web + iOS AR Quick Look pair verified!)"),
        (c_cyan, False, "Synthetic offline fixtures | Pure Python 3.11+ stdlib | 0 deps | Exit 0 / 1 / 2"),
    ]

    # 12 frames totaling exactly 15,000 ms
    frame_specs: list[tuple[str, list[tuple[str, bool, str]], int, float]] = [
        ("1/3 Checking Broken USDZ", scene1_cmd, 700, 0.08),
        ("1/3 Checking Broken USDZ", scene1_cmd + scene1_body[:3], 1000, 0.18),
        ("1/3 Checking Broken USDZ", scene1_cmd + scene1_body[:6], 1100, 0.30),
        ("1/3 Checking Broken USDZ", scene1_cmd + scene1_body[:8], 1200, 0.42),
        ("1/3 Checking Broken USDZ", scene1_cmd + scene1_body, 2500, 0.56),
        ("2/3 GLB<->USDZ Parity Fail", scene2[:2], 800, 0.64),
        ("2/3 GLB<->USDZ Parity Fail", scene2[:6], 1100, 0.72),
        ("2/3 GLB<->USDZ Parity Fail", scene2, 2100, 0.80),
        ("3/3 Ship-Ready USDZ Pass", scene3[:2], 700, 0.86),
        ("3/3 Ship-Ready USDZ Pass", scene3[:6], 900, 0.92),
        ("3/3 Ship-Ready USDZ Pass", scene3[:9], 900, 0.96),
        ("3/3 Ship-Ready USDZ Pass", scene3, 2000, 1.00),
    ]

    frames: list[Image.Image] = []
    durations: list[int] = []

    for stage_label, lines, duration_ms, progress in frame_specs:
        img = Image.new("RGB", (width, height), c_bg)
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle([(8, 8), (width - 9, height - 9)], radius=14, fill=c_bg, outline=c_border, width=2)
        draw.rounded_rectangle([(10, 10), (width - 11, 48)], radius=12, fill=c_chrome)
        draw.rectangle([(10, 34), (width - 11, 48)], fill=c_chrome)
        draw.line([(10, 48), (width - 11, 48)], fill=c_border, width=1)

        draw.ellipse([(26, 23), (38, 35)], fill="#ef4444")
        draw.ellipse([(46, 23), (58, 35)], fill="#f59e0b")
        draw.ellipse([(66, 23), (78, 35)], fill="#10b981")

        draw.text((96, 21), f"usdzgate v{__version__} — Apple USDZ & GLB Parity Gate", fill=c_text, font=font_title)
        pill_w = 256
        draw.rounded_rectangle([(width - pill_w - 22, 17), (width - 22, 41)], radius=10, fill="#1e293b", outline="#334155")
        draw.text((width - pill_w - 10, 22), stage_label, fill=c_cyan, font=font_small)

        y = 64
        line_h = 28
        for color, is_bold, text in lines:
            fnt = font_bold if is_bold else font
            draw.text((28, y), text, fill=color, font=fnt)
            y += line_h

        bar_y = height - 28
        draw.rounded_rectangle([(28, bar_y), (width - 28, bar_y + 8)], radius=4, fill="#1e293b")
        fill_w = max(12, int((width - 56) * progress))
        bar_color = c_green if progress >= 0.85 else (c_amber if progress >= 0.60 else c_red)
        draw.rounded_rectangle([(28, bar_y), (28 + fill_w, bar_y + 8)], radius=4, fill=bar_color)

        frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=64))
        durations.append(duration_ms)

    gif_path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        gif_path,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    write_assets = "--write-assets" in args
    custom_assets_dir: Path | None = None
    for idx, tok in enumerate(args):
        if tok == "--assets-dir" and idx + 1 < len(args):
            custom_assets_dir = Path(args[idx + 1])

    sofa_glb = ROOT / "examples" / "sofa.glb"
    broken_usdz = ROOT / "examples" / "broken-sofa.usdz"
    ship_usdz = ROOT / "examples" / "ship-ready-sofa.usdz"

    out_lines: list[str] = []

    def emit(line: str = "") -> None:
        out_lines.append(line)
        print(line)

    emit("=== usdzgate offline Apple USDZ & GLB<->USDZ parity gate demo ===\n")

    # 1. Broken USDZ check + create-only report bundle -> exit 1
    with tempfile.TemporaryDirectory(prefix="usdzgate_demo_") as tmp:
        report_dir = Path(tmp) / "usdzgate-report"
        broken_check = check_usdz(broken_usdz)
        written = write_report_bundle(broken_check, report_dir)

        assert broken_check["exit_code"] == 1
        assert {"UZ101", "UZ102", "UZ201", "UZ301"} == set(broken_check["summary"]["counts_by_rule"].keys())

        emit(f"[1/4] check examples/broken-sofa.usdz --out <new-dir> ({broken_check['elapsed_ms']:.2f} ms)")
        emit(
            f"      Result          : FAIL (exit {broken_check['exit_code']}) | "
            f"stored={broken_check['usdz']['all_zip_stored']} | "
            f"aligned64={broken_check['usdz']['all_aligned_64']} | "
            f"VRAM={broken_check['usdz']['total_texture_vram_human']}"
        )
        emit(f"      Rule counts     : {json.dumps(broken_check['summary']['counts_by_rule'])}")
        for finding in broken_check["findings"]:
            emit(f"      - {finding['rule_id']} [{finding['severity'].upper()}] ({finding['rule_name']}) — {finding['message']}")
        emit(
            f"      Reports written : {', '.join(Path(p).name for p in written.values())} "
            "(create-only, zero-script CSP HTML)\n"
        )

    # 2. Broken USDZ vs reference GLB parity -> exit 1 (UZ101-UZ402)
    broken_parity = check_parity(sofa_glb, broken_usdz)
    assert broken_parity["exit_code"] == 1
    assert {"UZ101", "UZ102", "UZ201", "UZ301", "UZ401", "UZ402"} == set(
        broken_parity["summary"]["counts_by_rule"].keys()
    )
    emit(f"[2/4] parity examples/sofa.glb examples/broken-sofa.usdz ({broken_parity['elapsed_ms']:.2f} ms)")
    emit(
        f"      Result          : FAIL (exit {broken_parity['exit_code']}) | "
        f"glb_extents={broken_parity['glb']['extents_m']} m | "
        f"usdz_physical={broken_parity['parity']['usdz_physical_extents_m']} m | "
        f"scale_ratio={broken_parity['parity']['scale_ratio']}x"
    )
    emit(f"      Rule counts     : {json.dumps(broken_parity['summary']['counts_by_rule'])}")
    for finding in broken_parity["findings"]:
        if finding["family"] == "UZ4xx":
            emit(f"      - {finding['rule_id']} [{finding['severity'].upper()}] ({finding['rule_name']}) — {finding['message']}")
    emit("")

    # 3. Ship-ready 64-byte aligned USDZ check -> exit 0
    clean_check = check_usdz(ship_usdz)
    assert clean_check["exit_code"] == 0 and clean_check["summary"]["finding_count"] == 0
    emit(f"[3/4] check examples/ship-ready-sofa.usdz ({clean_check['elapsed_ms']:.2f} ms)")
    emit(
        f"      Result          : PASS (exit {clean_check['exit_code']}) | "
        f"stored={clean_check['usdz']['all_zip_stored']} | "
        f"aligned64={clean_check['usdz']['all_aligned_64']} | "
        f"textures={clean_check['usdz']['texture_count']} | "
        f"VRAM={clean_check['usdz']['total_texture_vram_human']} | findings=0\n"
    )

    # 4. Ship-ready USDZ vs GLB parity -> exit 0
    clean_parity = check_parity(sofa_glb, ship_usdz)
    assert clean_parity["exit_code"] == 0 and clean_parity["summary"]["finding_count"] == 0
    emit(f"[4/4] parity examples/sofa.glb examples/ship-ready-sofa.usdz ({clean_parity['elapsed_ms']:.2f} ms)")
    emit(
        f"      Result          : PASS (exit {clean_parity['exit_code']}) | "
        f"scale_ratio={clean_parity['parity']['scale_ratio']}x | "
        f"axis_swap={clean_parity['parity']['axis_swap_detected']} | "
        f"slots={clean_parity['parity']['usdz_material_slots']} | findings=0"
    )

    total_ms = (
        broken_check["elapsed_ms"]
        + broken_parity["elapsed_ms"]
        + clean_check["elapsed_ms"]
        + clean_parity["elapsed_ms"]
    )
    emit(
        f"\nTotal offline pipeline time: {total_ms:.2f} ms "
        "(synthetic offline fixtures, zero network calls, zero third-party runtime deps)"
    )

    if write_assets:
        assets_dir = custom_assets_dir if custom_assets_dir is not None else (ROOT / "docs" / "assets")
        assets_dir.mkdir(parents=True, exist_ok=True)
        (assets_dir / "usdzgate-demo-transcript.txt").write_text(
            "\n".join(out_lines) + "\n", encoding="utf-8", newline="\n"
        )
        (assets_dir / "usdzgate-demo.svg").write_text(
            _build_svg(broken_check, broken_parity, clean_check, clean_parity),
            encoding="utf-8",
            newline="\n",
        )
        _write_demo_gif(
            assets_dir / "usdzgate-demo.gif",
            broken_check,
            broken_parity,
            clean_check,
            clean_parity,
        )
        print(f"\n[ASSETS] Refreshed transcript, SVG, and GIF in {assets_dir.as_posix()}/")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
