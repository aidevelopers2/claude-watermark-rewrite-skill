#!/usr/bin/env python3
"""Run watermarks-remover's rewrite hook on a text, then measure what it changed.

    python3 integrations/watermarks-remover/run.py --repo /path/to/watermarks-remover draft.txt

watermarks-remover (https://github.com/guillaumemeyer/watermarks-remover) has a
Layer B hook, service/scripts/rewrite_text.py, that sends a text to a model you
configure. This runner calls that hook from a checkout of the project and then
reports how much of the original wording is left: the share of 5-word
sequences copied, the longest copied run, and any number that went missing.

Which model does the rewriting
  --backend env            use the WATERMARKS_REWRITE_* variables you have
                           already exported (the hook's own settings)
  --backend clauderewrite  use ClaudeRewrite's hosted engine through its
                           OpenAI-style endpoint. Needs CLAUDEREWRITE_API_KEY
                           (paid plan): https://removeclaudewatermark.com/api-docs#openai

With no --backend, clauderewrite is used when CLAUDEREWRITE_API_KEY is set,
otherwise env.

This measures wording. It is not a watermark test: nobody outside Anthropic's
approved list can run one. Standard library only. Not affiliated with
watermarks-remover.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from textmeasure import (  # noqa: E402
    copied_share, longest_copied_run, missing_figures, wording_changed_percent, word_count,
)

HOOK = os.path.join("service", "scripts", "rewrite_text.py")
CLAUDEREWRITE_BASE_URL = "https://removeclaudewatermark.com/api"
CLAUDEREWRITE_MODEL = "clauderewrite"
# The hosted endpoint does a same-language rewrite and refuses anything else.
HOSTED_TACTICS = ("paraphrase", "humanize")


def origin_model(model):
    """True when the configured model is a Claude model, which would rewrite Claude text with Claude.

    Any id that names Anthropic or Claude counts: OpenRouter (anthropic/claude-...), the Anthropic
    API (claude-...), Bedrock (anthropic.claude-..., us.anthropic.claude-...) and Vertex
    (claude-...@date). ClaudeRewrite's own model name is the one exception.
    """
    m = (model or "").strip().lower()
    if m == CLAUDEREWRITE_MODEL:
        return False
    return "anthropic" in m or "claude" in m


def child_env(backend, environ):
    """Environment for the hook. Returns (env, error_message)."""
    env = dict(environ)
    if backend == "clauderewrite":
        key = environ.get("CLAUDEREWRITE_API_KEY", "").strip()
        if not key:
            return None, "CLAUDEREWRITE_API_KEY is not set. Get a key at https://removeclaudewatermark.com/api-docs (paid plan), or use --backend env."
        env.update({
            "WATERMARKS_REWRITE_BACKEND": "openai-compatible",
            "WATERMARKS_REWRITE_BASE_URL": CLAUDEREWRITE_BASE_URL,
            "WATERMARKS_REWRITE_MODEL": CLAUDEREWRITE_MODEL,
            "WATERMARKS_REWRITE_API_KEY": key,
            "WATERMARKS_REWRITE_ALLOW_REMOTE": "1",
        })
        return env, None
    backend_name = environ.get("WATERMARKS_REWRITE_BACKEND", "").strip()
    if backend_name in ("", "print-prompt"):
        return None, (
            "No rewriting model is configured. Export the hook's WATERMARKS_REWRITE_* variables "
            "(see the watermarks-remover README), or set CLAUDEREWRITE_API_KEY and use --backend clauderewrite."
        )
    if origin_model(environ.get("WATERMARKS_REWRITE_MODEL")):
        return None, (
            "WATERMARKS_REWRITE_MODEL is a Claude model. Anthropic says text Claude writes carries its "
            "watermark, and watermarks-remover's README says to use a non-origin model. Pick another model."
        )
    return env, None


def measure(before, after):
    share = copied_share(before, after)
    run_len, run_text = longest_copied_run(before, after)
    return {
        "copied_share": share,
        "wording_changed_percent": wording_changed_percent(share),
        "longest_copied_run_words": run_len,
        "longest_copied_run": run_text,
        "missing_figures": missing_figures(before, after),
        "words_before": word_count(before),
        "words_after": word_count(after),
    }


def report(m, backend, tactic):
    lines = [f"Rewritten by watermarks-remover's hook (tactic: {tactic}, backend: {backend})."]
    if m["wording_changed_percent"] is None:
        lines.append("Too short to measure. Use at least about 20 words.")
    else:
        lines.append(f"Wording changed: {m['wording_changed_percent']}% of the 5-word sequences in the rewrite are new.")
        lines.append(f"Copied: {m['copied_share'] * 100:.1f}% of the rewrite's 5-word sequences also appear in the original.")
    if m["longest_copied_run_words"] >= 5:
        lines.append(f"Longest copied run: {m['longest_copied_run_words']} words in a row (\"{m['longest_copied_run']}\").")
    else:
        lines.append(f"Longest copied run: {m['longest_copied_run_words']} words in a row.")
    if m["missing_figures"]:
        lines.append("Numbers missing from the rewrite: " + ", ".join(m["missing_figures"]) + ". Check these.")
    else:
        lines.append("Numbers: every figure from the original is still in the rewrite.")
    lines.append(f"Length: {m['words_before']} words before, {m['words_after']} after.")
    lines.append("This measures wording. It is not a watermark test.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="Run watermarks-remover's rewrite hook, then measure what it changed.")
    p.add_argument("input", help="text file to rewrite")
    p.add_argument("--repo", required=True, help="path to a checkout of watermarks-remover")
    p.add_argument("-o", "--output", help="where the hook writes the rewrite (default: <input>.rewritten.txt)")
    p.add_argument("--backend", choices=["env", "clauderewrite"], help="default: clauderewrite when CLAUDEREWRITE_API_KEY is set, else env")
    p.add_argument("--tactic", default="paraphrase", help="the hook's --tactic (default: paraphrase)")
    p.add_argument("--timeout", type=float, default=300.0, help="seconds to wait for the hook (default: 300)")
    p.add_argument("--json", action="store_true", help="print the measurements as JSON")
    args = p.parse_args(argv)

    hook = os.path.join(args.repo, HOOK)
    if not os.path.isfile(hook):
        print(f"No {HOOK} under {args.repo}. Point --repo at a checkout of watermarks-remover.", file=sys.stderr)
        return 2
    if not os.path.isfile(args.input):
        print(f"No such file: {args.input}", file=sys.stderr)
        return 2

    backend = args.backend or ("clauderewrite" if os.environ.get("CLAUDEREWRITE_API_KEY") else "env")
    if backend == "clauderewrite" and args.tactic not in HOSTED_TACTICS:
        print(
            f"The hosted engine only does same-language rewrites. Use --tactic {' or '.join(HOSTED_TACTICS)}, "
            "or --backend env with a model of your own.",
            file=sys.stderr,
        )
        return 2
    env, problem = child_env(backend, os.environ)
    if problem:
        print(problem, file=sys.stderr)
        return 2

    output = args.output or (os.path.splitext(args.input)[0] + ".rewritten.txt")
    cmd = [sys.executable, hook, args.input, "-o", output, "--tactic", args.tactic]
    try:
        done = subprocess.run(cmd, env=env, timeout=args.timeout, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        print(f"The hook did not finish within {args.timeout:.0f} seconds.", file=sys.stderr)
        return 3
    if done.returncode != 0:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-6:]
        print(f"The hook exited with status {done.returncode}.", file=sys.stderr)
        for line in tail:
            print("  " + line, file=sys.stderr)
        return 3
    if not os.path.isfile(output):
        print(f"The hook finished but wrote no file at {output}.", file=sys.stderr)
        return 3

    with open(args.input, encoding="utf-8") as f:
        before = f.read()
    with open(output, encoding="utf-8") as f:
        after = f.read()
    m = measure(before, after)
    if args.json:
        print(json.dumps({"backend": backend, "tactic": args.tactic, "output": output, **m}, ensure_ascii=False))
    else:
        print(f"Rewrite written to {output}")
        print(report(m, backend, args.tactic))
    return 0


if __name__ == "__main__":
    sys.exit(main())
