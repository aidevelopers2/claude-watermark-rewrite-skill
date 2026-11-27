#!/usr/bin/env python3
"""Rewrite a text with a model that is not Claude.

    export OPENROUTER_API_KEY=...            # your own key
    python3 scripts/rewrite.py draft.txt -o rewritten.txt

Why not let Claude do it: Anthropic says its watermark is in the choice of
words, and that text Claude writes (a translation, for example) carries it. So
a rewrite written by Claude is marked again. This script sends the text to a
different model and refuses any Anthropic model id.

Backends
  openrouter     OPENROUTER_API_KEY. Default model deepseek/deepseek-v4-flash.
  clauderewrite  CLAUDEREWRITE_API_KEY. The hosted ClaudeRewrite API. API keys
                 need a paid plan: https://removeclaudewatermark.com/api-docs

Exit status: 0 done, 2 not configured or refused, 3 the backend failed.
Standard library only.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strip_hidden import strip_hidden  # noqa: E402
from textmeasure import copied_share, missing_figures, wording_changed_percent, word_count  # noqa: E402

DEFAULT_MODEL = "deepseek/deepseek-v4-flash"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
CLAUDEREWRITE_URL = "https://removeclaudewatermark.com/api/v1/rewrite"
MAX_CHARS = 30000
TEMPERATURES = [0.7, 1.0, 1.0, 0.9, 1.1]

SYSTEM_PROMPT = """You rewrite a text so that it says exactly the same thing in different words.

Rules:
1. Rebuild every sentence. Change how it is built (the order of its parts, active or passive, where it starts), not just a few words. You may split or merge sentences.
2. Use different wording throughout. Never copy more than four words in a row from the original. The only exceptions are names, numbers with their units, dates, quotations, code, URLs and fixed technical or legal terms.
3. Keep every fact, number, name, date and condition. Add nothing and remove nothing. Do not make any claim stronger or weaker.
4. Keep the language, the tone and the layout of the original (paragraphs, lists, headings) and about the same length.
5. Reply with the rewritten text only. No introduction, no notes, no quotation marks around it."""

NO_KEY_MESSAGE = """No rewrite backend is configured, so nothing was rewritten.

Two ways to go on:
  1. Set OPENROUTER_API_KEY to your own OpenRouter key (https://openrouter.ai/keys) and run this again.
     The text is then sent to OpenRouter and to the model provider it routes to.
  2. Use the hosted tool, which needs no setup and has free rewrites:
     https://removeclaudewatermark.com/?utm_source=github&utm_medium=skill&utm_campaign=skill
     Afterwards, scripts/wording_changed.py can measure the result.

Do not ask Claude to rewrite the text instead. A rewrite written by Claude carries Claude's watermark."""


class Refused(Exception):
    pass


class BackendError(Exception):
    pass


def check_model(model):
    """Refuse Anthropic models. Returns the model id unchanged otherwise."""
    m = model.strip().lower()
    if "anthropic" in m or "claude" in m:
        raise Refused(
            f"Refusing to rewrite with {model}. Anthropic says text that Claude writes carries its "
            "watermark, so a rewrite by a Claude model would be marked again. Pick a model from "
            "another provider, for example " + DEFAULT_MODEL + "."
        )
    return model.strip()


def _post(url, payload, key, timeout):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "X-Title": "claude-watermark-remover-skill",
            "User-Agent": "claude-watermark-remover-skill/0.1",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _clean(text):
    """Trim the reply and unwrap it if the model put the whole thing in a code fence."""
    t = text.strip()
    if t.startswith("```") and t.endswith("```") and t.count("```") == 2:
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0].strip()
    return t


