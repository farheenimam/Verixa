"""Demo Shop: the staging app the Test Agent runs Playwright and Newman tests against (T-018).

A small shop with server-rendered pages (home, login, products, cart, checkout) for browser navigation tests and a JSON
API for the Postman collection. State lives in memory, so a restart starts clean. Never deploy this to production.

Settings (environment):
  SHOP_COMMIT  commit the shop reports at /api/version (the deployment_pending check compares it to a PR's head).
  SHOP_BUGS    comma list of known bugs to switch on, so a runner can be checked against a real failure:
               cart_total (the total ignores quantities), checkout_500 (checkout fails with a server error).
Run: python -m uvicorn app:app --app-dir staging/shop --port 8030
"""
import html
import os
import secrets
from dataclasses import dataclass, field

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

FEATURES = ["login", "products", "cart", "checkout"]
PRODUCTS = {1: ("Notebook", 4.50), 2: ("Pen set", 2.25), 3: ("Backpack", 30.00)}
USERS = {"demo@shop.test": "shop-demo-pass"}  # a staging-only demo account, not a real secret


def bugs() -> set[str]:
    return {b.strip() for b in os.environ.get("SHOP_BUGS", "").split(",") if b.strip()}


@dataclass
class Session:
    email: str
    cart: dict[int, int] = field(default_factory=dict)
    orders: int = 0


sessions: dict[str, Session] = {}
app = FastAPI(title="Demo Shop", docs_url=None, redoc_url=None)


def total(cart: dict[int, int]) -> float:
    qty = (lambda q: 1) if "cart_total" in bugs() else (lambda q: q)
    return round(sum(PRODUCTS[p][1] * qty(q) for p, q in cart.items()), 2)


def session_of(request: Request) -> Session | None:
    auth = request.headers.get("authorization", "")
    token = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else request.cookies.get("sid", "")
    return sessions.get(token)


def login(email: str, password: str) -> str | None:
    if USERS.get(email.strip().lower()) != password:
        return None
    token = secrets.token_urlsafe(16)
    sessions[token] = Session(email.strip().lower())
    return token


def add(s: Session, product_id: int, quantity: int) -> None:
    s.cart[product_id] = s.cart.get(product_id, 0) + quantity


def checkout(s: Session) -> dict:
    if "checkout_500" in bugs():
        raise RuntimeError("payment service unreachable")
    s.orders += 1
    order = {"order_id": f"ORD-{s.orders:04d}", "total": total(s.cart)}
    s.cart.clear()
    return order


# ---------- pages ----------

