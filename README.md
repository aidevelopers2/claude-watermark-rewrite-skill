# claude-watermark-rewrite-skill

A small Claude watermark remover skill for Claude Code. It rewrites text Claude wrote **with a different model, never with Claude**, strips hidden characters, and shows how much of the wording changed.

It cannot prove a watermark is gone. Nobody outside Anthropic's approved list can test for Claude's watermark, so no tool can. What this skill gives you is a rewrite by another model and a number for how much of your original wording is left.

Written by the maker of [ClaudeRewrite](https://removeclaudewatermark.com/?utm_source=github&utm_medium=readme&utm_campaign=skill). MIT licensed. Python standard library only.

**No setup wanted?** The hosted version is at [removeclaudewatermark.com](https://removeclaudewatermark.com/?utm_source=github&utm_medium=readme&utm_campaign=skill). Paste your text, get a rewrite by a different model, and see how much of the wording changed. It has free rewrites.

## What it does

| Script | What it does | Needs a key? |
| --- | --- | --- |
| `scripts/strip_hidden.py` | Removes invisible characters and reports how many of each kind it found | No |
| `scripts/rewrite.py` | Sends the text to a model that is not Claude. Writes five versions and keeps the one that copies least while keeping every number | Yes |
| `scripts/wording_changed.py` | Compares a before and an after version: share of 5-word sequences copied, longest copied run, missing numbers | No |

`SKILL.md` tells Claude to run these in order and to never write the new text itself.

## Why it exists

Anthropic says Claude's text watermark is in the choice of words, not in hidden characters. It says a light edit is unlikely to remove the watermark, and that a full rewrite replacing every word does. It also says text translated by Claude still carries the watermark, because Claude picked the words. Its detector is in private preview for approved groups. Sources: [How Claude marks AI-generated content](https://support.claude.com/en/articles/16266773-how-claude-marks-ai-generated-content) and [the announcement](https://www.anthropic.com/news/claude-text-watermark).

Two things follow from that:

1. **Who writes the new words matters.** If you ask Claude to rewrite Claude's text, Claude picks the new words too.
2. **How much changes matters.** Swapping a few words is a light edit.

Another free skill, [guillaumemeyer/watermarks-remover](https://github.com/guillaumemeyer/watermarks-remover), covers much more ground than this one, including files and metadata. By default its rewrite step is done by the assistant it runs in, with an optional hook that sends the text to another model, and its README says: "do not rewrite Claude text with Claude if you are trying to avoid re-stamping". If you need file cleaning, use that project.

This skill does one narrower thing and takes the other default: Claude never writes the new text, any Anthropic model id is refused, and every rewrite comes with a measurement.

## Install

Claude Code:

```bash
git clone https://github.com/aidevelopers2/claude-watermark-rewrite-skill ~/.claude/skills/claude-watermark-rewrite
export OPENROUTER_API_KEY=your-key   # add this line to your shell profile to keep it
```

Or install it with the [skills](https://skills.sh) CLI:

```bash
npx skills add aidevelopers2/claude-watermark-rewrite-skill -a claude-code
```

Then ask Claude Code something like "remove the Claude watermark from draft.md" or "how much did this rewrite change my text?".

You need Python 3.9 or later. There is nothing to `pip install`.

The scripts were tested from the command line on macOS with Python 3.14. The skill instructions are written for Claude Code.

## Use the scripts directly

```bash
python3 scripts/strip_hidden.py draft.txt -o clean.txt
python3 scripts/rewrite.py clean.txt -o after.txt
python3 scripts/wording_changed.py clean.txt after.txt
```

Example output of the last command, from a 320-word email:

```
Wording changed: 91% of the 5-word sequences in the rewrite are new.
Copied: 8.8% of the rewrite's 5-word sequences also appear in the original.
Longest copied run: 12 words in a row ("if the automated review performs as well in production as it did").
Numbers: every figure from the original is still in the rewrite.
Length: 320 words before, 324 after.
```

`wording_changed.py` works on the output of any tool. Paste your text before and after a paraphraser or a humanizer into two files and run it.

## Rewrite backends

| Backend | Set | Notes |
| --- | --- | --- |
| OpenRouter | `OPENROUTER_API_KEY` | Your own key, billed by OpenRouter. Default model `deepseek/deepseek-v4-flash`. Change it with `--model` or `REWRITE_MODEL`. |
| ClaudeRewrite API | `CLAUDEREWRITE_API_KEY` | The hosted engine. API keys need a paid plan. See the [API docs](https://removeclaudewatermark.com/api-docs). |

Your text is sent to the backend you choose and to the model provider behind it. Nothing is sent anywhere else. The scripts are short enough to read.

## With watermarks-remover

[watermarks-remover](https://github.com/guillaumemeyer/watermarks-remover) is a larger open-source project that cleans files as well as text. Its README recommends rewriting with a model other than the one that wrote the text, and its `rewrite_text.py` hook accepts any OpenAI-style endpoint.

**Run its hook and measure the result in one step.** `integrations/watermarks-remover/run.py` calls `service/scripts/rewrite_text.py` in your checkout of that project, then reports how much of the original wording is left:

```bash
git clone https://github.com/guillaumemeyer/watermarks-remover ~/watermarks-remover
export CLAUDEREWRITE_API_KEY=your-clauderewrite-api-key
python3 integrations/watermarks-remover/run.py --repo ~/watermarks-remover draft.txt
```

With `CLAUDEREWRITE_API_KEY` set, the runner points the hook at ClaudeRewrite's hosted engine through its OpenAI-style endpoint ([API docs](https://removeclaudewatermark.com/api-docs#openai); keys need a paid plan). To use a model of your own instead, export the hook's `WATERMARKS_REWRITE_*` settings and add `--backend env`. The runner refuses a Claude model either way.

**Or set the hook up by hand:**

```bash
export WATERMARKS_REWRITE_BACKEND=openai-compatible
export WATERMARKS_REWRITE_BASE_URL=https://removeclaudewatermark.com/api
export WATERMARKS_REWRITE_MODEL=clauderewrite
export WATERMARKS_REWRITE_API_KEY=your-clauderewrite-api-key
export WATERMARKS_REWRITE_ALLOW_REMOTE=1
```

The hosted engine only does same-language rewrites, so use the paraphrase or humanize tactic. It refuses translation, outline and code requests with a 400. `scripts/wording_changed.py` measures any before and after pair, whichever model did the rewriting.

What has been tested, as of November 27, 2026: the runner end to end against watermarks-remover's main branch at commit 5a62be6, with the hosted backend and the paraphrase tactic, on the same 320-word email as above. 88% of the wording changed, the longest copied run was 10 words, and every figure was kept. The runner's own tests use a stand-in script with the hook's command line. We are not affiliated with that project.

## With Humanizer

[Humanizer](https://github.com/blader/humanizer) removes the signs of AI writing so text reads like a person wrote it. This skill does a different job: it makes sure a model other than Claude writes the words. They work well together, in this order:

1. If you want its style fixes, run Humanizer on Claude's draft first.
2. Then run this skill, so a different model rewrites the result.

If you run Humanizer inside Claude after this skill, Claude chooses the words again in every sentence it edits. More on what each one fixes: [Does Humanizer remove Claude's watermark?](https://removeclaudewatermark.com/does-humanizer-remove-claude-watermark?utm_source=github&utm_medium=readme&utm_campaign=humanizer) We are not affiliated with Humanizer.

## What the number means

The copied share is the fraction of the rewrite's 5-word sequences that also appear in your original. "Wording changed" is the rest. It measures wording. It is not a watermark test.

For scale, here are the results of a test ClaudeRewrite published on November 27, 2026. Forty passages were marked with two open watermarks, using our own keys and a small open model, and scored with the open detectors.

| Condition | 5-word sequences copied (median) | SynthID-Text: flagged of 40 | KGW: flagged of 40 |
| --- | --- | --- | --- |
| Before any rewrite | 100% | 39 | 39 |
| Full rewrite | 2% | 0 | 7 |
| About 20% of the passage left untouched | 24% | 4 | 19 |
| About 40% left untouched | 43% | 19 | 33 |
| About 60% left untouched | 61% | 37 | 39 |

Read that with care:

- These are open watermarks with our own keys. They are not Claude's watermark, and they say nothing certain about Anthropic's detector.
- The full rewrites in that test came from ClaudeRewrite's hosted engine. This skill's own prompt has not been through the same test.
- On the older KGW scheme, 7 of 40 passages were still flagged after a full rewrite. A rewrite is not a guarantee.

The passages, scores and scripts are at https://removeclaudewatermark.com/watermark-test.

## Limits

- It cannot prove removal, and neither can anything else while the detector is private.
- A rewrite changes a lot of wording. Read the result and check the facts, especially numbers, names and anything legal. The script reports numbers that went missing, but it does not check meaning.
- `strip_hidden.py` removes zero-width joiners, which emoji and some scripts such as Persian and Hindi need. Use `--keep-joiners` for those.
- Texts over 30,000 characters have to be split first.
- Tested on English text only.
- Rewriting does not change any duty to disclose AI use. If a client, an employer, a publisher or a school requires disclosure, that still applies.

## Hosted version, no setup

If you would rather not manage keys, [ClaudeRewrite](https://removeclaudewatermark.com/?utm_source=github&utm_medium=readme&utm_campaign=skill) does the same job in the browser, with free rewrites to try it.

## Tests

```bash
python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
