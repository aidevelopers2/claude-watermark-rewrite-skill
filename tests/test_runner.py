"""Tests for integrations/watermarks-remover/run.py.

The real hook lives in another project, so these tests use a stand-in script
with the same command line: a path, -o OUTPUT and --tactic NAME. The stand-in
records which settings it was given, never the key itself.
"""
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "integrations", "watermarks-remover"))
import run as runner  # noqa: E402

ORIGINAL = (
    "The quarterly report shows that revenue grew by 12% compared with last year, "
    "while operating costs stayed flat at 4.5 million dollars across all three regions. "
    "Management expects the same trend to continue through the first half of 2027."
)
REWRITTEN = (
    "Compared with a year ago, revenue is up 12% according to the report for the quarter. "
    "Across all three regions, the cost of operations held steady at 4.5 million dollars. "
    "Leaders think this pattern will carry on until mid 2027."
)

STAND_IN = textwrap.dedent(
    '''
    import argparse, json, os, sys
    p = argparse.ArgumentParser()
    p.add_argument("path")
    p.add_argument("-o", "--output")
    p.add_argument("--tactic", default="paraphrase")
    a = p.parse_args()
    if os.environ.get("STAND_IN_FAIL"):
        print("rewrite failed: stand-in was told to fail", file=sys.stderr)
        sys.exit(1)
    seen = {k: os.environ.get(k) for k in (
        "WATERMARKS_REWRITE_BACKEND", "WATERMARKS_REWRITE_BASE_URL",
        "WATERMARKS_REWRITE_MODEL", "WATERMARKS_REWRITE_ALLOW_REMOTE")}
    seen["has_key"] = bool(os.environ.get("WATERMARKS_REWRITE_API_KEY"))
    seen["tactic"] = a.tactic
    with open(a.output + ".seen.json", "w", encoding="utf-8") as f:
        json.dump(seen, f)
    with open(a.output, "w", encoding="utf-8") as f:
        f.write(os.environ["STAND_IN_OUTPUT"])
    '''
)

KEYS = ("CLAUDEREWRITE_API_KEY", "WATERMARKS_REWRITE_BACKEND", "WATERMARKS_REWRITE_BASE_URL",
        "WATERMARKS_REWRITE_MODEL", "WATERMARKS_REWRITE_API_KEY", "WATERMARKS_REWRITE_ALLOW_REMOTE",
        "STAND_IN_FAIL", "STAND_IN_OUTPUT")


