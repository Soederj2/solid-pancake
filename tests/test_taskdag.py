"""Offline tests for taskdag: no API keys or network needed."""

import tempfile
import unittest
from pathlib import Path

from taskdag.executor import worst_case
from taskdag.guardrails import check_no_secrets
from taskdag.metrics import percentile
from taskdag.models import MODELS, MOST_EXPENSIVE_PRICE, PRICING, Plan, Price, Subtask
from taskdag.planner import validate
from taskdag.router import DEFAULT_ROUTE
from taskdag.runtime import Budget, BudgetExceeded, Config, GuardrailFailed, Tracer, estimate_tokens


def plan(*tasks: tuple[str, list[str]]) -> Plan:
    return Plan(goal="test", subtasks=[Subtask(id=i, description=i, depends_on=d) for i, d in tasks])


class ValidatePlan(unittest.TestCase):
    def test_returns_topological_order(self):
        order = validate(plan(("c", ["b"]), ("b", ["a"]), ("a", [])))
        self.assertEqual(order, ["a", "b", "c"])

    def test_rejects_bad_plans(self):
        cases = {
            "empty": Plan(goal="g", subtasks=[]),
            "duplicate": plan(("a", []), ("a", [])),
            "unknown dep": plan(("a", ["missing"])),
            "cycle": plan(("a", ["b"]), ("b", ["a"])),
        }
        for name, bad in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                validate(bad)

    def test_enforces_max_subtasks(self):
        with self.assertRaises(ValueError):
            validate(plan(("a", []), ("b", []), ("c", [])), max_subtasks=2)


class Pricing(unittest.TestCase):
    def test_cost_per_million(self):
        self.assertAlmostEqual(Price(1.0, 2.0, 0.1).cost(1_000_000, 1_000_000), 3.0)

    def test_long_context_rate_applies_above_threshold(self):
        price = Price(1.0, 1.0, 0.1, long_context=(100, 5.0, 5.0))
        self.assertAlmostEqual(price.cost(101, 0), 101 * 5.0 / 1_000_000)

    def test_every_routable_model_is_priced(self):
        for spec in MODELS.values():
            self.assertIn(spec.id, PRICING)

    def test_unknown_models_get_the_highest_price(self):
        for price in PRICING.values():
            self.assertGreaterEqual(MOST_EXPENSIVE_PRICE.cost(1000, 1000), price.cost(1000, 1000))


class TokenEstimate(unittest.TestCase):
    def test_ascii_is_about_two_chars_per_token(self):
        self.assertEqual(estimate_tokens("a" * 100), 50 + 50)

    def test_multibyte_text_counts_at_least_one_token_per_char(self):
        for text in ("日本語のテキスト" * 10, "🙂" * 40, "Ünïcödé " * 20):
            with self.subTest(text[:8]):
                self.assertGreaterEqual(estimate_tokens(text) - 50, len(text))


class BudgetCap(unittest.TestCase):
    def test_reserve_over_limit_raises(self):
        budget = Budget(1.0)
        budget.reserve(0.6, "a")
        with self.assertRaises(BudgetExceeded):
            budget.reserve(0.5, "b")

    def test_settle_releases_reservation(self):
        budget = Budget(1.0)
        budget.reserve(0.9, "a")
        budget.settle(0.9, 0.1, "a")
        self.assertAlmostEqual(budget.spent, 0.1)
        budget.reserve(0.8, "b")  # fits now that the reservation is released

    def test_worst_case_covers_every_call(self):
        p = plan(("a", []), ("b", ["a"]))
        routes = {t.id: DEFAULT_ROUTE for t in p.subtasks}
        costs = worst_case(p, routes, "prompt", Config())
        self.assertEqual(set(costs), {"subtask:a", "subtask:b", "judge:a", "judge:b", "synthesis"})
        no_judge = worst_case(p, routes, "prompt", Config(judge_outputs=False))
        self.assertEqual(set(no_judge), {"subtask:a", "subtask:b", "synthesis"})


class SecretGuardrail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tracer = Tracer(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_blocks_key_shaped_text(self):
        fake_key = "sk-" + "ant-" + "x" * 30  # split so secret scanners don't flag the test
        with self.assertRaises(GuardrailFailed):
            check_no_secrets(self.tracer, f"my key is {fake_key}", "prompt")

    def test_passes_clean_text(self):
        check_no_secrets(self.tracer, "nothing to see here", "prompt")
        self.assertTrue(self.tracer.of_type("guardrail")[0]["passed"])


class Metrics(unittest.TestCase):
    def test_percentile(self):
        self.assertIsNone(percentile([], 50))
        self.assertEqual(percentile([3, 1, 2, 4], 50), 2)
        self.assertEqual(percentile([3, 1, 2, 4], 95), 4)


if __name__ == "__main__":
    unittest.main()
