"""Fernway: a startup-style staging store for Verixa's Test Agent (T-087). The T-018 Demo Shop stays the runners' fixture.

Pages: landing (pricing, FAQ, newsletter), sign up, log in, shop (search, category, sort, pages), product pages with
reviews, cart with coupons, a 3-step checkout (address and shipping, review, confirmation), account with orders and plan.
API under /api for the Postman collection. Staging only, in memory. Settings: SHOP_COMMIT (reported at /api/version for
the deployment_pending check) and SHOP_BUGS (store.py lists the known bugs).
Run: python -m uvicorn app:app --app-dir staging/startup --port 8040
"""
import os

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import store
from store import CATEGORIES, COUPONS, PLANS, PRODUCTS, SHIPPING, Account
from ui import e, message, money, page, product_card

app = FastAPI(title="Fernway", docs_url=None, redoc_url=None)
COOKIE = "fw"
PER_PAGE = 6
NOTES = {"added": "Added to your cart", "coupon": "Coupon applied", "review": "Thanks for your review",
         "plan": "Your plan is updated", "joined": "Welcome to Fernway", "removed": "Removed from your cart"}
SORTS = {"featured": "Featured", "price_asc": "Price: low to high", "price_desc": "Price: high to low", "rating": "Top rated",
         "name": "Name"}


def account(request: Request) -> Account | None:
    auth = request.headers.get("authorization", "")
    return store.account_of(auth[7:].strip() if auth.startswith("Bearer ") else request.cookies.get(COOKIE, ""))


def go(url: str, token: str | None = None) -> RedirectResponse:
    r = RedirectResponse(url, status_code=303)
    if token:
        r.set_cookie(COOKIE, token, httponly=True, samesite="lax")
    return r


def need_login(path: str) -> RedirectResponse:
    return go(f"/login?next={path}")


def safe_next(url: str) -> str:
    return url if url.startswith("/") and not url.startswith("//") else "/shop"


# ---------- landing, pricing ----------

@app.get("/", response_class=HTMLResponse)
def landing(request: Request, joined: str = ""):
    acc = account(request)
    featured = "".join(product_card(p) for p in PRODUCTS.values() if p.badge)
    faq = "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in [
        ("How fast is shipping?", "Standard shipping takes 3 to 5 days and is free from $75. Express takes 1 to 2 days."),
        ("Can I return something?", "Yes, within 30 days, unused and in its box."),
        ("What does Pro add?", "Free express shipping, early access to new gear and 10% off every order.")])
    note = message("You're on the list. Watch your inbox." if joined == "1" else None, ok=True) + message(
        "Enter a valid email address" if joined == "0" else None)
    return page("Fernway", f"""<div class="hero"><h1>Gear for a calmer, sharper workday</h1>
<p>Desk, light, sound and carry essentials, chosen by people who work from anywhere.</p>
<div class="row"><a class="btn light" href="/shop">Shop the collection</a><a class="btn ghost" style="color:#fff" href="/pricing">See plans</a></div></div>
<section aria-labelledby="cats"><h2 id="cats">Shop by category</h2><div class="row">{"".join(
        f'<a class="btn ghost" href="/shop?category={k}">{v}</a>' for k, v in CATEGORIES.items())}</div></section>
<section aria-labelledby="feat"><h2 id="feat">Featured</h2><div class="grid">{featured}</div></section>
<section aria-labelledby="love"><h2 id="love">Loved by remote teams</h2><div class="grid">
<blockquote class="card">"Our whole team switched to the Halo lamp. Calls look better." <p class="muted">Sara, design lead</p></blockquote>
<blockquote class="card">"Arrived in two days and the desk mat is perfect." <p class="muted">Bilal, founder</p></blockquote>
<blockquote class="card">"The headphones are the best thing I bought this year." <p class="muted">Hamza, developer</p></blockquote></div></section>
<section aria-labelledby="faq"><h2 id="faq">Questions</h2>{faq}</section>
<section aria-labelledby="news" class="card"><h2 id="news">Get new gear first</h2>{note}
<form method="post" action="/newsletter" class="row"><label>Email <input name="email" type="email" required></label>
<button class="btn">Join the newsletter</button></form></section>""", acc, heading=False)


@app.post("/newsletter")
def newsletter(email: str = Form("")):
    if not store.EMAIL.fullmatch(email.strip()):
        return go("/?joined=0#news")
    store.NEWSLETTER.add(email.strip().lower())
    return go("/?joined=1#news")


