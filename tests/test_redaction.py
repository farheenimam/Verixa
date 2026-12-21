"""T-070 Secret redaction (SECURITY.md): API keys, bearer and basic auth, passwords, cookies, session ids, JWTs, private
keys, connection strings, and personal data (emails, phone numbers) are removed before any model call or ticket. Values
are realistic fakes, split so secret scanners do not trip over this file. Ordinary code and text stay as they are."""
import json
import time
import unittest

from agents.redact import HIDDEN, HIDDEN_PERSONAL, hide_personal, hide_secrets, redact
from backend.agent_db import EvidenceRow, TestResultRow, TestRun
from backend.db import SessionLocal
from backend.evidence_bundle import bundle_run, redacted_copy, write_bundles
from backend.failure_classifier import user_prompt
from backend.playwright_runner import Classification, TestResult, TestStatus

from .test_evidence_bundle import BundleCase

SECRETS = {
    "OpenAI key": "sk-" + "proj-Qw3rTy7Ui9Op1As5Df8Gh2Jk",
    "OpenRouter key": "sk-or-v1-" + "8f2a9c4e6b1d3f5a7c9e0b2d4f6a8c1e",
    "Groq key": "gsk_" + "Lm4Nb7Vc2Xz9Qa1Ws5Ed8Rf",
    "GitHub token": "ghp_" + "R7tY2uI9oP4aS6dF1gH8jK3lZ5xC0vB2nM7q",
    "GitHub fine-grained token": "github_pat_" + "11ABCDEFG0aBcDeFgHiJkL_mNoPqRsTuVwXyZ0123456789",
    "GitLab token": "glpat-" + "xY7zW2vU9tS4rQ1pO6nM",
    "npm token": "npm_" + "aB3cD5eF7gH9iJ1kL3mN5oP7qR9sT1uV3wX5",
    "Google API key": "AIza" + "SyD-9tSrke72PouQMnMX-a7eZSW0jkFMBWY",
    "Google OAuth token": "ya29." + "a0AfH6SMBx7Qz3Rk9Lm2Np5Tv8Wy1Zc4",
    "Atlassian token": "ATATT" + "3xFfGF0T8mQ2zR7kP4wL9vN1cB6hJ5sD3",
    "Hugging Face token": "hf_" + "QwErTyUiOpAsDfGhJkLzXcVbNm123456",
    "AWS access key": "AKIA" + "Z3T7QK2M9XW4PL8R",
    "Stripe key": "sk_live_" + "51Hq8RkLm2Np5Tv8Wy1Zc4",
    "Slack token": "xoxb-" + "2048-5521-8F3kL9mQ2zR7",
}


