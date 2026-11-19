"""T-018 Demo staging app and test repo (Demo Shop, run locally: Farheen's choice, 2026-11-19).

Asserts:
  1. The shop starts, says it is staging, and serves every page a navigation test needs (home, login, products, cart, checkout) and its API:
     health, the deployed commit at /api/version, login, products, cart, checkout.
     Negatives: a wrong password is 401, the cart without logging in is 401 (pages redirect to login), an unknown
     product is 404 (also true sent as a product), a bad quantity 422, a body that is not a JSON object 400 (never a 500
     that would look like a bug), checking out an empty cart 400.
  2. The test repo content is accepted by Verixa's own Test Library checks (backend/validators.py): both Playwright
     specs (TypeScript, 7 tests) and the Postman collection (8 requests, every one with a test script).
  3. Every request in the collection, run in order against the shop with its variables, answers with the status its
     own test script expects (Newman itself arrives with T-042).
  4. The Playwright specs all pass against the clean shop.
  5. Negative: with the known bugs switched on (SHOP_BUGS=cart_total,checkout_500) exactly the cart total and the
     checkout tests fail and the other 5 pass, and the API checkout answers 500. So the suite catches real bugs, which the runners need.
"""
import json, os, re, shutil, socket, subprocess, sys, time

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend.validators import validate_collection, validate_spec  # noqa: E402

