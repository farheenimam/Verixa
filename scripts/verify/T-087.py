"""T-087 Fernway, the startup demo store on staging (staging/startup, port 8040).

Asserts:
  1. Fernway starts, says it is staging and reports the deployed commit and its features at /api/version, and serves
     every page the backlog names: landing (pricing link, FAQ, newsletter), pricing, sign up, log in, shop (search,
     category, sort, pages), product page with reviews, cart, the three checkout steps and the account with its orders
     and plan, by form as a browser would.
     Negatives: the cart and account send a signed out visitor to log in; a wrong password is 401; an unknown product
     is 404; a bad sort or page size is 422; a body that is not a JSON object is 400 (never a 500 that would look like a
     bug); an empty cart cannot check out (400); another account's order is not found (404); log in never redirects
     off the site (//evil.example).
  2. The test content passes Verixa's own Test Library checks (backend/validators.py): the 14 Playwright specs
     (TypeScript, 49 journeys) and the Postman collection (38 requests, every one with a test script).
  3. The collection runs through Verixa's Newman runner (backend/newman_runner.py, T-042) against the clean store:
     38 requests, all pass, with evidence per request.
  4. The 49 Playwright journeys run through Verixa's Playwright runner (backend/playwright_runner.py, T-041) and all
     pass on the clean store, each with screenshots and a trace.
  5. Negative: with the known bugs switched on (SHOP_BUGS=coupon_twice,search_case,stock_oversell,checkout_500,
     option_price,filter_stock) exactly the 10 journeys those bugs break fail and the other 39 pass; cancel_stock is run
     by itself, because checkout_500 stops an order from being placed; Verixa's failure classification (T-044)
     calls every one a real_bug by a rule that cites its evidence (a 500 answer for checkout, the failed assertion
     for the rest), with no model asked. The collection's matching requests fail the same way.
  6. The deployment_pending check (T-043) reads Fernway's commit: a pull request whose head is deployed runs; another
     head runs nothing and none of its tests is a failure.
  7. The T-018 Demo Shop is unchanged (staging/shop/app.py and its tests as T-018 left them).
"""
import asyncio, os, re, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# No model may be asked: rules must decide every failure. Placeholders only where a fresh clone has no .env.
for name in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "CLASSIFY_MODELS"):
    os.environ[name] = ""
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
if not (ROOT / ".env").exists():
    for name in ("SECRET_KEY", "WEBHOOK_SECRET"):
        os.environ.setdefault(name, "verify-only-placeholder-0123456789")
    for name in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "ATLASSIAN_CLIENT_ID", "ATLASSIAN_CLIENT_SECRET"):
        os.environ.setdefault(name, "verify-placeholder")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tempfile.gettempdir()) / "verixa-t087.db").replace("\\", "/")

import httpx  # noqa: E402

from backend.deployment_check import run_against_staging  # noqa: E402
from backend.failure_classifier import classify_run  # noqa: E402
from backend.newman_runner import run_newman  # noqa: E402
from backend.playwright_runner import Classification, Deployment, RunStatus, TestStatus, run_playwright  # noqa: E402
from backend.validators import validate_collection, validate_spec  # noqa: E402

APP = ROOT / "staging" / "startup"
SPECS = APP / "tests" / "playwright"
COLLECTION = APP / "tests" / "postman" / "fernway.postman_collection.json"
COMMIT = "f3e1a9c0ffee5eed"
BUGS = "coupon_twice,search_case,stock_oversell,checkout_500,option_price,filter_stock"
BROKEN = {  # journey -> the bug that breaks it
    "search finds products whatever the case": "search_case",
    "WELCOME10 takes 10% off the subtotal": "coupon_twice",
    "you cannot add more than is in stock": "stock_oversell",
    "checkout goes through shipping, review and confirmation": "checkout_500",
    "a placed order shows up in the account": "checkout_500",
    "another account cannot open my order": "checkout_500",
    "cancelling an order puts its items back in stock": "checkout_500",
    "buy again puts the items of an order back in the cart": "checkout_500",
    "a larger desk mat costs more": "option_price",
    "in stock only hides sold out products": "filter_stock",
}
BROKEN_REQUESTS = {"Catalog / Search ignores case", "Cart and checkout / Add more than is in stock",
                   "Cart and checkout / Apply WELCOME10", "Cart and checkout / Check out",
                   "Cart and checkout / Orders list the new order",
                   *(f"Variants, saved items and orders / {n}" for n in (
                       "In stock only", "Add a large sand desk mat", "Order the desk mat",
                       # these follow from the order that was never placed: its items stay in the cart, and there is no order
                       "Save the desk mat for later", "Move it back to the cart", "Cancel the order",
                       "An order cannot be cancelled twice", "Buy it again"))}
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
EVIDENCE = Path(tempfile.mkdtemp(prefix="verixa-t087-"))
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(bugs: str = "") -> tuple[subprocess.Popen, str]:
    port = free_port()
    env = {**os.environ, "SHOP_COMMIT": COMMIT, "SHOP_BUGS": bugs}
    proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(APP), "--port", str(port)],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"  # localhost tries IPv6 first on Windows, and uvicorn listens on IPv4 only
    for _ in range(80):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit("FAIL Fernway did not start")


