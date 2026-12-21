"""Fernway: a startup-style staging store for Verixa's Test Agent (T-087). The T-018 Demo Shop stays the runners' fixture.

Pages: landing (pricing, FAQ, newsletter), sign up, log in, shop (search, category, sort, pages), product pages with
options and reviews, cart with coupons and saved items, a 3-step checkout (address and shipping, review, confirmation),
account with orders (cancel, buy again), profile, password and plan, and a help page.
API under /api for the Postman collection. Staging only, in memory. Settings: SHOP_COMMIT (reported at /api/version for
the deployment_pending check) and SHOP_BUGS (store.py lists the known bugs).
Run: python -m uvicorn app:app --app-dir staging/startup --port 8040
"""
import math
import os
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import store
from store import CATEGORIES, COUPONS, PLANS, PRODUCTS, SHIPPING, TOPICS, Account, line
from ui import ART, e, features, gallery, message, money, page, picker_css, picture, product_card, stars

app = FastAPI(title="Fernway", docs_url=None, redoc_url=None)
COOKIE = "fw"
PER_PAGE = 6
NOTES = {"added": "Added to your cart", "coupon": "Coupon applied", "review": "Thanks for your review",
         "plan": "Your plan is updated", "joined": "Welcome to Fernway", "removed": "Removed from your cart",
         "saved": "Saved for later", "moved": "Moved to your cart", "nocoupon": "Coupon removed", "again": "Your items are back in the cart",
         "set": "The desk set is in your cart", "asked": "Your question is posted", "alert": "We will email you when it is back", "profile": "Your name is updated", "password": "Your password is changed"}
SORTS = {"featured": "Featured", "price_asc": "Price: low to high", "price_desc": "Price: high to low", "rating": "Top rated",
         "name": "Name"}