class Runner(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.get(k) for k in KEYS}
        for k in KEYS:
            os.environ.pop(k, None)
        os.environ["STAND_IN_OUTPUT"] = REWRITTEN
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "wr")
        os.makedirs(os.path.join(self.repo, "service", "scripts"))
        with open(os.path.join(self.repo, "service", "scripts", "rewrite_text.py"), "w", encoding="utf-8") as f:
            f.write(STAND_IN)
        self.draft = os.path.join(self.tmp.name, "draft.txt")
        with open(self.draft, "w", encoding="utf-8") as f:
            f.write(ORIGINAL)
        self.out = os.path.join(self.tmp.name, "out.txt")

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def call(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = runner.main([self.draft, "--repo", self.repo, "-o", self.out, *extra])
        return code, out.getvalue(), err.getvalue()

    def test_hosted_backend_passes_the_hook_settings_and_measures(self):
        os.environ["CLAUDEREWRITE_API_KEY"] = "test-key-not-real"
        code, out, _ = self.call("--json")
        self.assertEqual(code, 0)
        with open(self.out + ".seen.json", encoding="utf-8") as f:
            seen = json.load(f)
        self.assertEqual(seen["WATERMARKS_REWRITE_BACKEND"], "openai-compatible")
        self.assertEqual(seen["WATERMARKS_REWRITE_BASE_URL"], "https://removeclaudewatermark.com/api")
        self.assertEqual(seen["WATERMARKS_REWRITE_MODEL"], "clauderewrite")
        self.assertEqual(seen["WATERMARKS_REWRITE_ALLOW_REMOTE"], "1")
        self.assertTrue(seen["has_key"])
        self.assertEqual(seen["tactic"], "paraphrase")
        result = json.loads(out)
        self.assertEqual(result["backend"], "clauderewrite")
        self.assertEqual(result["missing_figures"], [])
        self.assertLess(result["copied_share"], 0.2)
        self.assertNotIn("test-key-not-real", out)

    def test_report_text(self):
        os.environ["CLAUDEREWRITE_API_KEY"] = "test-key-not-real"
        code, out, _ = self.call()
        self.assertEqual(code, 0)
        self.assertIn("Wording changed:", out)
        self.assertIn("It is not a watermark test.", out)

    def test_identical_output_reads_as_fully_copied(self):
        os.environ["CLAUDEREWRITE_API_KEY"] = "test-key-not-real"
        os.environ["STAND_IN_OUTPUT"] = ORIGINAL
        code, out, _ = self.call("--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["copied_share"], 1.0)

    def test_own_settings_are_passed_through(self):
        os.environ["WATERMARKS_REWRITE_BACKEND"] = "ollama"
        os.environ["WATERMARKS_REWRITE_MODEL"] = "llama3.2"
        code, _, _ = self.call("--backend", "env", "--tactic", "humanize")
        self.assertEqual(code, 0)
        with open(self.out + ".seen.json", encoding="utf-8") as f:
            seen = json.load(f)
        self.assertEqual(seen["WATERMARKS_REWRITE_BACKEND"], "ollama")
        self.assertEqual(seen["tactic"], "humanize")
        self.assertFalse(seen["has_key"])

    def test_nothing_configured(self):
        code, _, err = self.call()
        self.assertEqual(code, 2)
        self.assertIn("No rewriting model is configured", err)

    def test_refuses_a_claude_model(self):
        os.environ["WATERMARKS_REWRITE_BACKEND"] = "openai-compatible"
        os.environ["WATERMARKS_REWRITE_MODEL"] = "anthropic/claude-sonnet-5-5"
        code, _, err = self.call("--backend", "env")
        self.assertEqual(code, 2)
        self.assertIn("Claude model", err)

    def test_hosted_backend_refuses_translation_tactics(self):
        os.environ["CLAUDEREWRITE_API_KEY"] = "test-key-not-real"
        code, _, err = self.call("--tactic", "backtranslate")
        self.assertEqual(code, 2)
        self.assertIn("same-language", err)

    def test_missing_checkout(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = runner.main([self.draft, "--repo", os.path.join(self.tmp.name, "nope")])
        self.assertEqual(code, 2)

    def test_hook_failure_is_reported(self):
        os.environ["CLAUDEREWRITE_API_KEY"] = "test-key-not-real"
        os.environ["STAND_IN_FAIL"] = "1"
        code, _, err = self.call()
        self.assertEqual(code, 3)
        self.assertIn("status 1", err)

    def test_origin_model(self):
        self.assertFalse(runner.origin_model("clauderewrite"))
        self.assertFalse(runner.origin_model("deepseek-v4-flash"))
        self.assertTrue(runner.origin_model("anthropic/claude-sonnet-5-5"))
        self.assertTrue(runner.origin_model("claude-opus-5-5"))
        # Bedrock, cross-region inference profiles and Vertex ids name Claude differently.
        self.assertTrue(runner.origin_model("anthropic.claude-sonnet-4-20250514-v1:0"))
        self.assertTrue(runner.origin_model("us.anthropic.claude-sonnet-4-5-20250929-v1:0"))
        self.assertTrue(runner.origin_model("claude-sonnet-4@20250514"))
        self.assertFalse(runner.origin_model("llama3.2"))


if __name__ == "__main__":
    unittest.main()
