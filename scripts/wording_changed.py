#!/usr/bin/env python3
"""Measure how much of a text's wording changed between two versions.

    python3 scripts/wording_changed.py before.txt after.txt

Works on the output of any tool: this skill, a paraphraser, a humanizer, or a
rewrite you did by hand. It measures wording. It is not a watermark test.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textmeasure import (  # noqa: E402
    copied_share, longest_copied_run, missing_figures, wording_changed_percent, word_count,
)

# Results of ClaudeRewrite's published test on OPEN watermarks (SynthID-Text,
# own keys, a small open model, 40 passages). Not Claude's watermark.
# https://removeclaudewatermark.com/watermark-test
_REFERENCE = "For scale, in a published test on an open watermark (SynthID-Text, not Claude's), passages with about 2% of 5-word sequences copied were flagged 0 times in 40, about 24% copied 4 in 40, about 43% copied 19 in 40, and about 61% copied 37 in 40."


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


def report(m):
    lines = []
    if m["copied_share"] is None:
        lines.append("Too short to measure (each text needs at least 20 words).")
    else:
        copied = m["copied_share"] * 100
        lines.append(f"Wording changed: {m['wording_changed_percent']}% of the 5-word sequences in the rewrite are new.")
        lines.append(f"Copied: {copied:.1f}% of the rewrite's 5-word sequences also appear in the original.")
    run = m["longest_copied_run_words"]
    if run >= 5:
        text = m["longest_copied_run"]
        if len(text) > 160:
            text = text[:157] + "..."
        lines.append(f"Longest copied run: {run} words in a row (\"{text}\").")
    else:
        lines.append("Longest copied run: under 5 words.")
    if m["missing_figures"]:
        lines.append("Numbers missing from the rewrite: " + ", ".join(m["missing_figures"]) + ". Check these.")
    else:
        lines.append("Numbers: every figure from the original is still in the rewrite.")
    lines.append(f"Length: {m['words_before']} words before, {m['words_after']} after.")
    if m["copied_share"] is not None:
        if m["copied_share"] > 0.30:
            lines.append("A large share of the original wording is still there. Anthropic says a light edit is unlikely to remove its watermark.")
        lines.append(_REFERENCE)
    lines.append("This measures wording. Nobody outside Anthropic's approved list can test for Claude's watermark, so no tool can prove it is gone.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="Measure how much wording changed between two versions of a text.")
    p.add_argument("before", help="the original text file")
    p.add_argument("after", help="the rewritten text file")
    p.add_argument("--json", action="store_true", help="print the numbers as JSON")
    p.add_argument("--fail-above", type=float, metavar="SHARE",
                   help="exit with status 1 if the copied share is above this (for example 0.15)")
    args = p.parse_args(argv)

    with open(args.before, encoding="utf-8") as f:
        before = f.read()
    with open(args.after, encoding="utf-8") as f:
        after = f.read()
    m = measure(before, after)
    print(json.dumps(m, ensure_ascii=False, indent=2) if args.json else report(m))
    if args.fail_above is not None and m["copied_share"] is not None and m["copied_share"] > args.fail_above:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
