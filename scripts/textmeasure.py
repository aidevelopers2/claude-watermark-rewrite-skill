"""Shared text measures. Standard library only.

The main measure is the "copied share": of all the 5-word sequences in the
rewritten text, what fraction also appears in the original. It is the same
definition ClaudeRewrite shows on its site, so the numbers are comparable.

It measures wording. It is not a watermark test.
"""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

_EXTRA = frozenset("%.'-")

# A figure is a run of digits with optional . or , groups and an optional %,
# not glued to a letter or another digit on its left (so "V4" is not a figure).
_FIGURE = re.compile(r"(?<![^\W\d_])(?<![0-9])[0-9]+(?:[.,][0-9]+)*%?")


def tokens(text):
    """Lowercased word tokens: runs of letters, digits and the characters % . ' -"""
    out, cur = [], []
    for ch in text.lower():
        if ch in _EXTRA or unicodedata.category(ch)[0] in ("L", "N"):
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


def copied_share(before, after, n=5):
    """Share (0 to 1) of the n-word sequences in `after` that also appear in `before`.

    Returns None when either text has fewer than 4 * n tokens: too short to measure.
    """
    a, b = tokens(before), tokens(after)
    if len(a) < n * 4 or len(b) < n * 4:
        return None
    seen = {tuple(a[i:i + n]) for i in range(len(a) - n + 1)}
    total = len(b) - n + 1
    hits = sum(1 for i in range(total) if tuple(b[i:i + n]) in seen)
    return hits / total


def wording_changed_percent(share):
    """The whole-number "wording changed" figure, rounded down like the site does."""
    if share is None:
        return None
    return int((1 - share) * 100)


def longest_copied_run(before, after):
    """Longest run of consecutive words in `after` that appears unbroken in `before`.

    Returns (length_in_words, the_words_as_text).
    """
    a, b = tokens(before), tokens(after)
    if not a or not b:
        return 0, ""
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size, " ".join(b[m.b:m.b + m.size])


def figures(text):
    return _FIGURE.findall(text)


def missing_figures(before, after):
    """Figures from `before` that `after` does not contain often enough."""
    available = Counter(figures(after))
    missing = []
    for f in figures(before):
        if available[f] > 0:
            available[f] -= 1
        else:
            missing.append(f)
    return missing


def word_count(text):
    return len(text.split())
