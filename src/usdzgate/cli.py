"""Command-line interface for usdzgate implementing the strict 0 / 1 / 2 exit contract."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from usdzgate import __version__
from usdzgate.auditor import check_parity, check_usdz
from usdzgate.errors import UnableError, UsdzgateError
from usdzgate.models import (
    DEFAULT_MAX_SCALE_RATIO,
    DEFAULT_MAX_TEX_PX,
    DEFAULT_MAX_VRAM_MIB,
)
from usdzgate.reporter import render_report, write_report_bundle
from usdzgate.safety import (
    DEFAULT_MAX_FILE_BYTES,
    preflight_output_dir,
    redact_text,
)


class _StrictArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises UnableError so CLI usage errors strictly return exit code 2."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise UnableError("E_INVALID_ARGS", message)


def _ensure_utf8_stdio() -> None:
    """Enforce UTF-8 stdout/stderr cleanly on Windows without breaking in-memory test streams."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def _add_shared_flags(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--max-tex-px",
        type=int,
        default=DEFAULT_MAX_TEX_PX,
        help=f"Maximum allowed texture width/height in pixels (default: {DEFAULT_MAX_TEX_PX}).",
    )
    subparser.add_argument(
        "--max-vram-mib",
        type=float,
        default=DEFAULT_MAX_VRAM_MIB,
        help=f"Maximum allowed estimated RGBA8+mipmap texture VRAM in MiB (default: {DEFAULT_MAX_VRAM_MIB:.0f}).",
    )
    subparser.add_argument(
        "--format",
        dest="output_format",
        choices=("text", "json", "markdown", "html"),
        default="text",
        help="Stdout report format (default: text).",
    )
    subparser.add_argument(
        "--out",
        dest="out_dir",
        default=None,
        help="Create-only directory for report.json, report.md, and zero-script CSP report.html.",
    )
    subparser.add_argument(
        "--max-file-bytes",
        type=int,
        default=DEFAULT_MAX_FILE_BYTES,
        help=f"Maximum input asset size in bytes (default: {DEFAULT_MAX_FILE_BYTES}).",
    )


def _build_parser() -> _StrictArgumentParser:
    parser = _StrictArgumentParser(
        prog="usdzgate",
        description=(
            "Offline static Apple USDZ (64-byte ZIP mmap alignment, ZIP_STORED, metersPerUnit, upAxis, "
            "iOS AR Quick Look texture VRAM budget) and GLB<->USDZ cross-platform 3D delivery parity gate."
        ),
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print usdzgate version and exit 0.",
    )

    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser(
        "check",
        help="Audit an Apple .usdz asset for container alignment, spatial scale, and iOS AR Quick Look texture budgets.",
    )
    p_check.add_argument("usdz_path", help="Path to a .usdz asset.")
    _add_shared_flags(p_check)

    p_parity = sub.add_parser(
        "parity",
        help="Audit a .glb and .usdz pair for container compliance plus cross-platform scale, axis, and material parity.",
    )
    p_parity.add_argument("glb_path", help="Path to the web/Android .glb reference asset.")
    p_parity.add_argument("usdz_path", help="Path to the Apple iOS/visionOS .usdz asset.")
    p_parity.add_argument(
        "--max-scale-ratio",
        type=float,
        default=DEFAULT_MAX_SCALE_RATIO,
        help=f"Maximum allowed physical scale ratio between GLB and USDZ (default: {DEFAULT_MAX_SCALE_RATIO}).",
    )
    _add_shared_flags(p_parity)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = _build_parser()
    output_format = "text"
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        if args.version:
            sys.stdout.write(f"usdzgate {__version__}\n")
            return 0
        if args.command not in ("check", "parity"):
            raise UnableError("E_INVALID_ARGS", "Expected subcommand `check`, `parity`, or `--version`.")

        output_format = args.output_format
        if args.out_dir is not None:
            preflight_output_dir(args.out_dir)

        if args.command == "check":
            report = check_usdz(
                args.usdz_path,
                max_tex_px=args.max_tex_px,
                max_vram_mib=args.max_vram_mib,
                max_file_bytes=args.max_file_bytes,
            )
        else:
            report = check_parity(
                args.glb_path,
                args.usdz_path,
                max_scale_ratio=args.max_scale_ratio,
                max_tex_px=args.max_tex_px,
                max_vram_mib=args.max_vram_mib,
                max_file_bytes=args.max_file_bytes,
            )

        if args.out_dir is not None:
            report["written_reports"] = write_report_bundle(report, args.out_dir)

        sys.stdout.write(render_report(report, output_format))
        return int(report["exit_code"])

    except UsdzgateError as exc:
        safe_msg = redact_text(exc.message, scrub_secret_tokens=True)
        if output_format == "json":
            err_payload = {
                "usdzgate_version": __version__,
                "status": "unable",
                "exit_code": 2,
                "error_code": exc.code,
                "message": safe_msg,
            }
            sys.stderr.write(json.dumps(err_payload, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(f"[UNABLE] {exc.code}: {safe_msg}\n")
        return 2
    except Exception as exc:  # pragma: no cover - defensive fail-closed guard
        safe_msg = redact_text(str(exc), scrub_secret_tokens=True)
        sys.stderr.write(f"[UNABLE] E_INTERNAL: {safe_msg}\n")
        return 2
