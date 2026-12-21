"""T-077 the new user guide's memory: which pages an account has seen is kept on the server, per account, so it
survives signing out and a new device, and goes when the account is deleted."""
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.accounts import hash_password
from backend.db import Base, GuideSeen, SessionLocal, User, engine, init_db
from backend.main import app
from backend.settings import settings

PASSWORD = "Guide-Tester-2026"


class GuideTests(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(engine)
        init_db()
        with SessionLocal() as db:
            for email in ("new@verixa.test", "other@verixa.test"):
                db.add(User(email=email, name="New User", password_hash=hash_password(PASSWORD)))
            db.commit()

    def login(self, email="new@verixa.test"):
        client = TestClient(app, base_url=settings.public_url, headers={"Origin": settings.public_url})
        res = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        self.assertEqual(res.status_code, 200, res.text)
        return client

    def seen(self, client):
        return client.get("/api/session").json()["guides_seen"]

    def test_a_new_account_has_seen_nothing_and_each_page_is_remembered_after_logout(self):
        client = self.login()
        self.assertEqual(self.seen(client), [])
        for page in ("risk", "connect", "risk"):  # twice changes nothing
            self.assertEqual(client.post("/api/account/guides", json={"page": page}).status_code, 204)
        self.assertEqual(self.seen(client), ["connect", "risk"])
        client.post("/auth/logout")
        self.assertEqual(self.seen(client), [])  # signed out: nothing about the account
        self.assertEqual(self.seen(self.login()), ["connect", "risk"])

    def test_it_is_kept_per_account(self):
        self.login().post("/api/account/guides", json={"page": "tests"})
        self.assertEqual(self.seen(self.login("other@verixa.test")), [])

    def test_only_signed_in_people_known_pages_and_this_site(self):
        self.assertEqual(TestClient(app).post("/api/account/guides", json={"page": "risk"}).status_code, 401)
        client = self.login()
        self.assertEqual(client.post("/api/account/guides", json={"page": "../admin"}).status_code, 422)
        res = client.post("/api/account/guides", json={"page": "risk"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.seen(client), [])

    def test_deleting_the_account_deletes_it(self):
        client = self.login()
        client.post("/api/account/guides", json={"page": "risk"})
        self.assertEqual(client.post("/api/account/delete", json={"password": PASSWORD}).status_code, 204)
        with SessionLocal() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(GuideSeen)), 0)


if __name__ == "__main__":
    unittest.main()