STAGING = os.path.join(ROOT, "staging")
E2E = os.path.join(ROOT, "tests", "e2e")  # its node_modules holds @playwright/test
REPORT = os.path.join(STAGING, "tests", "test-results", "verify-report.json")  # test-results/ is gitignored
py = next((os.path.join(ROOT, p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if os.path.exists(os.path.join(ROOT, p))), sys.executable)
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
    env = {**os.environ, "SHOP_COMMIT": "abc1234", "SHOP_BUGS": bugs}
    proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", os.path.join(STAGING, "shop"), "--port", str(port)],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit("FAIL the demo shop did not start")


def playwright(base: str) -> tuple[int, int, str]:
    env = {**os.environ, "STAGING_BASE_URL": base, "NODE_PATH": os.path.join(E2E, "node_modules"), "PLAYWRIGHT_JSON_OUTPUT_NAME": REPORT}
    r = subprocess.run([shutil.which("npx"), "playwright", "test", "-c", os.path.join(STAGING, "tests"), "--reporter=line,json"],
                       cwd=E2E, env=env, capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    num = lambda word: int(m.group(1)) if (m := re.search(rf"(\d+) {word}", out)) else 0  # noqa: E731
    return num("passed"), num("failed"), out


def failed_titles() -> list[str]:  # from Playwright's JSON report of the last run
    report = json.load(open(REPORT, encoding="utf-8"))
    walk = lambda s: [sp for sp in s.get("specs", [])] + [x for c in s.get("suites", []) for x in walk(c)]  # noqa: E731
    return [sp["title"] for suite in report["suites"] for sp in walk(suite) if not sp["ok"]]


# ---------- 1. the shop ----------
proc, base = start()
try:
    c = httpx.Client(base_url=base, timeout=10)
    v = c.get("/api/version").json()
    check("shop is up and reports the deployed commit and features at /api/version",
          v.get("environment") == "staging" and v.get("commit") == "abc1234" and v.get("features") == ["login", "products", "cart", "checkout"], str(v))
    heads = {path: re.search(r"<h1>(.*?)</h1>", c.get(path).text) for path in ("/", "/login", "/products")}
    check("pages render: home, login, products",
          [h.group(1) if h else None for h in heads.values()] == ["Demo Shop", "Log in", "Products"], str(heads))
    r = c.get("/cart", follow_redirects=False)
    check("negative: the cart page sends a signed out visitor to login", r.status_code == 303 and r.headers["location"] == "/login")

    check("negative: API login with a wrong password is 401",
          c.post("/api/login", json={"email": "demo@shop.test", "password": "wrong"}).status_code == 401)
    check("negative: the API cart without a token is 401", c.get("/api/cart").status_code == 401)
    token = c.post("/api/login", json={"email": "demo@shop.test", "password": "shop-demo-pass"}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    check("negative: checking out an empty cart is 400", c.post("/api/checkout", headers=auth).status_code == 400)
    check("negative: an unknown product is 404", c.post("/api/cart", headers=auth, json={"product_id": 999}).status_code == 404)
    check("negative: true sent as a product is 404, not product 1",
          c.post("/api/cart", headers=auth, json={"product_id": True}).status_code == 404)
    check("negative: a body that is not a JSON object is 400, not 500",
          [c.post("/api/cart", headers=auth, content=b).status_code for b in (b"not json", b"[1]")] == [400, 400]
          and c.post("/api/login", content=b"[]").status_code == 400)
    check("negative: a quantity of 0 is 422", c.post("/api/cart", headers=auth, json={"product_id": 1, "quantity": 0}).status_code == 422)
    cart = c.post("/api/cart", headers=auth, json={"product_id": 1, "quantity": 2}).json()
    check("API cart counts quantities (2 notebooks = 9.00)", cart.get("total") == 9.0, str(cart))
    order = c.post("/api/checkout", headers=auth).json()
    check("API checkout places an order and empties the cart",
          re.fullmatch(r"ORD-\d{4}", str(order.get("order_id"))) is not None and c.get("/api/cart", headers=auth).json()["items"] == [],
          str(order))

    # browser flow with a cookie, as a page test would do it
    b = httpx.Client(base_url=base, timeout=10)
    b.post("/login", data={"email": "demo@shop.test", "password": "shop-demo-pass"})
    b.post("/cart/add", data={"product_id": "3"})
    done = b.post("/checkout")
    check("pages: log in, add to cart and check out by form", "Order placed" in done.text and 'id="order"' in done.text)

    # ---------- 2. Test Library checks ----------
    specs_dir = os.path.join(STAGING, "tests", "playwright")
    tests = 0
    for name in sorted(os.listdir(specs_dir)):
        res = validate_spec(name, open(os.path.join(specs_dir, name), encoding="utf-8").read())
        check(f"Test Library accepts {name}", not res["errors"] and not res["warnings"], str(res["errors"] + res["warnings"]))
        tests += len(res["tests"])
    check("the specs hold 7 tests", tests == 7, str(tests))
    col_path = os.path.join(STAGING, "tests", "postman", "demo-shop.postman_collection.json")
    col_text = open(col_path, encoding="utf-8").read()
    res = validate_collection("demo-shop.postman_collection.json", col_text)
    check("Test Library accepts the Postman collection: 8 requests, each with a test script",
          not res["errors"] and len(res["requests"]) == 8 and all(r["has_tests"] for r in res["requests"]), str(res.get("errors")))

    # ---------- 3. run the collection's requests ----------
    col = json.loads(col_text)
    variables = {v["key"]: v["value"] for v in col["variable"]} | {"baseUrl": base}
    sub = lambda s: re.sub(r"\{\{(\w+)\}\}", lambda m: str(variables.get(m.group(1), "")), s)  # noqa: E731
    wrong = []
    for item in (i for folder in col["item"] for i in folder["item"]):
        req, script = item["request"], " ".join(item["event"][0]["script"]["exec"])
        want = int(re.search(r"status (\d+)", script).group(1))
        headers = {h["key"]: sub(h["value"]) for h in req.get("header", [])}
        body = sub(req["body"]["raw"]).encode() if "body" in req else None
        r = httpx.request(req["method"], sub(req["url"]), headers=headers, content=body, timeout=10)
        if "token" in script:
            variables["token"] = r.json().get("token", "")
        if r.status_code != want:
            wrong.append(f'{item["name"]}: {r.status_code} != {want}')
    check("every collection request answers with the status its test expects", not wrong, "; ".join(wrong))

    # ---------- 4. Playwright, clean shop ----------
    passed, failed, out = playwright(base)
    check("Playwright: all 7 navigation and checkout tests pass on the clean shop", passed == 7 and failed == 0, out[-600:])
finally:
    proc.kill()

# ---------- 5. negative: known bugs are caught ----------
proc, base = start("cart_total,checkout_500")
try:
    c = httpx.Client(base_url=base, timeout=10)
    token = c.post("/api/login", json={"email": "demo@shop.test", "password": "shop-demo-pass"}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    c.post("/api/cart", headers=auth, json={"product_id": 1, "quantity": 2})
    check("negative: checkout_500 makes the API checkout answer 500", c.post("/api/checkout", headers=auth).status_code == 500)
    passed, failed, out = playwright(base)
    caught = failed_titles()
    check("negative: with the bugs on, the cart total and checkout tests fail and the other 5 pass",
          failed == 2 and passed == 5 and any("cart total" in t for t in caught) and any("checkout places" in t for t in caught),
          f"passed={passed} failed={failed} {caught}")
finally:
    proc.kill()

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
