"""T-054 Customer acceptance: is what Run Now reports true? Measured on a real shop whose bugs are known.

The real app is started as a customer would (uvicorn, alembic upgrade head on an empty SQLite file), signed in over
HTTP, the Test Library uploaded over HTTP, and Run Now pressed over HTTP. Only the pull request's analysis is written
straight to the database (High risk, so everything runs), because it would need GitHub. The referee is plain Playwright
and plain Newman on the same files and the same shop, without any Verixa code.

Asserts:
  1. Fresh install: `python -m alembic upgrade head` works from the app's folder and makes the SQLite file's folder itself.
  2. For the shop without bugs and with all four bugs (the whole suite, 51 tests), and with each bug alone (the collection
     and the specs about that part): every test has exactly the result
     the referee gives, the failures are exactly the ones that bug must break, each is a real_bug, and each has a ticket
     draft. Negative: without bugs there is no failure, no bug and no ticket.
  3. A pull request that is not on staging yet: every UI test and API request is deployment_pending, none is a failure,
     and the shop is asked nothing but its version.
  4. Staging down: the run fails with a message that says so, no test is reported and no ticket is drafted.
  5. A customer's own suite, in styles the shop's suite does not use (describe, beforeEach, tests made in a loop, a soft
     assertion, test.skip, test.fail, a negated assertion that fails, a file that cannot load): same results as the
     referee; the known bug is not filed; the broken file is reported without losing the others.
  6. Negatives: another account sees none of these runs; a spec importing a file that was not uploaded is refused.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="verixa-t054-"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT, SHOP_PORT = free_port(), free_port()
URL, SHOP = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{SHOP_PORT}"  # not localhost: some computers try IPv6 first, 2 s a request
for name in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN", "CLASSIFY_MODELS",
             "REPORT_MODELS", "DRAFT_MODELS", "ANALYSIS_MODELS", "JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN",
             "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "ATLASSIAN_CLIENT_ID", "ATLASSIAN_CLIENT_SECRET", "SMTP_HOST"):
    os.environ[name] = ""  # no key is used, also when this machine has some: rules must decide everything
os.environ.update({"SECRET_KEY": "acceptance-only-0123456789abcdef", "WEBHOOK_SECRET": "acceptance-only-webhook-0123456789",
                   "DATABASE_URL": "sqlite:///" + (TMP / "new" / "folder" / "verixa.db").as_posix(), "PUBLIC_URL": URL,
                   "STAGING_BASE_URL": SHOP, "EVIDENCE_DIR": str(TMP / "evidence"), "LITELLM_LOCAL_MODEL_COST_MAP": "True",
                   "AGENT_TRACE_FILE": str(TMP / "trace.jsonl"), "AGENT_TRACE_CONSOLE": "0"})

import httpx  # noqa: E402

TESTS = ROOT / "staging" / "startup" / "tests"
SUITE = {p.name: p.read_text(encoding="utf-8") for p in sorted((TESTS / "playwright").glob("*.spec.ts"))}
COLLECTION = (TESTS / "postman" / "fernway.postman_collection.json").read_text(encoding="utf-8")
HEAD, OLD = "a1b2c3d4" * 5, "0f0e0d0c" * 5
# bug -> what it breaks, from the shop's code. The collection's requests share one cart, so a doubled coupon also makes the
# checkout total wrong, and ten oversold microphones change the total of every later request.
MUST_FAIL = {
    "search_case": {"search finds products whatever the case", "Catalog / Search ignores case"},
    "coupon_twice": {"WELCOME10 takes 10% off the subtotal", "Cart and checkout / Apply WELCOME10",
                     "Cart and checkout / Check out"},
    "stock_oversell": {"you cannot add more than is in stock", "Cart and checkout / Add more than is in stock",
                       "Cart and checkout / Apply WELCOME10", "Cart and checkout / Check out"},
    "checkout_500": {"checkout goes through shipping, review and confirmation", "a placed order shows up in the account",
                     "another account cannot open my order", "Cart and checkout / Check out",
                     "Cart and checkout / Orders list the new order"},
}
# The healthy shop and the shop with all four bugs run everything; a shop with one bug runs the collection and these specs,
# which keeps the proof inside run.py's 15 minutes.
SPECS_FOR = {"search_case": ["catalog"], "coupon_twice": ["cart"], "stock_oversell": ["product"], "checkout_500": ["checkout", "account"]}
IMPORT = "import { test, expect } from '@playwright/test';\n"
OWN = {
    "styles.spec.ts": IMPORT + """