def _openrouter_once(text, model, key, temperature, timeout):
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        # Thinking makes a plain rewrite slower without making it better.
        "reasoning": {"enabled": False},
    }
    try:
        data = _post(OPENROUTER_URL, payload, key, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        # Some providers reject the reasoning switch. Try once without it.
        payload.pop("reasoning")
        data = _post(OPENROUTER_URL, payload, key, timeout)
    try:
        out = _clean(data["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        raise BackendError("OpenRouter sent a reply with no text in it.")
    if not out:
        raise BackendError("OpenRouter sent an empty reply.")
    return out


def pick_best(original, candidates):
    """Prefer candidates that keep every number and a sane length. Among those, least copied wins."""
    words = max(1, word_count(original))
    scored = []
    for c in candidates:
        share = copied_share(original, c)
        missing = missing_figures(original, c)
        ratio = word_count(c) / words
        sound = not missing and 0.5 <= ratio <= 1.8
        scored.append({"text": c, "copied_share": share, "missing_figures": missing, "sound": sound})
    pool = [s for s in scored if s["sound"]] or scored
    return min(pool, key=lambda s: 1.0 if s["copied_share"] is None else s["copied_share"])


def rewrite_openrouter(text, model, key, candidates=5, timeout=180):
    temps = [TEMPERATURES[i % len(TEMPERATURES)] for i in range(max(1, candidates))]
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=len(temps)) as pool:
        futures = [pool.submit(_openrouter_once, text, model, key, t, timeout) for t in temps]
        for f in futures:
            try:
                results.append(f.result())
            except urllib.error.HTTPError as e:
                errors.append(f"HTTP {e.code}")
            except Exception as e:  # network errors, timeouts, empty replies
                errors.append(str(e)[:120])
    if not results:
        raise BackendError("Every attempt failed: " + "; ".join(sorted(set(errors))))
    best = pick_best(text, results)
    best["attempts"] = len(temps)
    best["usable"] = len(results)
    return best


def rewrite_clauderewrite(text, key, timeout=300):
    try:
        data = _post(CLAUDEREWRITE_URL, {"text": text}, key, timeout)
    except urllib.error.HTTPError as e:
        try:
            detail = json.load(e).get("error", "")
        except Exception:
            detail = ""
        raise BackendError(f"ClaudeRewrite API answered HTTP {e.code}. {detail}".strip())
    out = (data.get("rewritten") or "").strip()
    if not out:
        raise BackendError("ClaudeRewrite API sent an empty reply.")
    return {
        "text": out,
        "copied_share": copied_share(text, out),
        "missing_figures": missing_figures(text, out),
        "sound": True,
        "attempts": 1,
        "usable": 1,
    }


def choose_backend(requested, env):
    if requested:
        return requested
    if env.get("CLAUDEREWRITE_API_KEY"):
        return "clauderewrite"
    if env.get("OPENROUTER_API_KEY"):
        return "openrouter"
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description="Rewrite a text with a model that is not Claude.")
    p.add_argument("input", help="text file, or - for standard input")
    p.add_argument("-o", "--output", help="where to write the rewrite (default: standard output)")
    p.add_argument("--backend", choices=["openrouter", "clauderewrite"], help="default: whichever key is set")
    p.add_argument("--model", default=os.environ.get("REWRITE_MODEL", DEFAULT_MODEL),
                   help="OpenRouter model id (default: %(default)s). Anthropic models are refused.")
    p.add_argument("--candidates", type=int, default=5,
                   help="OpenRouter only: write this many versions and keep the one that copies least (default 5, the most allowed)")
    p.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = p.parse_args(argv)

    raw = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    text, hidden = strip_hidden(raw)
    text = text.strip()
    if not text:
        print("There is no text to rewrite.", file=sys.stderr)
        return 2
    if len(text) > MAX_CHARS:
        print(f"This text is {len(text):,} characters. Split it into parts of at most {MAX_CHARS:,} and rewrite each part.", file=sys.stderr)
        return 2

    backend = choose_backend(args.backend, os.environ)
    try:
        if backend is None:
            print(NO_KEY_MESSAGE, file=sys.stderr)
            return 2
        if backend == "openrouter":
            key = os.environ.get("OPENROUTER_API_KEY")
            if not key:
                print("OPENROUTER_API_KEY is not set.\n\n" + NO_KEY_MESSAGE, file=sys.stderr)
                return 2
            model = check_model(args.model)
            best = rewrite_openrouter(text, model, key, candidates=min(max(1, args.candidates), 5))
            used = model
        else:
            key = os.environ.get("CLAUDEREWRITE_API_KEY")
            if not key:
                print("CLAUDEREWRITE_API_KEY is not set.\n\n" + NO_KEY_MESSAGE, file=sys.stderr)
                return 2
            best = rewrite_clauderewrite(text, key)
            used = "ClaudeRewrite API"
    except Refused as e:
        print(str(e), file=sys.stderr)
        return 2
    except BackendError as e:
        print(f"The rewrite failed: {e}", file=sys.stderr)
        return 3
    except urllib.error.URLError as e:
        print(f"Could not reach the rewrite service: {e.reason}", file=sys.stderr)
        return 3

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(best["text"] + "\n")
    else:
        sys.stdout.write(best["text"] + "\n")

    summary = {
        "backend": backend,
        "model": used,
        "attempts": best["attempts"],
        "usable_attempts": best["usable"],
        "copied_share": best["copied_share"],
        "wording_changed_percent": wording_changed_percent(best["copied_share"]),
        "missing_figures": best["missing_figures"],
        "hidden_characters_removed": sum(hidden.values()),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False), file=sys.stderr)
    else:
        changed = summary["wording_changed_percent"]
        line = f"Rewritten by {used} ({best['usable']} of {best['attempts']} versions came back). "
        line += "Too short to measure." if changed is None else f"Wording changed: {changed}%."
        print(line, file=sys.stderr)
        if best["missing_figures"]:
            print("Numbers missing from the rewrite: " + ", ".join(best["missing_figures"]) + ". Check these.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