def page(title: str, body: str, status: int = 200, user: Session | None = None) -> HTMLResponse:
    who = f'<span id="user">{html.escape(user.email)}</span> <a href="/logout">Log out</a>' if user else '<a href="/login">Log in</a>'
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title} | Demo Shop</title>
<style>body{{font-family:system-ui;margin:0}}nav{{display:flex;gap:16px;padding:12px 24px;background:#1f2937}}
nav a,nav span{{color:#fff}}main{{padding:24px}}.error{{color:#b42323}}li{{margin:8px 0}}</style></head>
<body><nav aria-label="Main"><a href="/">Home</a><a href="/products">Products</a><a href="/cart">Cart</a>{who}</nav>
<main><h1>{title}</h1>{body}</main></body></html>""", status_code=status)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return page("Demo Shop", "<p>Stationery for the staging tests.</p><a href=\"/products\">Browse products</a>", user=session_of(request))


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return page("Log in", LOGIN_FORM.format(error=""), user=session_of(request))


LOGIN_FORM = """{error}<form method="post" action="/login"><label>Email <input name="email" type="email" required></label>
<label>Password <input name="password" type="password" required></label><button type="submit">Log in</button></form>"""


@app.post("/login")
def login_submit(email: str = Form(""), password: str = Form("")):
    token = login(email, password)
    if not token:
        return page("Log in", LOGIN_FORM.format(error='<p class="error" role="alert">Wrong email or password</p>'), 401)
    response = RedirectResponse("/products", status_code=303)
    response.set_cookie("sid", token, httponly=True, samesite="lax")
    return response


@app.get("/logout")
def logout(request: Request):
    sessions.pop(request.cookies.get("sid", ""), None)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("sid")
    return response


@app.get("/products", response_class=HTMLResponse)
def products_page(request: Request):
    items = "".join(
        f'<li><span class="name">{name}</span> ${price:.2f} <form method="post" action="/cart/add" style="display:inline">'
        f'<input type="hidden" name="product_id" value="{pid}"><button aria-label="Add {name} to cart">Add to cart</button></form></li>'
        for pid, (name, price) in PRODUCTS.items())
    return page("Products", f"<ul>{items}</ul>", user=session_of(request))


@app.post("/cart/add")
def cart_add(request: Request, product_id: int = Form(...)):
    s = session_of(request)
    if not s:
        return RedirectResponse("/login", status_code=303)
    if product_id in PRODUCTS:
        add(s, product_id, 1)
    return RedirectResponse("/cart", status_code=303)


@app.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request):
    s = session_of(request)
    if not s:
        return RedirectResponse("/login", status_code=303)
    if not s.cart:
        return page("Cart", '<p id="empty">Your cart is empty</p>', user=s)
    rows = "".join(f'<li>{PRODUCTS[p][0]} × <span class="qty">{q}</span></li>' for p, q in s.cart.items())
    return page("Cart", f'<ul>{rows}</ul><p id="total">Total: ${total(s.cart):.2f}</p>'
                        '<form method="post" action="/checkout"><button>Checkout</button></form>', user=s)


@app.post("/checkout")
def checkout_page(request: Request):
    s = session_of(request)
    if not s:
        return RedirectResponse("/login", status_code=303)
    if not s.cart:
        return RedirectResponse("/cart", status_code=303)
    order = checkout(s)
    return page("Order placed", f'<p>Order <strong id="order">{order["order_id"]}</strong> for ${order["total"]:.2f}.</p>', user=s)


# ---------- API (the Postman collection) ----------

@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/version")
def version():
    return {"app": "demo-shop", "environment": "staging", "commit": os.environ.get("SHOP_COMMIT", "local"), "features": FEATURES}


async def json_body(request: Request) -> dict | None:
    """The request's JSON object, or None: a bad body is the client's mistake (400), never a 500 that looks like a bug."""
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


@app.post("/api/login")
async def api_login(request: Request):
    body = await json_body(request)
    if body is None:
        return JSONResponse({"error": "Send a JSON object"}, 400)
    token = login(str(body.get("email", "")), str(body.get("password", "")))
    if not token:
        return JSONResponse({"error": "Wrong email or password"}, 401)
    return {"token": token}


@app.get("/api/products")
def api_products():
    return [{"id": pid, "name": name, "price": price} for pid, (name, price) in PRODUCTS.items()]


def cart_json(s: Session) -> dict:
    return {"items": [{"product_id": p, "quantity": q} for p, q in s.cart.items()], "total": total(s.cart)}


@app.get("/api/cart")
def api_cart(request: Request):
    s = session_of(request)
    return cart_json(s) if s else JSONResponse({"error": "Log in first"}, 401)


@app.post("/api/cart")
async def api_cart_add(request: Request):
    s = session_of(request)
    if not s:
        return JSONResponse({"error": "Log in first"}, 401)
    body = await json_body(request)
    if body is None:
        return JSONResponse({"error": "Send a JSON object"}, 400)
    pid, qty = body.get("product_id"), body.get("quantity", 1)
    if type(pid) is not int or pid not in PRODUCTS:  # type(): true is not product 1
        return JSONResponse({"error": "No such product"}, 404)
    if type(qty) is not int or not 1 <= qty <= 99:
        return JSONResponse({"error": "Quantity must be 1 to 99"}, 422)
    add(s, pid, qty)
    return cart_json(s)


@app.post("/api/checkout")
def api_checkout(request: Request):
    s = session_of(request)
    if not s:
        return JSONResponse({"error": "Log in first"}, 401)
    if not s.cart:
        return JSONResponse({"error": "Cart is empty"}, 400)
    return checkout(s)
