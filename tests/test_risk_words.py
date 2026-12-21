"""T-052: password hashing and cross-site settings are High, container files Medium, and plural keywords match."""
import os
import unittest
from unittest import mock

from agents.risk_rules import assess


def label(path: str, patch: str | None = None, lines: int = 5) -> str:
    return assess([{"filename": path, "additions": lines, "deletions": 0, "patch": patch}], 0)["risk_label"]


class RiskWordsTests(unittest.TestCase):
    def test_password_hashing_is_high_from_one_mention(self):
        for line in ("+digest = bcrypt.hash(value)", "+from argon2 import PasswordHasher", "+key = hashlib.scrypt(value)",
                     "+hashlib.pbkdf2_hmac('sha256', value, salt, 1000)"):
            self.assertEqual(label("src/lib/hash.py", line), "High", line)

    def test_cross_site_settings_are_high(self):
        for path in ("src/middleware/cors.py", "src/middleware/csrf.ts", "src/corsOptions.ts"):
            self.assertEqual(label(path), "High", path)

    def test_container_files_are_medium(self):
        for path in ("Dockerfile", "docker/web.conf", "docker-compose.yml", "Containerfile"):
            self.assertEqual(label(path), "Medium", path)

    def test_plural_keywords_from_the_settings_match(self):
        with mock.patch.dict(os.environ, {"HIGH_RISK_KEYWORDS": "ledgers", "MEDIUM_RISK_KEYWORDS": "widgets"}):
            self.assertEqual(label("src/ledgers/sum.py"), "High")
            self.assertEqual(label("src/ledger/sum.py"), "High")
            self.assertEqual(label("src/widgets/box.py"), "Medium")

    def test_look_alikes_stay_low(self):
        for path, patch in (("src/lib/hash.py", "+digest = hashlib.sha256(data)"), ("src/utils/hashmap.py", None),
                            ("src/correlation/rank.py", None), ("src/scores/list.py", None),
                            ("docs/bcrypt.md", "+bcrypt"), ("tests/test_hash.py", "+bcrypt.hash(x)")):
            self.assertEqual(label(path, patch), "Low", path)


if __name__ == "__main__":
    unittest.main()
