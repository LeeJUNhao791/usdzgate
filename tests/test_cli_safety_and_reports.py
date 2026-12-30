"""Tests for CLI exit codes (0/1/2), create-only --out, path/secret redaction, symlink refusal, and CSP HTML."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests.test_parsers import _png_bytes
from usdzgate import __version__
from usdzgate.cli import main
from usdzgate.parsers.zip_layout import pack_aligned_usdz_bytes
from usdzgate.reporter import CSP_POLICY
from usdzgate.safety import redact_text

REPO_ROOT = Path(__file__).resolve().parent.parent
SOFA_GLB = REPO_ROOT / "examples" / "sofa.glb"
BROKEN_USDZ = REPO_ROOT / "examples" / "broken-sofa.usdz"
SHIP_USDZ = REPO_ROOT / "examples" / "ship-ready-sofa.usdz"


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestCliSafetyAndReports(unittest.TestCase):
    def test_version_flag(self) -> None:
        rc, out, err = _run_cli(["--version"])
        self.assertEqual(rc, 0)
        self.assertEqual(__version__, "0.1.0")
        self.assertEqual(out.strip(), "usdzgate 0.1.0")
        self.assertEqual(err, "")

    def test_bundled_fixtures_exit_codes_and_formats(self) -> None:
        rc0, out0, _ = _run_cli(["check", str(SHIP_USDZ)])
        self.assertEqual(rc0, 0)
        self.assertIn("[PASS]", out0)

        rc1, out1, _ = _run_cli(["check", str(BROKEN_USDZ), "--format", "json"])
        self.assertEqual(rc1, 1)
        data = json.loads(out1)
        self.assertEqual(data["exit_code"], 1)
        self.assertEqual(set(data["summary"]["counts_by_rule"].keys()), {"UZ101", "UZ102", "UZ201", "UZ301"})

        rc_p0, out_p0, _ = _run_cli(["parity", str(SOFA_GLB), str(SHIP_USDZ), "--format", "markdown"])
        self.assertEqual(rc_p0, 0)
        self.assertIn("# usdzgate parity Report — PASS", out_p0)

        rc_p1, out_p1, _ = _run_cli(["parity", str(SOFA_GLB), str(BROKEN_USDZ), "--format", "html"])
        self.assertEqual(rc_p1, 1)
        self.assertIn(CSP_POLICY, out_p1)
        self.assertNotIn("<script", out_p1.lower())

    def test_create_only_out_bundle_and_existing_dir_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "new-report-dir"
            rc, _, _ = _run_cli(["parity", str(SOFA_GLB), str(BROKEN_USDZ), "--out", str(out_dir)])
            self.assertEqual(rc, 1)
            for fname in ("report.json", "report.md", "report.html"):
                f = out_dir / fname
                self.assertTrue(f.exists(), f"Missing {fname}")

            html_text = (out_dir / "report.html").read_text(encoding="utf-8")
            self.assertIn(CSP_POLICY, html_text)
            self.assertNotIn("<script", html_text.lower())

            # Re-running against existing --out MUST fail closed with exit 2
            rc2, _, err2 = _run_cli(["check", str(SHIP_USDZ), "--out", str(out_dir)])
            self.assertEqual(rc2, 2)
            self.assertIn("E_OUTPUT_EXISTS", err2)

    def test_exit_2_invalid_inputs_traversal_and_symlink(self) -> None:
        # Missing file -> exit 2
        rc, _, err = _run_cli(["check", "nonexistent-model.usdz"])
        self.assertEqual(rc, 2)
        self.assertIn("E_FILE_NOT_FOUND", err)

        # Path traversal -> exit 2
        rc_t, _, err_t = _run_cli(["check", "../secret.usdz"])
        self.assertEqual(rc_t, 2)
        self.assertIn("E_PATH_TRAVERSAL", err_t)

        # Invalid numeric thresholds -> exit 2
        rc_b, _, _ = _run_cli(["check", str(SHIP_USDZ), "--max-tex-px", "0"])
        self.assertEqual(rc_b, 2)

        rc_s, _, _ = _run_cli(["parity", str(SOFA_GLB), str(SHIP_USDZ), "--max-scale-ratio", "0.5"])
        self.assertEqual(rc_s, 2)

        # Corrupt non-ZIP file -> exit 2
        with tempfile.TemporaryDirectory() as tmp:
            corrupt = Path(tmp) / "corrupt.usdz"
            corrupt.write_bytes(b"corrupt data not a zip")
            rc_c, _, err_c = _run_cli(["check", str(corrupt)])
            self.assertEqual(rc_c, 2)
            self.assertIn("E_CORRUPT_USDZ", err_c)

            # Symlink / reparse point refusal (guaranteed deterministic via mocked symlink check)
            with mock.patch("usdzgate.safety.is_symlink_or_reparse_point", return_value=True):
                rc_sym, _, err_sym = _run_cli(["check", str(SHIP_USDZ)])
                self.assertEqual(rc_sym, 2)
                self.assertIn("E_SYMLINK_REJECTED", err_sym)

    def test_redaction_and_html_xss_escaping(self) -> None:
        sample = (
            r"Error in C:\Users\alice\proj and /home/bob/assets and /Users/carol/work "
            "tokens: ghp_1234567890abcdef sk-proj1234567890 AKIA1234567890ABCD"
        )
        redacted = redact_text(sample)
        self.assertNotIn("alice", redacted)
        self.assertNotIn("bob", redacted)
        self.assertNotIn("carol", redacted)
        self.assertNotIn("ghp_1234567890abcdef", redacted)
        self.assertNotIn("sk-proj1234567890", redacted)
        self.assertNotIn("AKIA1234567890ABCD", redacted)
        self.assertIn("<USER_HOME>", redacted)
        self.assertIn("<REDACTED_SECRET>", redacted)

        # Verify secret + host path + XSS payload inside USDA external reference are redacted & escaped in HTML/JSON
        with tempfile.TemporaryDirectory() as tmp:
            evil_usda = (
                '#usda 1.0\n(\n    metersPerUnit = 1\n    upAxis = "Y"\n)\n'
                'def Shader "S" {\n'
                '    asset inputs:a = @C:/Users/alice/ghp_secretToken999999/<script>alert(1)</script>.png@\n'
                '}\n'
            ).encode("utf-8")
            evil_usdz = Path(tmp) / "evil.usdz"
            evil_usdz.write_bytes(pack_aligned_usdz_bytes([("root.usda", evil_usda), ("t.png", _png_bytes(64, 64))]))

            out_dir = Path(tmp) / "rep"
            rc, _, _ = _run_cli(["check", str(evil_usdz), "--out", str(out_dir)])
            self.assertEqual(rc, 1)

            rep_json = (out_dir / "report.json").read_text(encoding="utf-8")
            rep_html = (out_dir / "report.html").read_text(encoding="utf-8")
            for text, expected_home, expected_secret in (
                (rep_json, "<USER_HOME>", "<REDACTED_SECRET>"),
                (rep_html, "&lt;USER_HOME&gt;", "&lt;REDACTED_SECRET&gt;"),
            ):
                self.assertNotIn("alice", text)
                self.assertNotIn("ghp_secretToken999999", text)
                self.assertIn(expected_home, text)
                self.assertIn(expected_secret, text)
            self.assertNotIn("<script>alert(1)</script>", rep_html)
            self.assertIn("&lt;script&gt;", rep_html)

    def test_json_format_unable_error_on_stderr(self) -> None:
        rc, out, err = _run_cli(["check", "missing-file.usdz", "--format", "json"])
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertEqual(payload["status"], "unable")
        self.assertEqual(payload["exit_code"], 2)
        self.assertEqual(payload["error_code"], "E_FILE_NOT_FOUND")

    def test_error_stderr_redacts_host_paths_and_secrets(self) -> None:
        fake_path = os.path.join("C:\\Users\\alice", "ghp_1234567890abcdef", "missing.usdz")
        rc, _, err = _run_cli(["check", fake_path])
        self.assertEqual(rc, 2)
        self.assertNotIn("alice", err)
        self.assertNotIn("ghp_1234567890abcdef", err)
        self.assertIn("<USER_HOME>", err)
        self.assertIn("<REDACTED_SECRET>", err)


if __name__ == "__main__":
    unittest.main()
