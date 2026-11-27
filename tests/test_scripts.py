import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

from strip_hidden import strip_hidden  # noqa: E402
from textmeasure import copied_share, longest_copied_run, missing_figures, tokens, wording_changed_percent  # noqa: E402
import rewrite  # noqa: E402

ORIGINAL = (
    "The quarterly report shows that revenue grew by 12% compared with last year, "
    "while operating costs stayed flat at 4.5 million dollars across all three regions. "
    "Management expects the same trend to continue through the first half of 2027."
)
REWRITE = (
    "Compared with a year ago, revenue is up 12% according to the report for the quarter. "
    "Across all three regions, the cost of operations held steady at 4.5 million dollars. "
    "Leaders think this pattern will carry on until mid 2027."
)


class Tokens(unittest.TestCase):
    def test_lowercases_and_keeps_inner_punctuation(self):
        self.assertEqual(tokens("Don't pay 12.5% more, re-check it!"), ["don't", "pay", "12.5%", "more", "re-check", "it"])

    def test_handles_other_scripts(self):
        self.assertEqual(tokens("Über 3 Äpfel"), ["über", "3", "äpfel"])


class CopiedShare(unittest.TestCase):
    def test_identical_text_is_fully_copied(self):
        self.assertEqual(copied_share(ORIGINAL, ORIGINAL), 1.0)
        self.assertEqual(wording_changed_percent(1.0), 0)

    def test_unrelated_text_is_not_copied(self):
        other = " ".join(f"word{i}" for i in range(60))
        self.assertEqual(copied_share(ORIGINAL, other), 0.0)
        self.assertEqual(wording_changed_percent(0.0), 100)

    def test_real_rewrite_copies_little(self):
        share = copied_share(ORIGINAL, REWRITE)
        self.assertIsNotNone(share)
        self.assertLess(share, 0.15)

    def test_half_kept_is_about_half(self):
        half = " ".join(ORIGINAL.split()[:20]) + " " + " ".join(f"new{i}" for i in range(20))
        share = copied_share(ORIGINAL, half)
        self.assertTrue(0.3 < share < 0.6, share)

    def test_short_text_is_not_measured(self):
        self.assertIsNone(copied_share("too short", "also short"))
        self.assertIsNone(wording_changed_percent(None))

    def test_percent_rounds_down(self):
        self.assertEqual(wording_changed_percent(0.139), 86)


class Runs(unittest.TestCase):
    def test_longest_run(self):
        n, text = longest_copied_run(ORIGINAL, "Something new, but revenue grew by 12% compared with last year anyway.")
        self.assertEqual(n, 8)
        self.assertEqual(text, "revenue grew by 12% compared with last year")


class Figures(unittest.TestCase):
    def test_all_kept(self):
        self.assertEqual(missing_figures(ORIGINAL, REWRITE), [])

    def test_missing_number_is_reported(self):
        self.assertEqual(missing_figures(ORIGINAL, REWRITE.replace("12%", "a lot")), ["12%"])

    def test_model_names_are_not_figures(self):
        self.assertEqual(missing_figures("We used V4 and GPT4.", "We used both."), [])


class Strip(unittest.TestCase):
    def test_counts_by_kind(self):
        text = "Hel\u200blo\u200b wor\u00adld\u202e!\U000E0041"
        cleaned, counts = strip_hidden(text)
        self.assertEqual(cleaned, "Hello world!")
        self.assertEqual(counts, {"zero-width characters": 2, "soft hyphens": 1, "direction marks": 1, "tag characters": 1})

    def test_unusual_space_becomes_a_normal_space(self):
        cleaned, counts = strip_hidden("one\u2009two\u3000three")
        self.assertEqual(cleaned, "one two three")
        self.assertEqual(counts, {"unusual spaces": 2})

    def test_clean_text_is_untouched(self):
        cleaned, counts = strip_hidden("Plain text, nothing hidden.\n")
        self.assertEqual(cleaned, "Plain text, nothing hidden.\n")
        self.assertEqual(counts, {})

    def test_keep_joiners(self):
        family = "\U0001F468\u200d\U0001F469"
        self.assertEqual(strip_hidden(family, keep_joiners=True)[0], family)
        self.assertEqual(strip_hidden(family)[1], {"zero-width characters": 1})


class Rewrite(unittest.TestCase):
    def test_refuses_claude_models(self):
        for model in ["anthropic/claude-sonnet-4.5", "claude-opus-4-8", "us.anthropic.claude-haiku-4-5", "openrouter/Claude-Fable"]:
            with self.assertRaises(rewrite.Refused):
                rewrite.check_model(model)

    def test_accepts_other_models(self):
        self.assertEqual(rewrite.check_model(" deepseek/deepseek-v4-flash "), "deepseek/deepseek-v4-flash")

    def test_backend_choice(self):
        self.assertIsNone(rewrite.choose_backend(None, {}))
        self.assertEqual(rewrite.choose_backend(None, {"OPENROUTER_API_KEY": "x"}), "openrouter")
        self.assertEqual(rewrite.choose_backend(None, {"OPENROUTER_API_KEY": "x", "CLAUDEREWRITE_API_KEY": "y"}), "clauderewrite")
        self.assertEqual(rewrite.choose_backend("openrouter", {"CLAUDEREWRITE_API_KEY": "y"}), "openrouter")

    def test_pick_best_prefers_versions_that_keep_numbers(self):
        dropped = REWRITE.replace("12%", "a lot")
        best = rewrite.pick_best(ORIGINAL, [dropped, REWRITE])
        self.assertEqual(best["text"], REWRITE)
        self.assertTrue(best["sound"])

    def test_pick_best_prefers_less_copied(self):
        light = ORIGINAL.replace("shows", "says")
        best = rewrite.pick_best(ORIGINAL, [light, REWRITE])
        self.assertEqual(best["text"], REWRITE)

    def test_clean_unwraps_a_fenced_reply(self):
        self.assertEqual(rewrite._clean("```\nHello there.\n```"), "Hello there.")
        self.assertEqual(rewrite._clean("  Hello there.  "), "Hello there.")


if __name__ == "__main__":
    unittest.main()
