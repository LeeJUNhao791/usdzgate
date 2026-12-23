"""Text, JSON, Markdown, and zero-script CSP HTML report renderers plus create-only --out bundle writer."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from usdzgate.safety import (
    create_output_dir,
    redact_data,
    redact_text,
    write_create_only_file,
)

CSP_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'none'"


def _esc(val: Any) -> str:
    return html.escape(redact_text(str(val), scrub_secret_tokens=True), quote=True)


def render_report_json(report: dict[str, Any]) -> str:
    """Render canonical redacted JSON report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    return json.dumps(safe, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def render_report_text(report: dict[str, Any]) -> str:
    """Render concise redacted terminal text report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    cmd = safe["command"]
    status = str(safe["status"]).upper()
    usdz = safe["usdz"]
    summary = safe["summary"]
    root = usdz.get("root_layer") or {}
    root_fmt = root.get("format", "none")
    root_ver = root.get("version") or "?"

    lines: list[str] = [
        f"[{status}] usdzgate {cmd} ({safe['elapsed_ms']:.2f} ms) | exit {safe['exit_code']} | "
        f"findings={summary['finding_count']}",
        f"  USDZ     : {usdz['path']} ({usdz['file_human']}, {usdz['member_count']} entries, "
        f"root={root_fmt} {root_ver}, stored={usdz['all_zip_stored']}, aligned64={usdz['all_aligned_64']})",
        f"  Textures : {usdz['texture_count']} embedded | max={usdz['max_texture_px_found']}px "
        f"(cap {safe['budgets']['max_tex_px']}px) | VRAM={usdz['total_texture_vram_human']} "
        f"(cap {safe['budgets']['max_vram_mib']:.1f} MiB)",
    ]
    if root_fmt == "usda":
        lines.append(
            f"  Spatial  : upAxis={root.get('up_axis') or 'omitted(Y)'} | "
            f"metersPerUnit={root.get('meters_per_unit')} | "
            f"physical_extents_m={root.get('physical_extents_m')}"
        )
    if cmd == "parity" and "glb" in safe:
        glb = safe["glb"]
        par = safe.get("parity", {})
        lines.append(
            f"  GLB      : {glb['path']} | extents_m={glb.get('extents_m')} | "
            f"images={glb['image_count']} | slots={glb['material_slots']}"
        )
        lines.append(
            f"  Parity   : scale_ratio={par.get('scale_ratio')} (cap {safe['budgets']['max_scale_ratio']}x) | "
            f"axis_swap={par.get('axis_swap_detected')}"
        )

    findings = safe.get("findings", [])
    if not findings:
        lines.append("  Result   : All checks passed with zero policy violations.")
    else:
        lines.append("  Findings :")
        for f in findings:
            lines.append(
                f"    - {f['rule_id']} [{f['severity'].upper()}] ({f['rule_name']}): {f['message']}"
            )
            lines.append(f"      Detail      : {f['detail']}")
            lines.append(f"      Remediation : {f['remediation']}")

    if safe.get("written_reports"):
        names = ", ".join(Path(p).name for p in safe["written_reports"].values())
        lines.append(f"  Reports  : {names} (create-only, zero-script CSP HTML)")

    return redact_text("\n".join(lines) + "\n", scrub_secret_tokens=True)


def render_report_markdown(report: dict[str, Any]) -> str:
    """Render redacted GitHub-flavored Markdown audit report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    cmd = safe["command"]
    status = str(safe["status"]).upper()
    usdz = safe["usdz"]
    summary = safe["summary"]
    root = usdz.get("root_layer") or {}

    lines: list[str] = [
        f"# usdzgate {cmd} Report — {status}",
        "",
        f"- **Version**: `usdzgate {safe['usdzgate_version']}`",
        f"- **Status**: `{safe['status']}` (exit `{safe['exit_code']}`, `{safe['elapsed_ms']} ms`)",
        f"- **USDZ Asset**: `{usdz['path']}` (`{usdz['file_human']}`, `{usdz['member_count']}` entries)",
        f"- **Container**: `ZIP_STORED={usdz['all_zip_stored']}` | `64B-aligned={usdz['all_aligned_64']}` | "
        f"root=`{root.get('format', 'none')}` (`{root.get('version', '?')}`)",
        f"- **Textures / VRAM**: `{usdz['texture_count']}` embedded, max `{usdz['max_texture_px_found']}px` "
        f"(cap `{safe['budgets']['max_tex_px']}px`), est. `{usdz['total_texture_vram_human']}` "
        f"(cap `{safe['budgets']['max_vram_mib']:.1f} MiB`)",
    ]
    if cmd == "parity" and "glb" in safe:
        glb = safe["glb"]
        par = safe.get("parity", {})
        lines.extend(
            [
                f"- **GLB Asset**: `{glb['path']}` | extents `{glb.get('extents_m')}` m | "
                f"images `{glb['image_count']}` | slots `{glb['material_slots']}`",
                f"- **Parity**: scale ratio `{par.get('scale_ratio')}` (cap `{safe['budgets']['max_scale_ratio']}x`) | "
                f"axis swap `{par.get('axis_swap_detected')}`",
            ]
        )

    lines.append(f"- **Findings**: `{summary['finding_count']}`")
    lines.append("")

    if summary["counts_by_rule"]:
        lines.extend(["## Findings by Rule", "", "| Rule | Count |", "| :--- | :---: |"])
        for rid, cnt in sorted(summary["counts_by_rule"].items()):
            lines.append(f"| `{rid}` | {cnt} |")
        lines.append("")

    findings = safe.get("findings", [])
    if not findings:
        lines.extend(["## Findings", "", "All checks passed with zero violations.", ""])
    else:
        lines.extend(["## Findings", ""])
        for idx, item in enumerate(findings, start=1):
            lines.append(
                f"### {idx}. `{item['rule_id']}` ({item['rule_name']}) — `{item['severity'].upper()}`"
            )
            lines.append("")
            lines.append(item["message"])
            lines.append("")
            lines.append(f"- **Detail**: `{item['detail']}`")
            lines.append(f"- **Remediation**: {item['remediation']}")
            lines.append("")

    return redact_text("\n".join(lines), scrub_secret_tokens=True)


def render_report_html(report: dict[str, Any]) -> str:
    """Render a zero-script, CSP-hardened standalone HTML audit report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    cmd = safe["command"]
    status = str(safe["status"]).lower()
    is_pass = status == "pass"
    usdz = safe["usdz"]
    summary = safe["summary"]
    root = usdz.get("root_layer") or {}

    badge_bg = "#065f46" if is_pass else "#7f1d1d"
    badge_fg = "#6ee7b7" if is_pass else "#fca5a5"
    status_label = "PASS (EXIT 0)" if is_pass else "FAIL (EXIT 1)"

    finding_blocks: list[str] = []
    for item in safe.get("findings", []):
        sev = str(item.get("severity", "medium")).lower()
        sev_color = "#f87171" if sev == "high" else ("#fbbf24" if sev == "medium" else "#38bdf8")
        finding_blocks.append(
            '<section class="finding">'
            '<div class="finding-head">'
            f'<span class="rule">{_esc(item["rule_id"])}</span>'
            f'<span class="rname">{_esc(item["rule_name"])}</span>'
            f'<span class="sev" style="color:{sev_color}">{_esc(sev.upper())}</span>'
            f'<span class="fam">{_esc(item["family"])}</span>'
            "</div>"
            f'<p class="msg">{_esc(item["message"])}</p>'
            f'<pre class="detail">{_esc(item["detail"])}</pre>'
            f'<p class="remedy"><strong>Remediation:</strong> {_esc(item["remediation"])}</p>'
            "</section>"
        )

    findings_html = (
        "\n".join(finding_blocks)
        if finding_blocks
        else '<section class="finding"><p class="msg">Zero UZ1xx-UZ4xx violations detected.</p></section>'
    )

    parity_subtitle = ""
    if cmd == "parity" and "glb" in safe:
        glb = safe["glb"]
        par = safe.get("parity", {})
        parity_subtitle = (
            f" &middot; glb={_esc(glb['path'])} &middot; scale_ratio={_esc(par.get('scale_ratio'))}"
        )

    align_val = "64B OK" if (usdz["all_zip_stored"] and usdz["all_aligned_64"]) else "DRIFT"
    align_sub = f"stored={usdz['all_zip_stored']} aligned64={usdz['all_aligned_64']}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="{html.escape(CSP_POLICY, quote=False)}">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>usdzgate {_esc(cmd)} Report — {_esc(status.upper())}</title>
  <style>
    body {{
      margin: 0;
      padding: 28px;
      background: #0b1020;
      color: #e2e8f0;
      font-family: system-ui, -apple-system, Segoe UI, sans-serif;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 980px; margin: 0 auto; }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 20px 24px;
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 12px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0; font-size: 22px; font-family: ui-monospace, Consolas, monospace; }}
    .badge {{
      padding: 6px 14px;
      border-radius: 999px;
      font-family: ui-monospace, Consolas, monospace;
      font-weight: 700;
      font-size: 13px;
      background: {badge_bg};
      color: {badge_fg};
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .card {{
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .label {{ font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.04em; }}
    .value {{ font-size: 18px; font-weight: 700; font-family: ui-monospace, Consolas, monospace; margin-top: 4px; }}
    .sub {{ font-size: 11px; color: #64748b; font-family: ui-monospace, Consolas, monospace; margin-top: 2px; }}
    .finding {{
      background: #0f172a;
      border: 1px solid #334155;
      border-radius: 10px;
      padding: 16px 18px;
      margin-bottom: 14px;
    }}
    .finding-head {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-bottom: 8px;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 13px;
    }}
    .rule {{ background: #1e293b; color: #38bdf8; padding: 2px 8px; border-radius: 6px; font-weight: 700; }}
    .rname {{ color: #f8fafc; font-weight: 600; }}
    .fam {{ color: #94a3b8; margin-left: auto; }}
    .msg {{ margin: 6px 0 8px; color: #cbd5e1; }}
    .remedy {{ margin: 8px 0 0; font-size: 13px; color: #93c5fd; }}
    .mono {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; color: #94a3b8; }}
    .detail {{
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 10px 12px;
      overflow-x: auto;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 12px;
      color: #fca5a5;
      margin: 6px 0 0;
    }}
    .footer {{ margin-top: 24px; font-size: 12px; color: #64748b; font-family: ui-monospace, Consolas, monospace; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1>usdzgate Apple USDZ &amp; GLB Parity Gate</h1>
        <div class="mono">usdzgate {_esc(safe['usdzgate_version'])} &middot; cmd={_esc(cmd)} &middot; usdz={_esc(usdz['path'])}{parity_subtitle} &middot; {_esc(safe['elapsed_ms'])} ms</div>
      </div>
      <div class="badge">{_esc(status_label)}</div>
    </div>
    <div class="grid">
      <div class="card"><div class="label">Container</div><div class="value">{_esc(align_val)}</div><div class="sub">{_esc(align_sub)}</div></div>
      <div class="card"><div class="label">Root USD</div><div class="value">{_esc(str(root.get('format', 'none')).upper())}</div><div class="sub">upAxis={_esc(root.get('up_axis') or 'Y')} mpu={_esc(root.get('meters_per_unit'))}</div></div>
      <div class="card"><div class="label">Est. Tex VRAM</div><div class="value">{_esc(usdz['total_texture_vram_human'])}</div><div class="sub">max {_esc(usdz['max_texture_px_found'])}px / cap {_esc(safe['budgets']['max_tex_px'])}px</div></div>
      <div class="card"><div class="label">Findings</div><div class="value">{_esc(summary['finding_count'])}</div><div class="sub">exit {_esc(safe['exit_code'])}</div></div>
    </div>
    {findings_html}
    <div class="footer">Generated offline by usdzgate (zero scripts, CSP-hardened, host paths redacted to &lt;USER_HOME&gt;, secrets scrubbed to &lt;REDACTED_SECRET&gt;).</div>
  </div>
</body>
</html>
"""


def render_report(report: dict[str, Any], output_format: str) -> str:
    """Dispatch report serialization by format (`text`, `json`, `markdown`, `html`)."""
    if output_format == "json":
        return render_report_json(report)
    if output_format == "markdown":
        return render_report_markdown(report)
    if output_format == "html":
        return render_report_html(report)
    return render_report_text(report)


def write_report_bundle(report: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    """Create a brand-new output directory and emit report.json, report.md, and zero-script CSP report.html."""
    created = create_output_dir(out_dir)
    json_path = write_create_only_file(created / "report.json", render_report_json(report))
    md_path = write_create_only_file(created / "report.md", render_report_markdown(report))
    html_path = write_create_only_file(created / "report.html", render_report_html(report))
    return {
        "report_json": redact_text(json_path.as_posix(), scrub_secret_tokens=True),
        "report_md": redact_text(md_path.as_posix(), scrub_secret_tokens=True),
        "report_html": redact_text(html_path.as_posix(), scrub_secret_tokens=True),
    }
