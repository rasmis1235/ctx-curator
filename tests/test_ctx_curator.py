"""Unit, CLI, and security tests for ctx-curator."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC_DIR))

from ctx_curator.bundle import redact_secrets
from ctx_curator.graph import collect_context_nodes, extract_paths_from_traceback


class TestCtxCurator(unittest.TestCase):
    def test_follows_local_python_imports_with_depth_and_redaction(self) -> None:
        fake_secret = "ghp_" + "X" * 36
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "myapp"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "leaf.py").write_text(f"TOKEN = '{fake_secret}'\n", encoding="utf-8")
            (pkg / "helper.py").write_text("from .leaf import TOKEN\n", encoding="utf-8")
            (pkg / "app.py").write_text("from myapp.helper import TOKEN\nprint(TOKEN)\n", encoding="utf-8")

            nodes_d1 = collect_context_nodes([pkg / "app.py"], root, max_depth=1, redact_fn=redact_secrets)
            rels_d1 = [n.rel_path for n in nodes_d1]
            self.assertIn("src/myapp/app.py", rels_d1)
            self.assertIn("src/myapp/helper.py", rels_d1)
            self.assertNotIn("src/myapp/leaf.py", rels_d1)

            nodes_d2 = collect_context_nodes([pkg / "app.py"], root, max_depth=2, redact_fn=redact_secrets)
            by_rel = {n.rel_path: n for n in nodes_d2}
            self.assertIn("src/myapp/leaf.py", by_rel)
            self.assertNotIn(fake_secret, by_rel["src/myapp/leaf.py"].content)
            self.assertIn("[REDACTED]", by_rel["src/myapp/leaf.py"].content)

    def test_refuses_sensitive_env_and_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            root = outer_path / "repo"
            root.mkdir()
            (root / ".env").write_text("SECRET=123\n", encoding="utf-8")
            (outer_path / "secret.py").write_text("x=1\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                collect_context_nodes([root / ".env"], root)
            with self.assertRaises(ValueError):
                collect_context_nodes([Path("../secret.py")], root)

    def test_traceback_extraction_and_cli_token_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = root / "worker.py"
            mod.write_text("def run():\n    return 1\n" * 40, encoding="utf-8")
            tb = root / "err.log"
            tb.write_text(
                f'Traceback (most recent call last):\n  File "{mod}", line 2, in run\nRuntimeError: boom\n',
                encoding="utf-8",
            )
            extracted = extract_paths_from_traceback(tb.read_text(encoding="utf-8"), root.resolve())
            self.assertEqual([p.name for p in extracted], ["worker.py"])

            env = {**os.environ, "PYTHONPATH": str(SRC_DIR)}
            res = subprocess.run(
                [sys.executable, "-m", "ctx_curator", "--root", str(root), "--traceback", str(tb), "--format", "json", "--max-tokens", "5"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(res.returncode, 1, msg=res.stderr)
            payload = json.loads(res.stdout)
            self.assertTrue(payload["over_budget"])
            self.assertEqual(payload["file_count"], 1)


if __name__ == "__main__":
    unittest.main()
