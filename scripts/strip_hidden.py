#!/usr/bin/env python3
"""Remove invisible characters from a text and report what was found.

    python3 scripts/strip_hidden.py draft.txt -o clean.txt
    cat draft.txt | python3 scripts/strip_hidden.py - > clean.txt

The cleaned text goes to the output file (or standard output). The report goes
to standard error, so it never mixes with the text.

This is basic hygiene. Anthropic says Claude's text watermark is in the choice
of words, and this script does not change any words.
"""
import argparse
import json
import sys

# (name, code points removed)
_REMOVE = [
    ("zero-width characters", [0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF]),
    ("direction marks", [0x200E, 0x200F] + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))),
    ("invisible operators", list(range(0x2061, 0x2065))),
    ("soft hyphens", [0x00AD]),
    ("tag characters", list(range(0xE0000, 0xE0080))),
    ("noncharacters", list(range(0xFFF0, 0xFFFA)) + list(range(0xFDD0, 0xFDF0))),
]
# Replaced by an ordinary space, so words do not run together.
_UNUSUAL_SPACES = list(range(0x2000, 0x200B)) + [0x202F, 0x205F, 0x3000]
_JOINERS = {0x200C, 0x200D}  # legitimately used in emoji and in some scripts


def strip_hidden(text, keep_joiners=False):
    """Return (cleaned_text, {kind: count}). Kinds with a count of zero are left out."""
    kind_of = {}
    for name, points in _REMOVE:
        for cp in points:
            kind_of[cp] = name
    spaces = set(_UNUSUAL_SPACES)
    counts = {}
    out = []
    for ch in text:
        cp = ord(ch)
        if cp in spaces:
            counts["unusual spaces"] = counts.get("unusual spaces", 0) + 1
            out.append(" ")
        elif cp in kind_of and not (keep_joiners and cp in _JOINERS):
            name = kind_of[cp]
            counts[name] = counts.get(name, 0) + 1
        else:
            out.append(ch)
    return "".join(out), counts


def _read(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def main(argv=None):
    p = argparse.ArgumentParser(description="Remove invisible characters and report what was found.")
    p.add_argument("input", help="text file, or - for standard input")
    p.add_argument("-o", "--output", help="where to write the cleaned text (default: standard output)")
    p.add_argument("--keep-joiners", action="store_true",
                   help="keep U+200C and U+200D, which emoji and some scripts (Persian, Hindi) need")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    args = p.parse_args(argv)

    cleaned, counts = strip_hidden(_read(args.input), keep_joiners=args.keep_joiners)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(cleaned)
    else:
        sys.stdout.write(cleaned)

    total = sum(counts.values())
    if args.json:
        print(json.dumps({"removed": total, "kinds": counts}), file=sys.stderr)
    elif total == 0:
        print("Hidden characters: none found.", file=sys.stderr)
    else:
        detail = ", ".join(f"{n} {name}" for name, n in sorted(counts.items()))
        print(f"Hidden characters: {total} removed or replaced ({detail}).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