def specs() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(SPECS.glob("*.spec.ts"))}


def h1(r: httpx.Response) -> str | None:
    m = re.search(r"<h1>(.*?)</h1>", r.text)
    return m.group(1) if m else None


# ---------- 1. the store ----------
proc, base = start()
try:
    c = httpx.Client(base_url=base, timeout=10)
    v = c.get("/api/version").json()
    check("Fernway is up on staging and reports its commit and features at /api/version",
          v.get("app") == "fernway" and v.get("environment") == "staging" and v.get("commit") == COMMIT
          and {"auth", "catalog", "reviews", "cart", "coupons", "checkout", "orders", "plans", "newsletter"} <= set(v.get("features", [])), str(v))
    home = c.get("/").text
    check("landing: hero, categories, featured products, FAQ, newsletter, pricing link",
          "Gear for a calmer, sharper workday" in home and "Shop by category" in home and "Featured" in home
          and "How fast is shipping?" in home and 'action="/newsletter"' in home and 'href="/pricing"' in home)
    check("pricing shows the three plans", all(f'aria-label="{n} plan"' in c.get("/pricing").text for n in ("Free", "Pro", "Team")))
    check("pages render: sign up, log in, shop, product",
          [h1(c.get(p)) for p in ("/signup", "/login", "/shop", "/shop/studio-headphones")]
          == ["Create your account", "Log in", "Shop", "Studio Headphones"])
    shop = c.get("/shop", params={"q": "lamp", "category": "lighting", "sort": "price_asc"}).text
    check("shop: search + category + sort by form", "1 products" in shop and "Halo Desk Lamp" in shop and "Glow Light Strip" not in shop, shop[-300:])
    page1, page2 = c.get("/shop").text, c.get("/shop", params={"page_no": 2}).text
    check("shop: 12 products in pages of six",
          "12 products" in page1 and page1.count('class="card product"') == 6 and page2.count('class="card product"') == 6
          and 'href="/shop?q=&category=&sort=featured&page_no=2"' in page1)
    check("product page lists its reviews", "I wear them all day." in c.get("/shop/studio-headphones").text)

    r = c.get("/cart", follow_redirects=False)
    check("negative: the cart sends a signed out visitor to log in", r.status_code == 303 and r.headers["location"] == "/login?next=/cart")
    r = c.get("/account", follow_redirects=False)
    check("negative: the account sends a signed out visitor to log in", r.status_code == 303 and r.headers["location"].startswith("/login"))
    check("negative: API login with a wrong password is 401",
          c.post("/api/auth/login", json={"email": "demo@fernway.test", "password": "wrong"}).status_code == 401)
    check("negative: an unknown product is 404 (page and API)",
          c.get("/shop/no-such-thing").status_code == 404 and c.get("/api/products/no-such-thing").status_code == 404)
    check("negative: a bad sort or page size is 422",
          [c.get("/api/products", params=p).status_code for p in ({"sort": "x"}, {"per_page": 0}, {"per_page": 51})] == [422, 422, 422])
    token = c.post("/api/auth/login", json={"email": "demo@fernway.test", "password": "fernway-demo-1"}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    check("negative: a body that is not a JSON object is 400, not 500",
          [c.post("/api/cart/items", headers=auth, content=b).status_code for b in (b"not json", b"[1]")] == [400, 400]
          and c.post("/api/auth/login", content=b"[]").status_code == 400)
    check("negative: true is not a quantity (422)",
          c.post("/api/cart/items", headers=auth, json={"slug": "tech-pouch", "quantity": True}).status_code == 422)
    check("negative: an empty cart cannot check out (400)", c.post("/api/checkout", headers=auth, json={}).status_code == 400)

    # a whole journey by form, as a browser does it: cart, coupon, the 3 checkout steps, account
    b = httpx.Client(base_url=base, timeout=10)
    b.post("/login", data={"email": "demo@fernway.test", "password": "fernway-demo-1", "next": "/shop"})
    b.post("/cart/add", data={"slug": "oak-monitor-stand", "quantity": "2"})
    b.post("/cart/coupon", data={"code": "SAVE15"})
    cart = b.get("/cart").text
    check("cart: quantities and SAVE15 ($15 off from $100)", 'id="subtotal">$178.00' in cart and 'id="discount">-$15.00' in cart, cart[-400:])
    step1 = b.get("/checkout").text
    check("checkout step 1: address and shipping (free standard shipping from $75)",
          'aria-current=step>1. Shipping' in step1 and "Standard (3-5 days): $0.00" in step1)
    b.post("/checkout", data={"full_name": "Demo Tester", "line1": "12 Harbour Road", "city": "Dubai", "postal_code": "00000",
                              "country": "AE", "shipping": "express"})
    review = b.get("/checkout/review").text
    check("checkout step 2: review with shipping and 8% tax",
          'aria-current=step>2. Review' in review and 'id="shipping">$14.99' in review and 'id="tax">$13.04' in review
          and 'id="total">$191.03' in review, review[-500:])
    done = b.post("/checkout/place", follow_redirects=True)
    check("checkout step 3: the order page", re.search(r"<h1>Order FW-\d+</h1>", done.text) is not None and "Thank you!" in done.text)
    order_path = str(done.url.path)
    account = b.get("/account").text
    check("account: the order and the plan", 'aria-label="Orders"' in account and 'id="plan">Free' in account)
    b.post("/subscribe", data={"plan": "team"})
    check("account: choosing a plan updates it", 'id="plan">Team' in b.get("/account").text)

    other = httpx.Client(base_url=base, timeout=10)
    other.post("/signup", data={"name": "Other", "email": f"other{time.time_ns()}@example.com", "password": "other2026x"})
    check("negative: another account's order is not found (page 404, API 404)",
          other.get(order_path).status_code == 404
          and c.get(f"/api/orders/{order_path.rsplit('/', 1)[-1]}", headers={"Authorization": "Bearer " + c.post(
              "/api/auth/signup", json={"name": "X", "email": f"x{time.time_ns()}@example.com", "password": "xx2026xx"}).json()["token"]}).status_code == 404)
    r = httpx.post(base + "/login", data={"email": "demo@fernway.test", "password": "fernway-demo-1", "next": "//evil.example/"},
                   follow_redirects=False)
    check("negative: log in never redirects off the site", r.status_code == 303 and r.headers["location"] == "/shop", r.headers.get("location", ""))

    # ---------- 2. Test Library checks ----------
    journeys = 0
    for name, text in specs().items():
        res = validate_spec(name, text)
        check(f"Test Library accepts {name}", not res["errors"] and not res["warnings"], str(res["errors"] + res["warnings"]))
        journeys += len(res["tests"])
    check("the specs hold 49 journeys", journeys == 49, str(journeys))
    col_text = COLLECTION.read_text(encoding="utf-8")
    res = validate_collection(COLLECTION.name, col_text)
    check("Test Library accepts the Postman collection: 38 requests, each with a test script",
          not res.get("errors") and len(res["requests"]) == 38 and all(r["has_tests"] for r in res["requests"]), str(res.get("errors")))

    # ---------- 3. Newman runner, clean store ----------
    run = run_newman(COLLECTION.name, col_text, base, run_id="fernway-newman-clean", evidence_root=EVIDENCE)
    bad = [f"{t.title}: {t.error}" for t in run.tests if t.status != TestStatus.passed]
    check("Verixa's Newman runner: all 38 requests pass on the clean store",
          run.status == RunStatus.completed and len(run.tests) == 38 and not bad, f"{run.status} {run.reason} {bad[:3]}")
    check("Newman evidence: one request/response file per request", len(run.evidence()) >= 38, str(len(run.evidence())))

    # ---------- 4. Playwright runner, clean store ----------
    run = run_playwright(specs(), base, run_id="fernway-clean", evidence_root=EVIDENCE, timeout_s=900)
    bad = [f"{t.title}: {(t.error or '')[:120]}" for t in run.tests if t.status != TestStatus.passed]
    check("Verixa's Playwright runner: all 49 journeys pass on the clean store",
          run.status == RunStatus.completed and run.count(TestStatus.passed) == 49 and not bad, f"{run.status} {run.reason} {bad[:3]}")
    kinds = {k for _, k, _ in run.evidence()}
    check("Playwright evidence: screenshots and a trace for every journey",
          {"screenshot", "trace"} <= kinds and all(t.screenshots and t.trace for t in run.tests), str(kinds))

    # ---------- 6. deployment_pending reads Fernway's commit ----------
    one = {"landing.spec.ts": specs()["landing.spec.ts"]}
    run = run_against_staging(one, base, COMMIT + "0" * 24, run_id="fernway-deployed", evidence_root=EVIDENCE)
    check("deployment check: the pull request's head is on staging, so its tests run",
          run.deployment == Deployment.deployed and run.staging_commit == COMMIT and run.count(TestStatus.passed) == 5,
          f"{run.deployment} {run.staging_commit} {run.count(TestStatus.passed)}")
    run = run_against_staging(one, base, "0123456789abcdef" + "0" * 24, run_id="fernway-pending", evidence_root=EVIDENCE)
    check("negative: another head is deployment_pending: nothing runs and nothing is a failure",
          run.deployment == Deployment.pending and not run.failures() and len(run.tests) == 5
          and all(t.status == TestStatus.skipped and t.classification == Classification.deployment_pending for t in run.tests),
          f"{run.deployment} {[(t.status, t.classification) for t in run.tests]}")
finally:
    proc.kill()

# ---------- 5. negative: the known bugs are caught and classified ----------
proc, base = start(BUGS)
try:
    run = run_playwright(specs(), base, run_id="fernway-bugs", evidence_root=EVIDENCE, timeout_s=900)
    run = asyncio.run(classify_run(run))
    failed = {t.title: t for t in run.tests if t.status != TestStatus.passed}
    check("with the bugs on, exactly the 10 journeys they break fail and the other 39 pass",
          set(failed) == set(BROKEN) and run.count(TestStatus.passed) == 39,
          f"failed={sorted(failed)} passed={run.count(TestStatus.passed)}")
    notes = {title: (t.classification, t.note or "") for title, t in failed.items()}
    check("every failure is a real_bug decided by a rule (no model asked)",
          all(cls == Classification.real_bug and note.startswith("rule ") for cls, note in notes.values()), str(notes))
    checkout = [n for title, (_, n) in notes.items() if BROKEN.get(title) == "checkout_500"]
    check("checkout_500: the failure cites the 500 answer (rule server_error)",
          len(checkout) == 5 and all(n.startswith("rule server_error:") and "500" in n for n in checkout), str(checkout))
    others = [n for title, (_, n) in notes.items() if BROKEN.get(title) != "checkout_500"]
    check("the other bugs: the failure cites the failed assertion (rule assertion)",
          len(others) == 5 and all(n.startswith("rule assertion:") for n in others), str(others))
    check("every failed journey keeps a screenshot and a trace as evidence", all(t.screenshots and t.trace for t in failed.values()))

    run = run_newman(COLLECTION.name, COLLECTION.read_text(encoding="utf-8"), base, run_id="fernway-newman-bugs", evidence_root=EVIDENCE)
    run = asyncio.run(classify_run(run))
    bad = {t.title: t for t in run.tests if t.status != TestStatus.passed}
    check("with the bugs on, the collection's matching requests fail and the other 25 pass",
          set(bad) == BROKEN_REQUESTS and run.count(TestStatus.passed) == 25, f"failed={sorted(bad)}")
    check("negative: the API checkout answers 500 and is a real_bug by rule server_error",
          (t := bad.get("Cart and checkout / Check out")) is not None and t.classification == Classification.real_bug
          and (t.note or "").startswith("rule server_error:"), str(t.note if t else None))
finally:
    proc.kill()

proc, base = start("cancel_stock")
try:
    run = run_playwright({"orders.spec.ts": specs()["orders.spec.ts"]}, base, run_id="fernway-cancel", evidence_root=EVIDENCE)
    check("cancel_stock: only the cancel journey fails", [t.title for t in run.tests if t.status != TestStatus.passed]
          == ["cancelling an order puts its items back in stock"], str([(t.title, t.status) for t in run.tests]))
finally:
    proc.kill()

# ---------- 7. the T-018 Demo Shop is unchanged ----------
r = subprocess.run(["git", "diff", "--stat", "87c6ae8", "--", "staging/shop", "staging/tests"], cwd=ROOT, capture_output=True, text=True)
check("the T-018 Demo Shop and its tests are as T-018 left them", r.returncode == 0 and not r.stdout.strip(), r.stdout + r.stderr)

shutil.rmtree(EVIDENCE, ignore_errors=True)
print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
