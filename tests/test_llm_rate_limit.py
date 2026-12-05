"""A rate-limited model is asked again after the wait the provider names, instead of failing the call (found in a real
Run Now: 4 real bugs made ~20 model calls in a minute, Groq's free tier said "try again in 7.3s", and two bugs went to
human review). The provider is faked at litellm's boundary; the message is Groq's own wording."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

from agents import llm

GROQ = ('litellm.RateLimitError: RateLimitError: GroqException - {"error":{"message":"Rate limit reached for model '
        '`openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` on tokens per minute (TPM): Limit 8000, '
        'Used 7600, Requested 1200. Please try again in 6.9s."}}')


class RateLimitError(Exception):
    pass


def answer(text='{"ok": true}'):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))], usage=None)


class Waits(unittest.TestCase):
    def test_the_wait_is_read_from_the_providers_message(self):
        self.assertAlmostEqual(llm.rate_limit_wait(RateLimitError(GROQ)), 7.4)
        self.assertAlmostEqual(llm.rate_limit_wait(RateLimitError("Please try again in 350ms")), 0.85)
        self.assertAlmostEqual(llm.rate_limit_wait(RateLimitError("Please try again in 2m10s")), 130.5)
        self.assertAlmostEqual(llm.rate_limit_wait(RateLimitError("Please try again in 30m")), 1800.5)
        self.assertAlmostEqual(llm.rate_limit_wait(RateLimitError("Please try again in 1h2m3s")), 3723.5)
        self.assertEqual(llm.rate_limit_wait(RateLimitError("slow down")), 5.0)  # no time given: a short default

    def test_other_errors_are_not_rate_limits(self):
        self.assertIsNone(llm.rate_limit_wait(ValueError("bad json")))
        self.assertIsNone(llm.rate_limit_wait(RuntimeError("deepseek/deepseek-v4 is not a valid model ID")))


class Asking(unittest.TestCase):
    def run_ask(self, *replies, chain=("groq/a", "groq/b")):
        calls, slept = [], []

        async def completion(model, **kw):
            calls.append(model)
            step = replies[min(len(calls) - 1, len(replies) - 1)]
            if isinstance(step, Exception):
                raise step
            return step

        async def sleep(s):
            slept.append(s)
        with mock.patch.object(llm, "chain", return_value=list(chain)), mock.patch.object(llm, "_has_key", return_value=True), \
                mock.patch.object(llm.litellm, "acompletion", side_effect=completion), \
                mock.patch.object(llm.asyncio, "sleep", side_effect=sleep):
            try:
                return asyncio.run(llm.ask("report", "s", "u")), calls, slept
            except RuntimeError as e:
                return e, calls, slept

    def test_a_rate_limited_model_answers_after_the_named_wait(self):
        result, calls, slept = self.run_ask(RateLimitError(GROQ), answer())
        self.assertEqual(result, ({"ok": True}, "groq/a"))
        self.assertEqual(calls, ["groq/a", "groq/a"])  # the same model again, not the next one
        self.assertAlmostEqual(slept[0], 7.4)

    def test_after_two_retries_the_chain_moves_on(self):
        limited = RateLimitError(GROQ)
        result, calls, slept = self.run_ask(limited, limited, limited, answer())
        self.assertEqual(result, ({"ok": True}, "groq/b"))
        self.assertEqual(calls, ["groq/a"] * 3 + ["groq/b"])
        self.assertEqual(len(slept), 2)

    def test_a_long_wait_moves_on_at_once(self):
        result, calls, slept = self.run_ask(RateLimitError("Please try again in 14m2s"), answer())
        self.assertEqual(calls, ["groq/a", "groq/b"])  # a daily quota: waiting would only delay the run
        self.assertEqual(slept, [])

    def test_other_failures_move_on_without_waiting(self):
        result, calls, slept = self.run_ask(RuntimeError("not a valid model ID"), answer())
        self.assertEqual((result[1], calls, slept), ("groq/b", ["groq/a", "groq/b"], []))

    def test_when_every_model_fails_the_caller_still_gets_one_clear_error(self):
        result, calls, _ = self.run_ask(RateLimitError("Please try again in 30m"), chain=("groq/a",))
        self.assertIsInstance(result, RuntimeError)
        self.assertIn("All models failed", str(result))
        self.assertEqual(calls, ["groq/a"])


if __name__ == "__main__":
    unittest.main()