REVIEW_SORTS = {"new": "Newest", "high": "Highest rated", "low": "Lowest rated"}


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
    tiles = "".join(f'<a class="tile" href="/shop?category={k}">{picture(next(p for p in PRODUCTS.values() if p.category == k))}<span>{v}</span></a>'
                    for k, v in CATEGORIES.items())
    return page("Fernway", f"""<div class="hero"><div><h1>Gear for a calmer, sharper workday</h1>
<p>Desk, light, sound and carry essentials, chosen by people who work from anywhere.</p>
<div class="row"><a class="btn light" href="/shop">Shop the collection</a><a class="btn clear" href="/pricing">See plans</a></div></div>
<svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice" style="--tone:#6f8463" aria-hidden="true">{ART["felt-desk-mat"]}</svg></div>
<section aria-labelledby="cats"><h2 id="cats">Shop by category</h2><div class="tiles">{tiles}</div></section>
<section aria-labelledby="feat"><h2 id="feat">Featured</h2><div class="grid">{featured}</div></section>
<section aria-labelledby="love"><h2 id="love">Loved by remote teams</h2><div class="grid three">
<blockquote class="card">"Our whole team switched to the Halo lamp. Calls look better."<footer>Sara, design lead</footer></blockquote>
<blockquote class="card">"Arrived in two days and the desk mat is perfect."<footer>Bilal, founder</footer></blockquote>
<blockquote class="card">"The headphones are the best thing I bought this year."<footer>Hamza, developer</footer></blockquote></div></section>
<section aria-labelledby="faq"><h2 id="faq">Questions</h2>{faq}</section>
<section aria-labelledby="news" class="card"><h2 id="news">Get new gear first</h2>{note}
<form method="post" action="/newsletter" class="row end"><label>Email <input name="email" type="email" required></label>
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
    return page("Pricing", message(NOTES.get(note), ok=True) + f'<div class="grid three">{cards}</div>', acc)


@app.post("/subscribe")
def subscribe(request: Request, plan: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/pricing")
    if plan in PLANS:
        acc.plan = plan
    return go("/account?note=plan")


# ---------- accounts ----------

SIGNUP = """{msg}<form method="post" action="/signup" class="stack card narrow"><label>Full name <input name="name" value="{name}" required></label>
<label>Email <input name="email" type="email" value="{email}" required></label>
<label>Password <input name="password" type="password" required></label>
<p class="muted">At least 8 characters with a number.</p><button class="btn">Create account</button></form>
<p>Already have an account? <a href="/login">Log in</a></p>"""
LOGIN = """{msg}<form method="post" action="/login" class="stack card narrow"><input type="hidden" name="next" value="{next}">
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
def account_page(request: Request, note: str = "", error: str = ""):
    acc = account(request)
    if not acc:
        return need_login("/account")
    rows = "".join(f'<tr><td><a href="/orders/{o["id"]}">{o["id"]}</a></td><td>{o["status"]}</td><td>{len(o["items"])}</td>'
                   f'<td>{money(o["total"])}</td></tr>' for o in acc.orders)
    orders = (f'<table aria-label="Orders"><thead><tr><th>Order</th><th>Status</th><th>Items</th><th>Total</th></tr></thead>'
              f'<tbody>{rows}</tbody></table>' if acc.orders else '<p id="no-orders" class="muted">No orders yet</p>')
    return page("Your account", message(NOTES.get(note), ok=True) + message(error) + f"""<div class="grid three">
<div class="card"><h2>Profile</h2><p id="profile-name">{e(acc.name)}</p><p class="muted">{e(acc.email)}</p>
<form method="post" action="/account/profile" class="stack"><label>Display name <input name="name" value="{e(acc.name)}" required></label>
<button class="btn ghost">Save name</button></form></div>
<div class="card"><h2>Password</h2><form method="post" action="/account/password" class="stack">
<label>Current password <input name="current" type="password" autocomplete="current-password" required></label>
<label>New password <input name="new" type="password" autocomplete="new-password" required></label>
<button class="btn ghost">Change password</button></form></div>
<div class="card"><h2>Plan</h2><p id="plan">{PLANS[acc.plan][0]}</p><a href="/pricing">Change plan</a></div></div>
<section><h2>Orders</h2><div class="card wide-table">{orders}</div></section>""", acc)


@app.post("/account/profile")
def account_profile(request: Request, name: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/account")
    problem = store.rename(acc, name)
    return go(f"/account?error={problem}" if problem else "/account?note=profile")


@app.post("/account/password")
def account_password(request: Request, current: str = Form(""), new: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/account")
    problem = store.change_password(acc, current, new)
    return go(f"/account?error={problem}" if problem else "/account?note=password")


@app.get("/orders/{order_id}", response_class=HTMLResponse)
def order_page(request: Request, order_id: str, error: str = ""):
    acc = account(request)
    if not acc:
        return need_login(f"/orders/{order_id}")
    o = next((o for o in acc.orders if o["id"] == order_id), None)
    if not o:
        return page("Order not found", '<p>We could not find that order on your account.</p>', acc, 404)
    items = "".join(f'<tr><td>{order_item(i)}</td><td>{i["quantity"]}</td><td>{money(i["line_total"])}</td></tr>' for i in o["items"])
    open_ = o["status"] == "Processing"
    top = (message("Thank you! Your order is processing.", ok=True) + '<ol class="track" aria-label="Progress"><li class="done">Order placed</li>'
           '<li>Packed</li><li>On its way</li><li>Delivered</li></ol>' if open_ else message(f"This order is {o['status'].lower()}.", ok=True))
    cancel = f'<form method="post" action="/orders/{o["id"]}/cancel"><button class="btn danger">Cancel order</button></form>' if open_ else ""
    return page(f"Order {o['id']}", message(error) + top + f"""<div class="two"><div class="card"><h2>Items</h2>
<table aria-label="Items"><tbody>{items}</tbody></table></div><div class="card">{summary(o)}
<p class="muted">Shipping to {e(o["address"]["full_name"])}, {e(o["address"]["line1"])}, {e(o["address"]["city"])}</p>
<div class="row"><form method="post" action="/orders/{o["id"]}/again"><button class="btn">Buy again</button></form>{cancel}</div></div></div>
<p><a href="/account">All orders</a></p>""", acc)


def order_item(i: dict) -> str:
    found = line(i["key"])
    return item_cell(found) if found else e(i["name"])


@app.post("/orders/{order_id}/{action}")
def order_action(request: Request, order_id: str, action: str):
    acc = account(request)
    if not acc:
        return need_login(f"/orders/{order_id}")
    o = next((o for o in acc.orders if o["id"] == order_id), None)
    if not o or action not in ("cancel", "again"):
        return page("Order not found", '<p>We could not find that order on your account.</p>', acc, 404)
    if action == "again":
        problem = store.buy_again(acc, o)
        return go(f"/cart?error={problem}" if problem else "/cart?note=again")
    problem = store.cancel_order(o)
    return go(f"/orders/{order_id}" + (f"?error={problem}" if problem else ""))


# ---------- shop ----------

def price_limit(text: str) -> float | None:
    """The form sends an empty box as "". Anything that is not an amount means no limit."""
    try:
        n = float(text)
    except ValueError:
        return None
    return n if math.isfinite(n) and n >= 0 else None


@app.get("/shop", response_class=HTMLResponse)
def shop(request: Request, q: str = "", category: str = "", sort: str = "featured", page_no: int = 1, note: str = "",
         max_price: str = "", in_stock: str = ""):
    acc = account(request)
    limit = price_limit(max_price)
    found = store.search(q, category if category in CATEGORIES else "", sort, limit, in_stock == "1")
    items, page_no, pages = store.paginate(found, page_no, PER_PAGE)
    query = urlencode({"q": q, "category": category, "sort": sort} | ({"max_price": f"{limit:g}"} if limit is not None else {})
                      | ({"in_stock": 1} if in_stock == "1" else {}))
    nav = "".join(f'<a href="/shop?{query}&page_no={n}"{" aria-current=page" if n == page_no else ""}>{n}</a> '
                  for n in range(1, pages + 1))
    cats = '<option value="">All categories</option>' + "".join(
        f'<option value="{k}"{" selected" if k == category else ""}>{v}</option>' for k, v in CATEGORIES.items())
    sorts = "".join(f'<option value="{k}"{" selected" if k == sort else ""}>{v}</option>' for k, v in SORTS.items())
    grid = (f'<div class="grid three">{"".join(product_card(p) for p in items)}</div>' if items
            else '<div class="card empty">' + (f'<p id="no-results">No products match "{e(q)}"</p>' if q.strip() else
            '<p id="no-results">No products match these filters</p>') + '<a class="btn ghost" href="/shop">Clear filters</a></div>')
    return page("Shop", message(NOTES.get(note), ok=True) + f"""<form method="get" action="/shop" class="filters card" role="search">
<label>Search <input name="q" type="search" value="{e(q)}"></label><label>Category <select name="category">{cats}</select></label>
<label>Sort by <select name="sort">{sorts}</select></label>
<label>Up to $ <input name="max_price" type="number" min="0" step="any" value="{f"{limit:g}" if limit is not None else ""}"></label>
<div class="last"><label class="check"><input name="in_stock" type="checkbox" value="1"{" checked" if in_stock == "1" else ""}> In stock only</label>
<button class="btn">Apply</button></div></form>
<p class="muted" id="result-count">{len(found)} products</p>{grid}<nav aria-label="Pages" class="row">{nav}</nav>""", acc)


@app.get("/shop/{slug}", response_class=HTMLResponse)
def product_page(request: Request, slug: str, note: str = "", error: str = "", reviews_by: str = "new"):
    acc = account(request)
    p = PRODUCTS.get(slug)
    if not p:
        return page("Product not found", '<p>That product does not exist. <a href="/shop">Back to the shop</a></p>', acc, 404)
    all_reviews = store.REVIEWS.get(slug, [])
    reviews_by = reviews_by if reviews_by in REVIEW_SORTS else "new"
    ordered = all_reviews[::-1] if reviews_by == "new" else sorted(all_reviews, key=lambda r: r["rating"], reverse=reviews_by == "high")
    sort = "".join(f'<a href="/shop/{slug}?reviews_by={k}#reviews"{" aria-current=true" if k == reviews_by else ""}>{v}</a>' for k, v in REVIEW_SORTS.items())
    asked = "".join(f'<div><dt>{e(q["text"])}</dt><dd>{e(q["answer"] or "Not answered yet")}</dd></div>' for q in store.QUESTIONS.get(slug, []))
    ask = (f'<form method="post" action="/shop/{slug}/questions" class="stack card"><label>Your question <textarea name="text" required></textarea></label>'
           '<button class="btn ghost">Ask</button></form>') if acc else '<p><a href="/login">Log in</a> to ask something.</p>'
    kit = [PRODUCTS[k] for k in store.DESK_SET]
    desk_set = "" if slug != kit[0].slug else ('<section><h2>Complete the desk</h2><div class="card set">' + "".join(
        f'<div>{picture(o)}<p><a href="/shop/{o.slug}">{e(o.name)}</a><br><span class="muted">{money(o.price)}</span></p></div>' for o in kit)
        + f'<form method="post" action="/cart/add-set"><p class="price">{money(sum(o.price for o in kit))} together</p><button class="btn wide">Add all {len(kit)} to cart</button>'
        '<p class="muted s">With the Charcoal, Medium mat</p></form></div></section>')
    reviews = "".join(f'<li class="card review"><strong>{e(r["name"])}</strong> {stars(r["rating"])}<p>{e(r["text"])}</p></li>'
                      for r in ordered) or '<li class="muted">No reviews yet</li>'
    share = {n: sum(r["rating"] == n for r in all_reviews) for n in range(5, 0, -1)}
    bars = "".join(f'<div><span>{n} star</span><b style="background-size:{100 * c // max(1, len(all_reviews))}% 100%"></b><span>{c}</span></div>'
                   for n, c in share.items())
    if p.stock == 0:
        buy = (f'<p class="error">Sold out</p><form method="post" action="/shop/{p.slug}/alert" class="stack"><label>Email me when it is back '
               f'<input name="email" type="email" value="{e(acc.email) if acc else ""}" required></label><button class="btn ghost">Notify me</button></form>')
    else:
        colors = "".join(f'<label><input type="radio" name="color" value="{i}"{" checked" if n == 0 else ""}><span><i style="background:{hex_}"></i>{name}</span></label>'
                         for n, (i, name, hex_) in enumerate(p.colors))
        sizes = "".join(f'<label><input type="radio" name="size" value="{i}"{" checked" if n == 0 else ""}><span>{name}<strong>{money(p.price + extra)}</strong></span></label>'
                        for n, (i, name, extra) in enumerate(p.sizes))
        buy = (f'<form method="post" action="/cart/add" class="stack"><input type="hidden" name="slug" value="{p.slug}">'
               + (f'<fieldset><legend>Colour</legend><div class="swatches">{colors}</div></fieldset>' if colors else "")
               + (f'<fieldset><legend>Size</legend><div class="sizes">{sizes}</div></fieldset>' if sizes else "")
               + '<div class="row end"><label>Quantity <input name="quantity" type="number" min="1" max="99" value="1"></label>'
               '<button class="btn" style="flex:1">Add to cart</button></div></form>')
    review_form = (f'<form method="post" action="/shop/{p.slug}/reviews" class="stack card"><label>Rating <select name="rating">'
                   + "".join(f'<option value="{n}">{n}</option>' for n in range(5, 0, -1)) +
                   '</select></label><label>Your review <textarea name="text" required></textarea></label>'
                   '<button class="btn">Post review</button></form>') if acc else '<p><a href="/login">Log in</a> to write a review.</p>'
    specs = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in p.details)
    related = "".join(product_card(o) for o in PRODUCTS.values() if o.category == p.category and o.slug != slug)
    return page(p.name, picker_css(p) + f"""<nav class="crumbs" aria-label="Breadcrumb"><a href="/shop">All products</a> <span aria-hidden="true">/</span>
<a href="/shop?category={p.category}">{CATEGORIES[p.category]}</a></nav>{message(NOTES.get(note), ok=True)}{message(error)}<div class="pdp">{gallery(p)}
<div class="buy"><div><h1>{e(p.name)}</h1><p class="muted">{e(p.blurb)}</p></div>
<p>{stars(store.average(slug))} <span id="rating">{store.average(slug)}</span> <a href="#reviews">{len(all_reviews)} reviews</a></p>
<p class="price big" id="price">{"".join(f"<span class=p-{i}>{money(p.price + x)}</span>" for i, _, x in p.sizes) or money(p.price)}</p>{buy}
<p class="muted"><span id="stock">{"Sold out" if p.stock == 0 else f"{p.stock} in stock"}</span></p>
<ul class="plain ticks"><li>Free standard shipping from $75</li><li>30 days to send it back</li></ul></div></div>
{f'<section><h2>Details</h2><div class="card"><table aria-label="Details"><tbody>{specs}</tbody></table></div></section>' if specs else ""}{features() if desk_set else ""}{desk_set}
<section id="reviews"><h2>Reviews</h2><div class="reviews"><div class="stack plain"><div class="card bars">{bars}</div>{review_form}</div>
<div><div class="sort">{sort if len(all_reviews) > 1 else ""}</div><ul class="plain">{reviews}</ul></div></div></section>
<section><h2>Questions and answers</h2><div class="two"><div class="card">{f'<dl class="qa">{asked}</dl>' if asked else '<p class="muted">Nobody has asked yet</p>'}</div>{ask}</div></section>
<section><h2>You may also like</h2><div class="grid">{related}</div></section>""", acc, heading=False)


@app.post("/shop/{slug}/alert")
def stock_alert(slug: str, email: str = Form("")):
    if slug not in PRODUCTS:
        return go("/shop")
    problem = store.add_alert(slug, email)
    return go(f"/shop/{slug}?error={problem}" if problem else f"/shop/{slug}?note=alert")


@app.post("/shop/{slug}/reviews")
def post_review(request: Request, slug: str, rating: int = Form(0), text: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{slug}")
    if slug not in PRODUCTS:
        return go("/shop")
    problem = store.add_review(slug, acc.name, rating, text)
    return go(f"/shop/{slug}?error={problem}" if problem else f"/shop/{slug}?note=review")


@app.post("/shop/{slug}/questions")
def post_question(request: Request, slug: str, text: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{slug}")
    if slug not in PRODUCTS:
        return go("/shop")
    problem = store.add_question(slug, acc.name, text)
    return go(f"/shop/{slug}?error={problem}" if problem else f"/shop/{slug}?note=asked")


# ---------- cart ----------

@app.post("/cart/add-set")
def cart_add_set(request: Request):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{store.DESK_SET[0]}")
    problems = [p for slug in store.DESK_SET if (p := store.set_quantity(acc, slug, 1, add=True))]
    return go(f"/cart?error={'. '.join(problems)}" if problems else "/cart?note=set")


@app.post("/cart/add")
def cart_add(request: Request, slug: str = Form(""), quantity: int = Form(1), color: str = Form(""), size: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login(f"/shop/{slug}" if slug in PRODUCTS else "/shop")
    key = store.line_key(slug, color, size)
    if not key:
        return go(f"/shop/{slug}?error=Choose one of the options shown" if slug in PRODUCTS else "/shop")
    problem = store.set_quantity(acc, key, quantity, add=True) if quantity > 0 else "Choose a quantity of at least 1"
    return go(f"/shop/{slug}?error={problem}" if problem else "/cart?note=added")


@app.post("/cart/update")
def cart_update(request: Request, slug: str = Form(""), quantity: int = Form(0)):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    problem = store.set_quantity(acc, slug, quantity)
    return go(f"/cart?error={problem}" if problem else ("/cart?note=removed" if quantity <= 0 else "/cart"))


@app.post("/cart/save")
def cart_save(request: Request, slug: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    problem = store.save_for_later(acc, slug)
    return go(f"/cart?error={problem}" if problem else "/cart?note=saved")


@app.post("/cart/move")
def cart_move(request: Request, slug: str = Form("")):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    problem = store.move_to_cart(acc, slug)
    return go(f"/cart?error={problem}" if problem else "/cart?note=moved")


@app.post("/cart/coupon/remove")
def cart_coupon_remove(request: Request):
    acc = account(request)
    if not acc:
        return need_login("/cart")
    acc.coupon = ""
    return go("/cart?note=nocoupon")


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
    saved = "".join(
        f'<li class="row">{item_cell(n)}<span class="price">{money(n.price)}</span><form method="post" action="/cart/move">'
        f'<input type="hidden" name="slug" value="{k}"><button class="btn ghost small" aria-label="Move {e(n.product.name)} to cart">Move to cart</button></form></li>'
        for k in acc.saved if (n := line(k)))
    later = f'<section aria-labelledby="later"><h2 id="later">Saved for later</h2><ul class="plain card" id="saved">{saved}</ul></section>' if saved else ""
    if not acc.cart:
        return page("Your cart", top + '<div class="card empty"><p id="empty">Your cart is empty. <a href="/shop">Find something you like</a></p></div>' + later, acc)
    rows = "".join(
        f'<tr data-slug="{k}" role="row"><td>{item_cell(n)}</td><td>{money(n.price)}</td><td>'
        f'<form method="post" action="/cart/update" class="row" style="flex-wrap:nowrap"><input type="hidden" name="slug" value="{k}">'
        f'<input name="quantity" type="number" min="0" max="99" value="{q}" aria-label="Quantity of {e(n.product.name)}">'
        f'<button class="btn ghost small">Update</button></form></td><td>{money(n.price * q)}</td><td>'
        f'<form method="post" action="/cart/update"><input type="hidden" name="slug" value="{k}"><input type="hidden" name="quantity" value="0">'
        f'<button class="btn ghost small" aria-label="Remove {e(n.product.name)}">Remove</button></form>'
        f'<form method="post" action="/cart/save" style="margin-top:6px"><input type="hidden" name="slug" value="{k}">'
        f'<button class="btn ghost small" aria-label="Save {e(n.product.name)} for later">Save</button></form></td></tr>'
        for k, q in acc.cart.items() if (n := line(k)))
    coupon = (f'<form method="post" action="/cart/coupon/remove" class="row"><span>Coupon <strong id="coupon">{acc.coupon}</strong>: {COUPONS[acc.coupon]}</span>'
              '<button class="btn ghost small">Remove coupon</button></form>' if acc.coupon else
              '<form method="post" action="/cart/coupon" class="row end" style="flex-wrap:nowrap"><label>Coupon code <input name="code"></label>'
              '<button class="btn ghost">Apply</button></form>')
    t = store.totals(acc)
    left = store.FREE_SHIPPING_FROM - (t["subtotal"] - t["discount"])
    free = (f'<p class="freeship" id="free-shipping">{f"{money(left)} away from free standard shipping" if left > 0 else "You have free standard shipping"}</p>'
            f'<div class="meter" aria-hidden="true"><i style="width:{min(100, 100 - 100 * left / store.FREE_SHIPPING_FROM):.0f}%"></i></div>')
    return page("Your cart", top + f"""<div class="two"><div class="card wide-table"><table aria-label="Cart" class="cart" role="table"><thead><tr><th>Product</th><th>Price</th><th>Quantity</th>
<th>Line total</th><th><span class="muted">Change</span></th></tr></thead><tbody>{rows}</tbody></table></div>
<div class="card">{free}{coupon}{summary({"subtotal": t["subtotal"], "discount": t["discount"]})}
<p class="muted s">Shipping and tax are added at checkout.</p>
<a class="btn wide" href="/checkout">Checkout</a></div></div>{later}""", acc)


def item_cell(n: store.Line) -> str:
    options = f'<br><span class="muted s">{e(n.options)}</span>' if n.options else ""
    return (f'<div class="item">{picture(n.product, n.color)}<span><a href="/shop/{n.product.slug}">{e(n.product.name)}</a>{options}</span></div>')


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
    methods = "".join(f'<label class="check" style="font-weight:500;margin:8px 0"><input type="radio" name="shipping" value="{k}"'
                      f'{" checked" if k == acc.pending.get("shipping", "standard") else ""}> {n}: '
                      f'{money(store.shipping_cost(acc, k))}</label>' for k, (n, _) in SHIPPING.items())
    return page("Checkout", steps(1) + message(error) + f"""<div class="two"><form method="post" action="/checkout" class="stack card">
<label>Full name <input name="full_name" value="{e(a.get("full_name", ""))}"></label>
<label>Address <input name="line1" value="{e(a.get("line1", ""))}"></label><label>City <input name="city" value="{e(a.get("city", ""))}"></label>
<label>Postal code <input name="postal_code" value="{e(a.get("postal_code", ""))}"></label>
<label>Country <select name="country">{countries}</select></label><fieldset><legend>Shipping</legend>{methods}</fieldset>
<button class="btn">Continue to review</button></form><div class="card"><h2>In your cart</h2><table>{mini(acc)}</table></div></div>""", acc)


def mini(acc: Account) -> str:
    return "".join(f'<tr><td>{e(n.product.name)} × {q}{f"<br><small class=muted>{e(n.options)}</small>" if n.options else ""}</td><td>{money(n.price * q)}</td></tr>'
                   for k, q in acc.cart.items() if (n := line(k)))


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
    return page("Review your order", steps(2) + f"""<div class="two"><div class="card"><h2>Items</h2><table>{mini(acc)}</table>
<p>Ship to {e(a["full_name"])}, {e(a["line1"])}, {e(a["city"])} {e(a["postal_code"])}, {e(a["country"])}<br>{SHIPPING[method][0]}
<a href="/checkout">Change</a></p></div><div class="card">{summary(store.totals(acc, method))}
<form method="post" action="/checkout/place"><button class="btn wide">Place order</button></form></div></div>""", acc)


@app.post("/checkout/place")
def checkout_place(request: Request):
    acc = account(request)
    if not acc:
        return need_login("/checkout")
    if not acc.cart or not acc.pending:
        return go("/cart")
    order = store.place_order(acc, acc.pending["address"], acc.pending["shipping"])
    return go(f"/orders/{order['id']}")


# ---------- help ----------

@app.get("/support", response_class=HTMLResponse)
def support(request: Request, ref: str = "", error: str = ""):
    acc = account(request)
    sent = next((m["ref"] for m in store.MESSAGES if m["ref"] == ref), "")
    topics = "".join(f'<option value="{k}">{v}</option>' for k, v in TOPICS.items())
    return page("How can we help?", message(f"Thanks, we got your message. Your reference is {sent}." if sent else None, ok=True) + message(error) + f"""
<div class="two"><form method="post" action="/support" class="stack card"><label>Email <input name="email" type="email" value="{e(acc.email) if acc else ""}" required></label>
<label>Topic <select name="topic">{topics}</select></label><label>Message <textarea name="text" required></textarea></label><button class="btn">Send message</button></form>
<div class="card"><h2>Quick answers</h2><ul class="plain"><li><a href="/account">Cancel an order</a> while it is still processing.</li>
<li>Free standard shipping from $75.</li><li>30 days to send something back, unused and in its box.</li></ul></div></div>""", acc)


@app.post("/support")
def support_send(email: str = Form(""), topic: str = Form(""), text: str = Form("")):
    problem, ref = store.send_message(email, topic, text)
    return go(f"/support?error={problem}" if problem else f"/support?ref={ref}")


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
            "features": ["auth", "catalog", "reviews", "cart", "coupons", "checkout", "orders", "plans", "newsletter",
                         "options", "filters", "saved items", "order cancel", "buy again", "profile", "stock alerts", "help"]}


@app.get("/api/categories")
def api_categories():
    return [{"id": k, "name": v, "products": sum(p.category == k for p in PRODUCTS.values())} for k, v in CATEGORIES.items()]


@app.get("/api/products")
def api_products(q: str = "", category: str = "", sort: str = "featured", page: int = 1, per_page: int = 6,
                 max_price: float | None = None, in_stock: bool = False):
    if category and category not in CATEGORIES:
        return err("No such category", 404)
    if sort not in SORTS or not 1 <= per_page <= 50:
        return err("sort must be one of " + ", ".join(SORTS) + "; per_page 1 to 50", 422)
    found = store.search(q, category, sort, max_price, in_stock)
    items, page, pages = store.paginate(found, page, per_page)
    return {"items": [product_json(p) for p in items], "page": page, "pages": pages, "total": len(found)}


@app.get("/api/products/{slug}")
def api_product(slug: str):
    p = PRODUCTS.get(slug)
    return {**product_json(p), "description": p.blurb, "reviews": store.REVIEWS.get(slug, []),
            "colors": [c[0] for c in p.colors], "sizes": [{"id": z[0], "name": z[1], "price": p.price + z[2]} for z in p.sizes]} if p else err("No such product", 404)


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
    key = slug or store.line_key(*(str(b.get(k) or "") for k in ("slug", "color", "size")))
    qty = b.get("quantity", 1)
    if not key or not line(key):
        return err("No such product or option", 404)
    if type(qty) is not int or qty < (1 if add else 0):  # type(): true is not 1
        return err("quantity must be a whole number" + (" of at least 1" if add else ""), 422)
    problem = store.set_quantity(acc, key, qty, add=add)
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


@app.delete("/api/cart/coupon")
def api_coupon_remove(request: Request):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    acc.coupon = ""
    return store.cart_json(acc)


@app.get("/api/saved")
def api_saved(request: Request):
    acc = account(request)
    return [{"key": k, "name": n.product.name, "options": n.options or None, "price": n.price} for k in acc.saved
            if (n := line(k))] if acc else err("Log in first", 401)


@app.post("/api/cart/items/{key}/save")
def api_save(request: Request, key: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    problem = store.save_for_later(acc, key)
    return err(problem, 404) if problem else store.cart_json(acc)


@app.post("/api/saved/{key}/move")
def api_move(request: Request, key: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    problem = store.move_to_cart(acc, key)
    return err(problem, 404 if "not saved" in problem else 409) if problem else store.cart_json(acc)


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


@app.post("/api/orders/{order_id}/{action}")
def api_order_action(request: Request, order_id: str, action: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    o = next((o for o in acc.orders if o["id"] == order_id), None)
    if not o or action not in ("cancel", "again"):
        return err("No such order", 404)
    problem = store.cancel_order(o) if action == "cancel" else store.buy_again(acc, o)
    return err(problem, 409) if problem else (o if action == "cancel" else store.cart_json(acc))


@app.patch("/api/me")
async def api_me_change(request: Request):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    b = await body_of(request)
    if b is None:
        return err("Send a JSON object", 400)
    problem = store.rename(acc, str(b.get("name", "")))
    return err(problem, 422) if problem else api_me(request)


@app.get("/api/products/{slug}/questions")
def api_questions(slug: str):
    return store.QUESTIONS.get(slug, []) if slug in PRODUCTS else err("No such product", 404)


@app.post("/api/products/{slug}/questions")
async def api_ask(request: Request, slug: str):
    acc = account(request)
    if not acc:
        return err("Log in first", 401)
    if slug not in PRODUCTS:
        return err("No such product", 404)
    b = await body_of(request)
    problem = store.add_question(slug, acc.name, str((b or {}).get("text", "")))
    return err(problem, 422) if problem else JSONResponse(store.QUESTIONS[slug][0], 201)


@app.post("/api/products/{slug}/back-in-stock")
async def api_alert(request: Request, slug: str):
    if slug not in PRODUCTS:
        return err("No such product", 404)
    b = await body_of(request)
    problem = store.add_alert(slug, str((b or {}).get("email", "")))
    return err(problem, 409 if "in stock" in problem else 422) if problem else JSONResponse({"alert": slug}, 201)


@app.post("/api/support")
async def api_support(request: Request):
    b = await body_of(request) or {}
    problem, ref = store.send_message(*(str(b.get(k, "")) for k in ("email", "topic", "text")))
    return err(problem, 422) if problem else JSONResponse({"reference": ref}, 201)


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