class KnownFormats(unittest.TestCase):
    def test_every_key_format_is_hidden_wherever_it_appears(self):
        for name, secret in SECRETS.items():
            for text in (f"key={secret}", f'{{"value": "{secret}"}}', f"console.error rejected {secret} for /pay",
                         f"GET http://localhost:8030/api?x={secret}"):
                with self.subTest(name=name, text=text[:30]):
                    clean, found = hide_secrets(text)
                    self.assertNotIn(secret, clean)
                    self.assertGreaterEqual(found, 1)

    def test_auth_headers_cookies_and_session_ids(self):
        basic = "YWRtaW46" + "czNjcjN0UGFzcw=="
        jwt = "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiI0MiIsInJvbGUiOiJhZG1pbiJ9.Wd8Qk2mT7pL4zR9vX1cB6hJ5sD3fG0aN"
        cases = {
            f"Authorization: Bearer {jwt}": jwt,
            f'"authorization": "Basic {basic}"': basic,
            "Cookie: sessionid=9f8e7d6c5b4a3f2e1d0c; csrftoken=Ab12Cd34Ef56": "9f8e7d6c5b4a3f2e1d0c",
            '"set-cookie": "connect.sid=s%3AQk2mT7pL4zR9.vX1cB6hJ5sD3; Path=/; HttpOnly"': "s%3AQk2mT7pL4zR9",
            'session_id = "a81f3c9e2b7d4f60"': "a81f3c9e2b7d4f60",
            "POST /checkout?sessionid=7c1e9a3f5b2d8c4e&cart=3": "7c1e9a3f5b2d8c4e",
            "GET /oauth/callback?code=4/0AY0e-g7Xq2Zr9Lm&state=x": "4/0AY0e-g7Xq2Zr9Lm",
            "redirect https://cdn.example.com/file.zip?sig=Qk2mT7pL4zR9vX1c&exp=1700": "Qk2mT7pL4zR9vX1c",
            "DATABASE_URL=postgresql://shop:Pg5ecretPass@ep-cool-db.neon.tech/main": "Pg5ecretPass",
            'password: "Winter2026!"': "Winter2026!",
            "Authorization: Token 9f8e7d6c5b4a3f2e1d0c": "9f8e7d6c5b4a3f2e1d0c",
            "Server=db;User Id=sa;Password=Hunter2!x;Encrypt=true": "Hunter2!x",
            jwt: jwt,
        }
        for text, secret in cases.items():
            with self.subTest(text=text[:40]):
                clean, found = hide_secrets(text)
                self.assertNotIn(secret, clean)
                self.assertIn(HIDDEN, clean)
                self.assertGreaterEqual(found, 1)

    def test_a_private_key_block(self):
        key = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmU\n-----END OPENSSH PRIVATE KEY-----"
        self.assertEqual(hide_secrets(f"id_ed25519:\n{key}\ndone"), (f"id_ed25519:\n{HIDDEN}\ndone", 1))

    def test_ordinary_code_and_text_are_left_alone(self):
        for line in ("const cookie = document.cookie;", "res.cookie('theme', theme)", "headers: { cookie: cookieHeader }",
                     "Basic authentication is not used here", "authorization: requireRole('admin')",
                     "GET /products?page=2&sort=price", "GET /search?code=ab", "const sessionId = req.session.id;",
                     "+2026-11-21 release notes", "+1 test passed", "version 1.64.1", "user.email = form.email",
                     "@@ -12,7 +12,9 @@", "npm_config_cache=/tmp/x", "glpat-short",
                     # review of T-070: these must not count as a leaked secret (the count raises a PR's risk)
                     "fetch(`/api/items?key=${itemKey}`)", "`/oauth?code=${authCode}`", '<a href="/x?key=product-123">',
                     "headers: { Cookie: `session=${sid}` }", "cookie: 'theme=dark'", "+0.25 0.50 0.75 1.00"):
            with self.subTest(line=line):
                self.assertEqual(hide_secrets(line), (line, 0))
                self.assertEqual(hide_personal(line), (line, 0))


    def test_long_runs_do_not_slow_redaction_down(self):
        # minified code, base64 and dotted names in a 1 MB log: each pattern must stay linear (the review measured 3 s
        # for 4 KB with the old forms).
        for chunk in ("a.", "a-", "a.a@", "+1 ", "x=", "password.", "?key=1",
                      # T-076 patterns: config lines, URL passwords with @, mysql -p, cards, webhooks, escapes
                      "password: a1", "http://a:a@", "a@", "mysql -p ", "4 ", "4111", "--password=", "\\u002d", "%5F",
                      "hooks.slack.com/services/", "\u200b"):
            # linear means 4x the text takes about 4x the time (noise allowed up to 12x); a backtracking pattern takes
            # 16x or more. The ratio holds on a slow machine too, and the absolute cap still catches anything pathological
            def timed(size: int) -> float:
                text = (chunk * (size // len(chunk) + 1))[:size]  # the size whatever the chunk length
                best = float("inf")
                for _ in range(2):  # best of two, so one pause of a busy machine does not count
                    began = time.perf_counter()
                    redact(text)
                    best = min(best, time.perf_counter() - began)
                return best
            small, large = timed(250_000), timed(1_000_000)
            self.assertLess(large, 10.0, chunk)
            self.assertLess(large, max(small, 0.05) * 12, chunk)


class AttackTest(unittest.TestCase):
    """T-076: what an attack test got past T-070, each a realistic log or config line."""
    def test_disguised_and_new_formats_are_hidden(self):
        groq, oai = SECRETS["Groq key"], SECRETS["OpenAI key"]
        cases = {
            f"GET /x?q={groq.replace('_', '%5F')}": groq[4:],                      # URL-encoded
            f"key {groq[:6]}\u200b{groq[6:]}": groq[6:],                     # zero-width space inside it
            '{"k": "sk\\u002d' + oai[3:] + '"}': oai[3:],                         # JSON escape, written as \u002d
            "db:\n  password: hunter2pass\n": "hunter2pass",                       # YAML
            "DB_PASSWORD=Winter2026x": "Winter2026x",                               # .env, unquoted
            "psql --password=Sup3rS3cret! -h db": "Sup3rS3cret!",
            "mysql -uroot -pSup3rS3cret!x shop": "Sup3rS3cret!x",
            "https://hooks.slack.com/services/T0000/B0000/" + "XXXXXXXXXXXXXXXXXXXXXXXX": "XXXXXXXXXXXXXXXXXXXXXXXX",
            "https://discord.com/api/webhooks/123456789/" + "abcDEF123ghiJKL456mnoPQR789stu": "abcDEF123ghiJKL456mnoPQR789stu",
            "postgres://shop:p@ss" + "W0rd99@db.neon.tech/main": "W0rd99",          # @ inside the password
            "db_password: Hunter2pass\r\n": "Hunter2pass",                     # Windows line end
            "export PGPASSWORD=Hunter2pass": "Hunter2pass",
            "set DB_PASSWORD=Hunter2pass": "Hunter2pass",
            "- password: Hunter2pass": "Hunter2pass",                              # YAML list item
            "passphrase: Correct7horse": "Correct7horse",
            "psql --password 'Sup3rS3cret!'": "Sup3rS3cret!",                    # quoted
            "mysql -p'Sup3rS3cret!x' shop": "Sup3rS3cret!x",
            "https://outlook.office.com/webhook/abc123def456ghi789jkl012/IncomingWebhook/x": "abc123def456ghi789jkl012",
        }
        for text, secret in cases.items():
            with self.subTest(text=text[:40]):
                clean, found = hide_secrets(text)
                self.assertNotIn(secret, clean)
                self.assertGreaterEqual(found, 1)

    def test_a_cleaned_json_log_stays_json(self):
        # only key characters are decoded: an escaped quote or backslash stays escaped (evidence copies are JSON)
        raw = '{"m": "a \\u0022q\\u0022 b \\u005c c"}'
        self.assertEqual(json.loads(redact(raw)[0]), json.loads(raw))

    def test_card_numbers_are_personal_data(self):
        for text in ("card 4111 1111 1111 1111 exp 12/29", "pan=5500005555555559", "amex 3782-822463-10005"):
            with self.subTest(text=text):
                clean, found = hide_personal(text)
                self.assertIn(HIDDEN_PERSONAL, clean)
                self.assertEqual(found, 1)
                self.assertEqual(hide_secrets(text)[1], 0)  # not counted as a leaked key

    def test_lookalikes_stay(self):
        for line in ("const password = getPassword(1);", "password: ${DB_PASSWORD}", "  password: passwordInput",
                     "order 4111111111111112 shipped",       # fails the Luhn check
                     "at 1700000000000 ms", "build 20261122013045", "mysql -p shop", "--password <secret>",
                     "price 50%2E00", "see https://api.slack.com/methods",
                     # review of T-076: paths and hash or length fields are not passwords
                     "PWD=/home/user/proj1", "OLDPWD=/home/x2", "  pwd: /usr/local/bin2", "password_hash: bcrypt12",
                     "password_length: 12345678"):
            with self.subTest(line=line):
                self.assertEqual(hide_secrets(line)[1], 0)
                self.assertEqual(hide_personal(line)[1], 0)


class PersonalData(unittest.TestCase):
    def test_emails_and_international_phones_are_hidden(self):
        for text, value in (("Contact sana.qa+tests@acme-corp.com.pk for access", "sana.qa+tests@acme-corp.com.pk"),
                            ("signed up as demo@verixa.dev", "demo@verixa.dev"),
                            ("call +92 300 1234567 if it fails", "300 1234567"), ("tel: +44 (20) 7946 0958", "7946 0958"),
                            ("whatsapp +923001234567", "923001234567"), ("+1-415-555-0132 (support)", "415-555-0132")):
            with self.subTest(text=text):
                clean, found = hide_personal(text)
                self.assertNotIn(value, clean)
                self.assertIn(HIDDEN_PERSONAL, clean)
                self.assertEqual(found, 1)

    def test_personal_data_is_not_counted_as_a_secret(self):
        # the secret count is a risk factor of a pull request; an email in it is not a leaked key
        text, found = redact(f"owner ada@example.com uses {SECRETS['Groq key']}")
        self.assertEqual(found, 1)
        self.assertNotIn("ada@example.com", text)
        self.assertNotIn(SECRETS["Groq key"], text)
        self.assertEqual(hide_secrets("owner ada@example.com")[1], 0)


class ModelAndTicketInput(BundleCase):
    def test_the_classifier_prompt_has_no_secret_or_personal_data(self):
        t = TestResult(test_id="a:1", title="pay as ada@example.com", file="a.spec.ts", line=1, status=TestStatus.failed,
                       error=f"401 with Cookie: sid={SECRETS['Stripe key']}",
                       failed_requests=[f"POST /pay?access_token={SECRETS['Google OAuth token']} -> 401"],
                       console=["support +92 300 1234567"])
        prompt = user_prompt(t)
        for value in ("ada@example.com", SECRETS["Stripe key"], SECRETS["Google OAuth token"], "300 1234567"):
            self.assertNotIn(value, prompt)

    def test_report_bundles_are_clean_and_their_logs_marked_redacted(self):
        console = [f"error: payment for ada@example.com refused, key {SECRETS['OpenAI key']}"]
        network = [{"method": "POST", "url": f"http://localhost:8030/pay?token={SECRETS['Atlassian token']}", "type": "fetch",
                    "status": 500, "ms": 4}]
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug, network, console),
                           self.result(2, TestStatus.timed_out, Classification.timeout, network, console))
        path = write_bundles(run_id)
        text = path.read_text(encoding="utf-8")
        for value in ("ada@example.com", SECRETS["OpenAI key"], SECRETS["Atlassian token"]):
            self.assertNotIn(value, text)
        self.assertGreaterEqual(json.loads(text)[0]["secrets_hidden"], 2)
        with SessionLocal() as db:
            rows = db.query(EvidenceRow.redacted, EvidenceRow.kind, EvidenceRow.path, TestResultRow.classification)                 .join(TestResultRow, TestResultRow.id == EvidenceRow.result_id).join(TestRun, TestRun.id == TestResultRow.run_id)                 .filter(TestRun.run_id == run_id).all()
        bug = {kind: (flag, path) for flag, kind, path, cls in rows if cls == "real_bug"}
        # the real bug's logs are marked only because a whole cleaned copy exists beside the raw file
        self.assertEqual({k: f for k, (f, _) in bug.items()}, {"console": True, "network": True, "screenshot": False})
        for kind in ("console", "network"):
            raw = self.dir / bug[kind][1]
            copy = redacted_copy(raw).read_text(encoding="utf-8")
            for value in ("ada@example.com", SECRETS["OpenAI key"], SECRETS["Atlassian token"]):
                self.assertNotIn(value, copy)
            self.assertIn(HIDDEN, copy)
        self.assertIn(SECRETS["OpenAI key"], (self.dir / bug["console"][1]).read_text(encoding="utf-8"))  # raw stays raw
        # negative: the timeout's logs and the screenshot have no cleaned copy and stay redacted=False
        self.assertFalse(any(flag for flag, _, _, cls in rows if cls != "real_bug"))
        self.assertFalse(redacted_copy(self.dir / bug["screenshot"][1]).exists())
        self.assertEqual(bundle_run(run_id)[0].test_id, "a:1")


if __name__ == "__main__":
    unittest.main()
