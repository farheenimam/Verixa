"""T-040 test selection on the real spec files of the two staging apps: the Demo Shop (2 files) and Fernway (7 files).
Accuracy first: High or unscored runs everything, an unrecognised change runs everything, and selection never drops a
spec whose tests are about what changed."""
import unittest
from pathlib import Path

from backend.test_selection import areas, select

ROOT = Path(__file__).resolve().parent.parent


def specs(folder: str) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / folder).glob("*.spec.ts"))}


SHOP = specs("staging/tests/playwright")
FERNWAY = specs("staging/startup/tests/playwright")


class Areas(unittest.TestCase):
    def test_words_of_one_area_match(self):
        self.assertEqual(areas("logging in") & areas("Add logout route"), {"auth"})
        self.assertIn("auth", areas("a wrong password"))
        self.assertIn("checkout", areas("Apply coupon before tax"))

    def test_words_that_say_nothing_are_dropped(self):
        self.assertEqual(areas("Fix update the README docs"), set())


class Selection(unittest.TestCase):
    def setUp(self):
        self.assertEqual(len(SHOP), 2)
        self.assertEqual(len(FERNWAY), 7)

    def test_high_or_unscored_runs_the_full_regression_suite(self):
        for label in ("High", None, "needs_human_review"):
            chosen, why = select(FERNWAY, label, ["checkout"])
            self.assertEqual(chosen, FERNWAY, label)
            self.assertIn("full regression suite", why)

    def test_a_low_coupon_change_runs_checkout_and_cart_not_the_landing_page(self):
        chosen, why = select(FERNWAY, "Low", ["checkout", "Apply coupon before tax at checkout"])
        self.assertIn("checkout.spec.ts", chosen)
        self.assertIn("cart.spec.ts", chosen)  # Fernway's cart applies coupons: the selection must not drop it
        self.assertNotIn("landing.spec.ts", chosen)
        self.assertLess(len(chosen), len(FERNWAY))
        self.assertIn("of 7 spec files match", why)

    def test_a_medium_login_change_runs_every_spec_that_signs_in(self):
        chosen, _ = select(FERNWAY, "Medium", ["auth", "Refactor login function", "a wrong password is refused"])
        self.assertIn("auth.spec.ts", chosen)
        for name, text in chosen.items():
            self.assertTrue(areas(name + " " + text) & {"auth"}, name)

    def test_an_unrecognised_change_runs_everything(self):
        chosen, why = select(FERNWAY, "Low", ["root", "Fix spelling in README"])
        self.assertEqual(chosen, FERNWAY)
        self.assertIn("no spec file matches", why)

    def test_demo_shop_cart_change(self):
        # both Demo Shop files test the cart (the total, and the cart asking a visitor to log in), so both run
        chosen, why = select(SHOP, "Medium", ["cart", "Limit cart quantity to 10"])
        self.assertEqual(set(chosen), {"checkout.spec.ts", "navigation.spec.ts"})
        self.assertIn("every spec file matches", why)

    def test_demo_shop_menu_change_skips_checkout(self):
        chosen, _ = select(SHOP, "Low", ["navigation", "Reorder the main menu links"])
        self.assertEqual(set(chosen), {"navigation.spec.ts"})

    def test_selection_never_returns_nothing(self):
        for label in ("Low", "Medium", "High", None):
            for signals in ([], [""], ["zzz"], ["checkout"]):
                self.assertTrue(select(SHOP, label, signals)[0], (label, signals))


if __name__ == "__main__":
    unittest.main()