test.describe('Shop window', () => {
  test.beforeEach(async ({ page }) => { await page.goto('/shop'); });
  for (const word of ['desk', 'lamp']) {
    test(`searching for ${word} keeps the search page`, async ({ page }) => {
      await page.goto('/shop?q=' + word);
      await expect(page).toHaveURL(new RegExp(word));
    });
  }
  test('the title is not empty', async ({ page }) => { expect(await page.title()).not.toBe(''); });
  test('the shop never says Fernway', async ({ page }) => { expect(await page.title()).not.toContain('Fernway'); });
  test('two soft checks', async ({ page }) => {
    expect.soft(await page.title()).toBe('Nothing like this');
    await expect(page.locator('body')).toBeVisible();
  });
  test.skip('gift cards are sold', async () => {});
  test('known bug: the shop speaks Latin', async ({ page }) => {
    test.fail();
    await expect(page.locator('body')).toContainText('Lorem ipsum', { timeout: 500 });
  });
});
""",
    "broken.spec.ts": IMPORT + "const settings: any = undefined;\nconst url = settings.url;\ntest('never starts', async () => { expect(url).toBe(1); });\n",
}
OWN_FAILS = {"the shop never says Fernway", "two soft checks"}
E2E = ROOT / "tests" / "e2e" / "node_modules"
NODE = shutil.which("node") or "node"
py = sys.executable
fails: list[str] = []
procs: list[subprocess.Popen] = []


def check(name: str, ok: bool, info: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info and not ok else ""), flush=True)
    if not ok:
        fails.append(name)


def serve(args: list[str], url: str, **env: str) -> subprocess.Popen:
    out = open(TMP / f"server-{len(procs)}.log", "w", encoding="utf-8")
    p = subprocess.Popen([py, "-m", "uvicorn", *args], cwd=ROOT, env={**os.environ, **env}, stdout=out, stderr=subprocess.STDOUT)
    procs.append(p)
    for _ in range(240):
        try:
            httpx.get(url, timeout=2)
            return p
        except httpx.HTTPError:
            time.sleep(0.25)
    raise SystemExit(f"{args} did not start: {Path(out.name).read_text(encoding='utf-8')[-800:]}")


def stop(p: subprocess.Popen) -> None:
    p.terminate()
    p.wait(20)


def shop(bugs: str, commit: str = HEAD) -> subprocess.Popen:
    return serve(["app:app", "--app-dir", "staging/startup", "--port", str(SHOP_PORT)], SHOP + "/api/version",
                 SHOP_BUGS=bugs, SHOP_COMMIT=commit)


def referee(specs: dict[str, str], collection: str | None) -> dict[str, str]:
    """title -> passed, failed or skipped, from plain Playwright and plain Newman. Nothing here imports Verixa."""
    work = Path(tempfile.mkdtemp(prefix="referee-", dir=TMP))
    (work / "specs").mkdir()
    for name, text in specs.items():
        (work / "specs" / name).write_text(text, encoding="utf-8")
    shim = work / "node_modules" / "@playwright" / "test"
    shim.mkdir(parents=True)
    (shim / "package.json").write_text('{"name": "@playwright/test", "main": "index.js"}', encoding="utf-8")
    real = json.dumps(str(E2E / "@playwright" / "test" / "index.js"))
    (shim / "index.js").write_text(f"module.exports = require({real});", encoding="utf-8")
    (work / "playwright.config.js").write_text("module.exports = " + json.dumps({
        "testDir": "./specs", "workers": 1, "use": {"baseURL": SHOP}, "reporter": [["json", {"outputFile": "r.json"}]]}), encoding="utf-8")
    subprocess.run([NODE, str(E2E / "@playwright" / "test" / "cli.js"), "test"], cwd=work, capture_output=True, timeout=900)
    out: dict[str, str] = {}

    def walk(suite: dict) -> None:
        for s in suite.get("specs", []):
            out[s["title"]] = {"expected": "passed", "unexpected": "failed", "skipped": "skipped"}[s["tests"][0]["status"]]
        for child in suite.get("suites", []):
            walk(child)
    for s in json.loads((work / "r.json").read_text(encoding="utf-8"))["suites"]:
        walk(s)
    if collection:
        (work / "c.json").write_text(collection, encoding="utf-8")
        subprocess.run([NODE, str(E2E / "newman" / "bin" / "newman.js"), "run", "c.json", "--env-var", f"baseUrl={SHOP}", "-r", "json",
                        "--reporter-json-export", "n.json"], cwd=work, capture_output=True, timeout=300)
        for ex in json.loads((work / "n.json").read_text(encoding="utf-8"))["run"]["executions"]:
            bad = ex.get("requestError") or any(a.get("error") for a in ex.get("assertions") or [])
            out[ex["item"]["name"]] = "failed" if bad else "passed"
    return out


def press(client: httpx.Client) -> dict:
    r = client.post("/api/runs", json={"pr_number": 7})
    if r.status_code != 202:
        raise SystemExit(f"Run Now refused: {r.status_code} {r.text}")
    end = time.time() + 900
    while time.time() < end:
        item = client.get("/api/runs?pr_number=7").json()["items"][0]
        if item["state"] != "running":
            return item
        time.sleep(1)
    raise SystemExit("the run never ended")


def results(run: dict) -> dict[str, dict]:
    return {t["title"]: t for r in run["runs"] for t in r["results"]}


def failed(run: dict) -> set[str]:
    return {title for title, t in results(run).items() if t["status"] not in ("passed", "skipped")}


def tickets(run: dict) -> int:
    from sqlalchemy import func, select

    from backend.agent_db import TestRun, Ticket
    from backend.db import SessionLocal
    with SessionLocal() as db:
        ids = [r["run_id"] for r in run["runs"]]
        return db.scalar(select(func.count(Ticket.id)).join(TestRun, Ticket.run_id == TestRun.id).where(TestRun.run_id.in_(ids))) or 0


def same(run: dict, truth: dict[str, str]) -> str:
    """Empty when Verixa and the referee agree on every test, else the differences."""
    mine = {title.split(" / ")[-1]: "failed" if title in failed(run) else t["status"] for title, t in results(run).items()}
    return "; ".join(f"{k}: Verixa {mine.get(k)}, referee {truth.get(k)}" for k in sorted(mine.keys() | truth.keys()) if mine.get(k) != truth.get(k))


def main() -> None:
    made = subprocess.run([py, "-m", "alembic", "upgrade", "head"], cwd=ROOT, capture_output=True, text=True)
    check("1. alembic upgrade head works on a fresh install and an empty SQLite path", made.returncode == 0, made.stderr[-400:])
    serve(["backend.main:app", "--port", str(PORT)], URL + "/")

    from backend.accounts import hash_password
    from backend.agent_db import RiskAssessment
    from backend.db import Project, SessionLocal, User
    with SessionLocal() as db:
        for n in (1, 2):
            user = User(email=f"qa{n}@customer.test", name="Quality Lead", password_hash=hash_password("Accept-2026-Verixa"))
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, repo=f"customer/shop{n}", jira_key="QA", jira_name="Quality")
            db.add(project)
            db.flush()
            if n == 1:
                db.add(RiskAssessment(project_id=project.id, repo=project.repo, pr_number=7, head_sha=HEAD, state="scored", title="New checkout",
                                      risk_label="High", score=80, modules_touched='["src/checkout"]', created_at=datetime.now(timezone.utc)))
        db.commit()

    def signed_in(n: int) -> httpx.Client:
        c = httpx.Client(base_url=URL, headers={"Origin": URL}, timeout=60)
        r = c.post("/auth/login", json={"email": f"qa{n}@customer.test", "password": "Accept-2026-Verixa"})
        if r.status_code != 200:
            raise SystemExit(f"login: {r.status_code} {r.text}")
        return c
    one, two = signed_in(1), signed_in(2)

    def upload(specs: dict[str, str], collection: str | None = None) -> httpx.Response:
        body: dict = {"specs": [{"name": k, "text": v} for k, v in specs.items()]}
        if collection:
            body["collection"] = {"name": "fernway.postman_collection.json", "text": collection}
        return one.post("/api/library/apply", json=body)

    def clear(names: list[str]) -> None:
        for name in names:
            one.delete(f"/api/library/specs/{name}")
        one.delete("/api/library/collection")
    r = upload(SUITE, COLLECTION)
    check("the shop's 7 specs and its collection are accepted", r.status_code == 200, r.text[:300])

    for label, bugs in [("no bugs", []), *((b, [b]) for b in MUST_FAIL), ("all four bugs", list(MUST_FAIL))]:
        suite = SUITE if len(bugs) != 1 else {n + ".spec.ts": SUITE[n + ".spec.ts"] for n in SPECS_FOR[bugs[0]]}
        clear(list(SUITE))
        if (r := upload(suite, COLLECTION)).status_code != 200:
            raise SystemExit(f"upload: {r.status_code} {r.text}")
        app = shop(",".join(bugs))
        truth = referee(suite, COLLECTION)
        stop(app)
        app = shop(",".join(bugs))  # its data is in memory: the same clean start for both
        run = press(one)
        stop(app)
        want = set().union(*(MUST_FAIL[b] for b in bugs))
        check(f"2. {label}: all {len(truth)} results are the referee's", run["state"] == "results_ready" and (len(truth) == 51 or len(bugs) == 1) and not same(run, truth),
              f"{run['state']} {run['note']} {same(run, truth)}")
        check(f"2. {label}: exactly the {len(want)} tests it breaks fail", failed(run) == want, str(failed(run) ^ want))
        wrong = [t for t in failed(run) if results(run)[t]["classification"] != "real_bug"]
        check(f"2. {label}: each is a real bug with a ticket draft", not wrong and run["counts"]["real_bug"] == len(want) == tickets(run),
              f"{wrong} {run['counts']} tickets {tickets(run)}")

    app = shop("checkout_500", OLD)
    run = press(one)
    asked = [ln for ln in (TMP / f"server-{len(procs) - 1}.log").read_text(encoding="utf-8").splitlines() if '"GET /' in ln or '"POST /' in ln]
    stop(app)
    classes = [t["classification"] for t in results(run).values()]
    check("3. not deployed yet: all 51 are deployment pending and none is a failure",
          classes == ["deployment_pending"] * 51 and run["counts"]["failed"] == 0 and tickets(run) == 0, f"{run['counts']} {run['note']}")
    check("3. not deployed yet: the shop is asked only for its version and whether it answers",
          all(" /api/version " in ln or " / " in ln for ln in asked), str(asked[:5]))

    run = press(one)  # the shop is stopped
    check("4. staging down: the run says so and reports no test",
          run["state"] == "failed" and (run["note"] or "").startswith("Staging did not answer") and not run["runs"], f"{run['state']} {run['note']}")

    clear(list(SUITE))
    r = upload(OWN)
    check("5. the customer's own suite is accepted", r.status_code == 200, r.text[:300])
    app = shop("")
    truth = referee({"styles.spec.ts": OWN["styles.spec.ts"]}, None)
    run = press(one)
    stop(app)
    broken = "broken.spec.ts could not be loaded, so none of its tests ran"
    got = results(run)
    check("5. the broken file is reported, as no bug", broken in got and got[broken]["classification"] is None, str(list(got)))
    run["runs"][0]["results"] = [t for t in run["runs"][0]["results"] if t["title"] != broken]
    check("5. all other results are the referee's", len(truth) == 7 and not same(run, truth), f"{len(truth)} {same(run, truth)}")
    check("5. only the two wrong titles are bugs, the known bug is not", failed(run) == OWN_FAILS and run["counts"]["real_bug"] == 2 == tickets(run),
          f"{failed(run)} {run['counts']} tickets {tickets(run)}")

    check("6. negative: another account sees none of these runs", two.get("/api/runs").json()["items"] == [])
    r = upload({"page.spec.ts": IMPORT + "import { Login } from './login';\ntest('opens the login', async () => { expect(Login).toBeTruthy(); });\n"})
    check("6. negative: a spec that needs a file it does not have is refused at upload", r.status_code >= 400 and "./login" in r.text, f"{r.status_code} {r.text[:200]}")


try:
    main()
finally:
    for proc in procs:
        if proc.poll() is None:
            proc.kill()
print(f"\n{len(fails)} failed" if fails else "\nAll checks passed")
sys.exit(1 if fails else 0)