@app.get("/pricing", response_class=HTMLResponse)
def pricing(request: Request, note: str = ""):
    acc = account(request)
    perks = {"free": "Standard shipping, 30 day returns", "pro": "Free express shipping, early access, 10% off",
             "team": "Everything in Pro for up to 10 people, one invoice"}
    cards = "".join(
        f'<article class="card" aria-label="{name} plan"><h2>{name}</h2><p class="price">{money(price)} / month</p>'
        f'<p class="muted">{perks[key]}</p>' + (
            '<p class="notice">Your current plan</p>' if acc and acc.plan == key else
            f'<form method="post" action="/subscribe"><input type="hidden" name="plan" value="{key}">'
            f'<button class="btn">Choose {name}</button></form>') + "</article>"
        for key, (name, price) in PLANS.items())
    return page("Pricing", message(NOTES.get(note), ok=True) + f'<div class="grid">{cards}</div>', acc)


@app.post("/subscribe")
def subscribe(request: Request, plan: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/pricing")
    if plan in PLANS:
        acc.plan = plan
    return go("/account?note=plan")


# ---------- accounts ----------

SIGNUP = """{msg}<form method="post" action="/signup" class="stack card"><label>Full name <input name="name" value="{name}" required></label>
<label>Email <input name="email" type="email" value="{email}" required></label>
<label>Password <input name="password" type="password" required></label>
<p class="muted">At least 8 characters with a number.</p><button class="btn">Create account</button></form>
<p>Already have an account? <a href="/login">Log in</a></p>"""
LOGIN = """{msg}<form method="post" action="/login" class="stack card"><input type="hidden" name="next" value="{next}">
<label>Email <input name="email" type="email" required></label><label>Password <input name="password" type="password" required></label>
<button class="btn">Log in</button></form><p>New here? <a href="/signup">Create an account</a></p>"""


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return page("Create your account", SIGNUP.format(msg="", name="", email=""), account(request))


@app.post("/signup")
def signup_submit(name: str = Form(""), email: str = Form(""), password: str = Form("")):
    problem = store.signup_problem(name, email, password)
    if problem:
        return page("Create your account", SIGNUP.format(msg=message(problem), name=e(name), email=e(email)), status=422)
    return go("/shop?note=joined", store.signup(name, email, password))


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/shop"):
    return page("Log in", LOGIN.format(msg="", next=e(safe_next(next))), account(request))


@app.post("/login")
def login_submit(email: str = Form(""), password: str = Form(""), next: str = Form("/shop")):
    token = store.login(email, password)
    if not token:
        return page("Log in", LOGIN.format(msg=message("Wrong email or password"), next=e(safe_next(next))), status=401)
    return go(safe_next(next), token)


@app.get("/logout")
def logout(request: Request):
    store.TOKENS.pop(request.cookies.get(COOKIE, ""), None)
    r = go("/")
    r.delete_cookie(COOKIE)
    return r


@app.get("/account", response_class=HTMLResponse)
def account_page(request: Request, note: str = ""):
    acc = account(request)
    if not acc:
        return need_login("/account")
    rows = "".join(f'<tr><td><a href="/orders/{o["id"]}">{o["id"]}</a></td><td>{o["status"]}</td><td>{len(o["items"])}</td>'
                   f'<td>{money(o["total"])}</td></tr>' for o in acc.orders)
    orders = (f'<table aria-label="Orders"><thead><tr><th>Order</th><th>Status</th><th>Items</th><th>Total</th></tr></thead>'
              f'<tbody>{rows}</tbody></table>' if acc.orders else '<p id="no-orders" class="muted">No orders yet</p>')
    return page("Your account", message(NOTES.get(note), ok=True) + f"""<div class="grid">
<div class="card"><h2>Profile</h2><p id="profile-name">{e(acc.name)}</p><p class="muted">{e(acc.email)}</p></div>
<div class="card"><h2>Plan</h2><p id="plan">{PLANS[acc.plan][0]}</p><a href="/pricing">Change plan</a></div></div>
<section><h2>Orders</h2>{orders}</section>""", acc)


@app.get("/orders/{order_id}", response_class=HTMLResponse)
def order_page(request: Request, order_id: str):
    acc = account(request)
    if not acc:
        return need_login(f"/orders/{order_id}")
    o = next((o for o in acc.orders if o["id"] == order_id), None)
    if not o:
        return page("Order not found", '<p>We could not find that order on your account.</p>', acc, 404)
    items = "".join(f'<tr><td>{e(i["name"])}</td><td>{i["quantity"]}</td><td>{money(i["line_total"])}</td></tr>' for i in o["items"])
    return page(f"Order {o['id']}", f"""<p class="notice" role="status">Thank you! Your order is {o["status"].lower()}.</p>
<table aria-label="Items"><tbody>{items}</tbody></table>{summary(o)}
<p class="muted">Shipping to {e(o["address"]["full_name"])}, {e(o["address"]["line1"])}, {e(o["address"]["city"])}</p>
<a href="/account">All orders</a>""", acc)


# ---------- shop ----------

@app.get("/shop", response_class=HTMLResponse)
def shop(request: Request, q: str = "", category: str = "", sort: str = "featured", page_no: int = 1, note: str = ""):
    acc = account(request)
    found = store.search(q, category if category in CATEGORIES else "", sort)
    items, page_no, pages = store.paginate(found, page_no, PER_PAGE)
    query = f"q={e(q)}&category={e(category)}&sort={e(sort)}"
    nav = "".join(f'<a href="/shop?{query}&page_no={n}"{" aria-current=page" if n == page_no else ""}>{n}</a> '
                  for n in range(1, pages + 1))
    cats = '<option value="">All categories</option>' + "".join(
        f'<option value="{k}"{" selected" if k == category else ""}>{v}</option>' for k, v in CATEGORIES.items())
    sorts = "".join(f'<option value="{k}"{" selected" if k == sort else ""}>{v}</option>' for k, v in SORTS.items())
    grid = (f'<div class="grid">{"".join(product_card(p) for p in items)}</div>' if items
            else f'<p id="no-results">No products match "{e(q)}"</p>')
    return page("Shop", message(NOTES.get(note), ok=True) + f"""<form method="get" action="/shop" class="row card" role="search">
<label>Search <input name="q" type="search" value="{e(q)}"></label><label>Category <select name="category">{cats}</select></label>
<label>Sort by <select name="sort">{sorts}</select></label><button class="btn">Apply</button></form>
<p class="muted" id="result-count">{len(found)} products</p>{grid}<nav aria-label="Pages" class="row">{nav}</nav>""", acc)


@app.get("/shop/{slug}", response_class=HTMLResponse)
def product_page(request: Request, slug: str, note: str = "", error: str = ""):
    acc = account(request)
    p = PRODUCTS.get(slug)
    if not p:
        return page("Product not found", '<p>That product does not exist. <a href="/shop">Back to the shop</a></p>', acc, 404)
    reviews = "".join(f'<li class="card review"><strong>{e(r["name"])}</strong> · {"★" * r["rating"]}<p>{e(r["text"])}</p></li>'
                      for r in store.REVIEWS.get(slug, [])) or '<li class="muted">No reviews yet</li>'
    buy = ('<p class="error">Sold out</p>' if p.stock == 0 else
           f'<form method="post" action="/cart/add" class="row"><input type="hidden" name="slug" value="{p.slug}">'
           f'<label>Quantity <input name="quantity" type="number" min="1" max="99" value="1"></label>'
           f'<button class="btn">Add to cart</button></form>')
    review_form = (f'<form method="post" action="/shop/{p.slug}/reviews" class="stack"><label>Rating <select name="rating">'
                   + "".join(f'<option value="{n}">{n}</option>' for n in range(5, 0, -1)) +
                   '</select></label><label>Your review <textarea name="text" required></textarea></label>'
                   '<button class="btn">Post review</button></form>') if acc else '<p><a href="/login">Log in</a> to write a review.</p>'
    related = "".join(product_card(o) for o in PRODUCTS.values() if o.category == p.category and o.slug != slug)
    return page(p.name, message(NOTES.get(note), ok=True) + message(error) + f"""<div class="grid"><div class="card">
<p class="price" id="price">{money(p.price)}</p><p>{e(p.blurb)}</p><p class="muted">Rated <span id="rating">{store.average(slug)}</span>
· <span id="stock">{"Sold out" if p.stock == 0 else f"{p.stock} in stock"}</span></p>{buy}</div></div>
<section><h2>Reviews</h2><ul style="padding:0">{reviews}</ul>{review_form}</section>
<section><h2>You may also like</h2><div class="grid">{related}</div></section>""", acc)


@app.post("/shop/{slug}/reviews")
def post_review(request: Request, slug: str, rating: int = Form(0), text: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{slug}")
    if slug not in PRODUCTS:
        return go("/shop")
    problem = store.add_review(slug, acc.name, rating, text)
    return go(f"/shop/{slug}?error={problem}" if problem else f"/shop/{slug}?note=review")


# ---------- cart ----------

@app.post("/cart/add")
def cart_add(request: Request, slug: str = Form(""), quantity: int = Form(1)):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{slug}" if slug in PRODUCTS else "/shop")
    problem = store.set_quantity(acc, slug, quantity, add=True) if quantity > 0 else "Choose a quantity of at least 1"
    return go(f"/shop/{slug}?error={problem}" if problem else "/cart?note=added")


@app.post("/cart/update")
def cart_update(request: Request, slug: str = Form(""), quantity: int = Form(0)):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    problem = store.set_quantity(acc, slug, quantity)
    return go(f"/cart?error={problem}" if problem else ("/cart?note=removed" if quantity <= 0 else "/cart"))


@app.post("/cart/coupon")
def cart_coupon(request: Request, code: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    problem = store.apply_coupon(acc, code)
    return go(f"/cart?error={problem}" if problem else "/cart?note=coupon")


def summary(t: dict) -> str:
    rows = [("Subtotal", t["subtotal"], "subtotal")]
    if t.get("discount"):
        rows.append(("Discount", -t["discount"], "discount"))
    if "shipping" in t:
        rows += [("Shipping", t["shipping"], "shipping"), ("Tax", t["tax"], "tax")]
    body = "".join(f'<tr><td>{n}</td><td id="{i}">{money(v)}</td></tr>' for n, v, i in rows)
    total = t["total"] if "shipping" in t else round(t["subtotal"] - t.get("discount", 0), 2)
    return f'<table class="sum" aria-label="Summary">{body}<tr><th>Total</th><th id="total">{money(total)}</th></tr></table>'


@app.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request, note: str = "", error: str = ""):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    top = message(NOTES.get(note), ok=True) + message(error)
    if not acc.cart:
        return page("Your cart", top + '<p id="empty">Your cart is empty. <a href="/shop">Find something you like</a></p>', acc)
    rows = "".join(
        f'<tr data-slug="{s}"><td><a href="/shop/{s}">{e(PRODUCTS[s].name)}</a></td><td>{money(PRODUCTS[s].price)}</td><td>'
        f'<form method="post" action="/cart/update" class="row"><input type="hidden" name="slug" value="{s}">'
        f'<input name="quantity" type="number" min="0" max="99" value="{q}" aria-label="Quantity of {e(PRODUCTS[s].name)}">'
        f'<button class="btn ghost">Update</button></form></td><td>{money(PRODUCTS[s].price * q)}</td><td>'
        f'<form method="post" action="/cart/update"><input type="hidden" name="slug" value="{s}"><input type="hidden" name="quantity" value="0">'
        f'<button class="btn ghost" aria-label="Remove {e(PRODUCTS[s].name)}">Remove</button></form></td></tr>'
        for s, q in acc.cart.items())
    coupon = (f'<p>Coupon <strong id="coupon">{acc.coupon}</strong>: {COUPONS[acc.coupon]}</p>' if acc.coupon else
              '<form method="post" action="/cart/coupon" class="row"><label>Coupon code <input name="code"></label>'
              '<button class="btn ghost">Apply</button></form>')
    t = store.totals(acc)
    return page("Your cart", top + f"""<table aria-label="Cart"><thead><tr><th>Product</th><th>Price</th><th>Quantity</th>
<th>Line total</th><th></th></tr></thead><tbody>{rows}</tbody></table><div class="grid" style="margin-top:20px"><div>{coupon}</div>
<div class="card">{summary({"subtotal": t["subtotal"], "discount": t["discount"]})}
<p class="muted">Shipping and tax are added at checkout. Free standard shipping from $75.</p>
<a class="btn" href="/checkout">Checkout</a></div></div>""", acc)


# ---------- checkout: 1 address and shipping, 2 review, 3 confirmation (the order page) ----------

def steps(n: int) -> str:
    return '<ol class="steps">' + "".join(f'<li{" aria-current=step" if i == n else ""}>{i}. {s}</li>'
                                          for i, s in enumerate(["Shipping", "Review", "Done"], 1)) + "</ol>"


@app.get("/checkout", response_class=HTMLResponse)
def checkout_page(request: Request, error: str = ""):
    acc = account(request)
    if not acc:
        return need_login("/checkout")
    if not acc.cart:
        return go("/cart")
    a = acc.pending.get("address") or acc.address
    countries = "".join(f'<option value="{c}"{" selected" if a.get("country") == c else ""}>{n}</option>'
                        for c, n in (("AE", "United Arab Emirates"), ("PK", "Pakistan"), ("GB", "United Kingdom"), ("US", "United States")))
    methods = "".join(f'<label class="row" style="font-weight:500"><input type="radio" name="shipping" value="{k}"'
                      f'{" checked" if k == acc.pending.get("shipping", "standard") else ""}> {n}: '
                      f'{money(store.shipping_cost(acc, k))}</label>' for k, (n, _) in SHIPPING.items())
    return page("Checkout", steps(1) + message(error) + f"""<form method="post" action="/checkout" class="stack card">
<label>Full name <input name="full_name" value="{e(a.get("full_name", ""))}"></label>
<label>Address <input name="line1" value="{e(a.get("line1", ""))}"></label><label>City <input name="city" value="{e(a.get("city", ""))}"></label>
<label>Postal code <input name="postal_code" value="{e(a.get("postal_code", ""))}"></label>
<label>Country <select name="country">{countries}</select></label><fieldset><legend>Shipping</legend>{methods}</fieldset>
<button class="btn">Continue to review</button></form>""", acc)


@app.post("/checkout")
def checkout_submit(request: Request, full_name: str = Form(""), line1: str = Form(""), city: str = Form(""),
                    postal_code: str = Form(""), country: str = Form(""), shipping: str = Form("standard")):
    acc = account(request)
    if not acc:
        return need_login("/checkout")
    address = {"full_name": full_name, "line1": line1, "city": city, "postal_code": postal_code, "country": country}
    acc.pending = {"address": address, "shipping": shipping if shipping in SHIPPING else "standard"}
    problem = store.address_problem(address)
    return go(f"/checkout?error={problem}" if problem else "/checkout/review")


@app.get("/checkout/review", response_class=HTMLResponse)
def checkout_review(request: Request):
    acc = account(request)
    if not acc:
        return need_login("/checkout")
    if not acc.cart or not acc.pending or store.address_problem(acc.pending["address"]):
        return go("/checkout")
    a, method = acc.pending["address"], acc.pending["shipping"]
    items = "".join(f'<tr><td>{e(PRODUCTS[s].name)} × {q}</td><td>{money(PRODUCTS[s].price * q)}</td></tr>' for s, q in acc.cart.items())
    return page("Review your order", steps(2) + f"""<div class="grid"><div class="card"><h2>Items</h2><table>{items}</table>
<p>Ship to {e(a["full_name"])}, {e(a["line1"])}, {e(a["city"])} {e(a["postal_code"])}, {e(a["country"])}<br>{SHIPPING[method][0]}
<a href="/checkout">Change</a></p></div><div class="card">{summary(store.totals(acc, method))}
<form method="post" action="/checkout/place"><button class="btn">Place order</button></form></div></div>""", acc)


@app.post("/checkout/place")
def checkout_place(request: Request):
    acc = account(request)
    if not acc:
        return need_login("/checkout")
    if not acc.cart or not acc.pending:
        return go("/cart")
    order = store.place_order(acc, acc.pending["address"], acc.pending["shipping"])
    return go(f"/orders/{order['id']}")


# ---------- API (the Postman collection) ----------

async def body_of(request: Request) -> dict | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def err(text: str, status: int) -> JSONResponse:
    return JSONResponse({"error": text}, status)


def product_json(p) -> dict:
    return {"slug": p.slug, "name": p.name, "category": p.category, "price": p.price, "stock": p.stock,
            "rating": store.average(p.slug), "badge": p.badge or None}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/version")
def version():
    return {"app": "fernway", "environment": "staging", "commit": os.environ.get("SHOP_COMMIT", "local"),
            "features": ["auth", "catalog", "reviews", "cart", "coupons", "checkout", "orders", "plans", "newsletter"]}


@app.get("/api/categories")
def api_categories():
    return [{"id": k, "name": v, "products": sum(p.category == k for p in PRODUCTS.values())} for k, v in CATEGORIES.items()]


@app.get("/api/products")
def api_products(q: str = "", category: str = "", sort: str = "featured", page: int = 1, per_page: int = 6):
    if category and category not in CATEGORIES:
        return err("No such category", 404)
    if sort not in SORTS or not 1 <= per_page <= 50:
        return err("sort must be one of " + ", ".join(SORTS) + "; per_page 1 to 50", 422)
    found = store.search(q, category, sort)
    items, page, pages = store.paginate(found, page, per_page)
    return {"items": [product_json(p) for p in items], "page": page, "pages": pages, "total": len(found)}


@app.get("/api/products/{slug}")
def api_product(slug: str):
    p = PRODUCTS.get(slug)
    return {**product_json(p), "description": p.blurb, "reviews": store.REVIEWS.get(slug, [])} if p else err("No such product", 404)


@app.post("/api/auth/signup")
async def api_signup(request: Request):
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    name, email, password = (str(b.get(k, "")) for k in ("name", "email", "password"))
    problem = store.signup_problem(name, email, password)
    if problem:
        return err(problem, 409 if "already exists" in problem else 422)
    return JSONResponse({"token": store.signup(name, email, password)}, 201)


@app.post("/api/auth/login")
async def api_login(request: Request):
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    token = store.login(str(b.get("email", "")), str(b.get("password", "")))
    return {"token": token} if token else err("Wrong email or password", 401)


@app.get("/api/me")
def api_me(request: Request):
    acc = account(request)
    return {"name": acc.name, "email": acc.email, "plan": acc.plan, "orders": len(acc.orders)} if acc else err("Log in first", 401)


@app.get("/api/cart")
def api_cart(request: Request):
    acc = account(request)
    return store.cart_json(acc) if acc else err("Log in first", 401)


async def cart_change(request: Request, slug: str | None, add: bool):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    slug = slug or b.get("slug")
    qty = b.get("quantity", 1)
    if not isinstance(slug, str) or slug not in PRODUCTS:
        return err("No such product", 404)
    if type(qty) is not int or qty < (1 if add else 0):  # type(): true is not 1
        return err("quantity must be a whole number" + (" of at least 1" if add else ""), 422)
    problem = store.set_quantity(acc, slug, qty, add=add)
    return err(problem, 409) if problem else store.cart_json(acc)


@app.post("/api/cart/items")
async def api_cart_add(request: Request):
    return await cart_change(request, None, add=True)


@app.patch("/api/cart/items/{slug}")
async def api_cart_set(request: Request, slug: str):
    return await cart_change(request, slug, add=False)


@app.delete("/api/cart/items/{slug}")
def api_cart_remove(request: Request, slug: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    if slug not in acc.cart:
        return err("That product is not in your cart", 404)
    acc.cart.pop(slug)
    return store.cart_json(acc)


@app.post("/api/cart/coupon")
async def api_coupon(request: Request):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    problem = store.apply_coupon(acc, str(b.get("code", "")))
    if problem:
        return err(problem, 404 if "not valid" in problem else 422)
    return store.cart_json(acc)


@app.post("/api/checkout")
async def api_checkout(request: Request):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    if not acc.cart:
        return err("Your cart is empty", 400)
    address = b.get("address") if isinstance(b.get("address"), dict) else {}
    method = b.get("shipping", "standard")
    problem = store.address_problem(address) or (None if method in SHIPPING else "shipping must be standard or express")
    if problem:
        return err(problem, 422)
    return JSONResponse(store.place_order(acc, address, method), 201)


@app.get("/api/orders")
def api_orders(request: Request):
    acc = account(request)
    return [{"id": o["id"], "status": o["status"], "total": o["total"]} for o in acc.orders] if acc else err("Log in first", 401)


@app.get("/api/orders/{order_id}")
def api_order(request: Request, order_id: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    o = next((o for o in acc.orders if o["id"] == order_id), None)  # another account's order is not found, never shown
    return o or err("No such order", 404)


@app.post("/api/subscribe")
async def api_subscribe(request: Request):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    b = await body_of(request)
    if b is None or b.get("plan") not in PLANS:
        return err("plan must be one of " + ", ".join(PLANS), 422)
    acc.plan = b["plan"]
    return {"plan": acc.plan}


@app.post("/api/newsletter")
async def api_newsletter(request: Request):
    b = await body_of(request)
    email = str((b or {}).get("email", "")).strip().lower()
    if not store.EMAIL.fullmatch(email):
        return err("Enter a valid email address", 422)
    store.NEWSLETTER.add(email)
    return JSONResponse({"subscribed": email}, 201)
