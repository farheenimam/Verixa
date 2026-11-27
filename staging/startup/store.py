"""Fernway's data and rules (T-087): catalog, accounts, carts, coupons, orders. In memory: a restart starts clean.

Known bugs for checking the Test Agent (SHOP_BUGS, comma list):
  coupon_twice    the coupon discount is taken off twice
  search_case     search only matches the exact case
  stock_oversell  the cart accepts more than is in stock
  checkout_500    placing an order fails with a server error
"""
import math
import os
import re
import secrets
from dataclasses import dataclass, field

CATEGORIES = {"desk": "Desk", "lighting": "Lighting", "audio": "Audio", "carry": "Carry"}
PLANS = {"free": ("Free", 0), "pro": ("Pro", 9), "team": ("Team", 29)}
TAX_RATE = 0.08
FREE_SHIPPING_FROM = 75.0
SHIPPING = {"standard": ("Standard (3-5 days)", 5.99), "express": ("Express (1-2 days)", 14.99)}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")
POSTAL = re.compile(r"[A-Za-z0-9 -]{3,10}")


@dataclass
class Product:
    slug: str
    name: str
    category: str
    price: float
    stock: int
    rating: float
    blurb: str
    badge: str = ""


PRODUCTS = {p.slug: p for p in [
    Product("felt-desk-mat", "Felt Desk Mat", "desk", 29.00, 40, 4.6, "Merino felt mat that keeps your desk quiet and warm.", "Bestseller"),
    Product("oak-monitor-stand", "Oak Monitor Stand", "desk", 89.00, 12, 4.8, "Solid oak riser with room for a keyboard underneath."),
    Product("cable-tidy-kit", "Cable Tidy Kit", "desk", 14.50, 100, 4.1, "Clips, sleeves and ties for a desk without a cable mess."),
    Product("halo-desk-lamp", "Halo Desk Lamp", "lighting", 64.00, 8, 4.7, "Dimmable ring lamp with warm and cool light.", "New"),
    Product("glow-light-strip", "Glow Light Strip", "lighting", 24.00, 30, 4.0, "Soft bias lighting for the back of your monitor."),
    Product("clip-reading-light", "Clip Reading Light", "lighting", 18.00, 0, 4.3, "A small clip-on light for late reading."),
    Product("studio-headphones", "Studio Headphones", "audio", 149.00, 6, 4.9, "Closed-back headphones tuned for long calls and focus.", "Staff pick"),
    Product("mini-speaker", "Mini Speaker", "audio", 45.00, 22, 4.2, "Palm-sized speaker with a surprisingly full sound."),
    Product("usb-desk-microphone", "USB Desk Microphone", "audio", 79.00, 3, 4.5, "Plug-in microphone that makes every meeting clearer."),
    Product("wool-laptop-sleeve", "Wool Laptop Sleeve", "carry", 39.00, 25, 4.4, "Padded wool sleeve for 13 to 14 inch laptops."),
    Product("commuter-backpack", "Commuter Backpack", "carry", 119.00, 9, 4.7, "Water-resistant pack with a padded laptop pocket.", "Bestseller"),
    Product("tech-pouch", "Tech Pouch", "carry", 22.00, 50, 4.1, "Keeps chargers, cables and adapters in one place."),
]}
REVIEWS: dict[str, list[dict]] = {
    "felt-desk-mat": [{"name": "Amal", "rating": 5, "text": "Soft, big and it does not slide."}],
    "studio-headphones": [{"name": "Omar", "rating": 5, "text": "I wear them all day."},
                          {"name": "Lina", "rating": 4, "text": "Great sound, a bit tight at first."}],
}
COUPONS = {"WELCOME10": "10% off your order", "SAVE15": "$15 off orders of $100 or more"}


def bugs() -> set[str]:
    return {b.strip() for b in os.environ.get("SHOP_BUGS", "").split(",") if b.strip()}


@dataclass
class Account:
    name: str
    email: str
    password: str
    plan: str = "free"
    address: dict = field(default_factory=dict)
    cart: dict[str, int] = field(default_factory=dict)
    coupon: str = ""
    pending: dict = field(default_factory=dict)  # checkout step 1, read by step 2
    orders: list[dict] = field(default_factory=list)


ACCOUNTS: dict[str, Account] = {}
TOKENS: dict[str, str] = {}
NEWSLETTER: set[str] = set()
ORDER_SEQ = [1000]


def reset() -> None:
    """Fresh state with the staging-only demo account (not a real secret)."""
    ACCOUNTS.clear(), TOKENS.clear(), NEWSLETTER.clear()
    ORDER_SEQ[0] = 1000
    for p, stock in zip(PRODUCTS.values(), [40, 12, 100, 8, 30, 0, 6, 22, 3, 25, 9, 50]):
        p.stock = stock
    ACCOUNTS["demo@fernway.test"] = Account("Demo Tester", "demo@fernway.test", "fernway-demo-1", address={
        "full_name": "Demo Tester", "line1": "12 Harbour Road", "city": "Dubai", "postal_code": "00000", "country": "AE"})


reset()


# ---------- accounts ----------

def signup_problem(name: str, email: str, password: str) -> str | None:
    if not name.strip():
        return "Enter your name"
    if not EMAIL.fullmatch(email.strip()):
        return "Enter a valid email address"
    if email.strip().lower() in ACCOUNTS:
        return "An account with this email already exists"
    if len(password) < 8 or not any(c.isdigit() for c in password):
        return "Use at least 8 characters with a number"
    return None


def signup(name: str, email: str, password: str) -> str:
    ACCOUNTS[email.strip().lower()] = Account(name.strip(), email.strip().lower(), password)
    return new_token(email.strip().lower())


def login(email: str, password: str) -> str | None:
    acc = ACCOUNTS.get(email.strip().lower())
    return new_token(acc.email) if acc and secrets.compare_digest(acc.password, password) else None


def new_token(email: str) -> str:
    token = secrets.token_urlsafe(18)
    TOKENS[token] = email
    return token


def account_of(token: str) -> Account | None:
    email = TOKENS.get(token)
    return ACCOUNTS.get(email) if email else None


# ---------- catalog ----------

def search(q: str = "", category: str = "", sort: str = "featured") -> list[Product]:
    items = list(PRODUCTS.values())
    if category:
        items = [p for p in items if p.category == category]
    if q.strip():
        if "search_case" in bugs():
            items = [p for p in items if q.strip() in p.name]
        else:
            items = [p for p in items if q.strip().lower() in (p.name + " " + p.blurb).lower()]
    keys = {"price_asc": lambda p: p.price, "price_desc": lambda p: -p.price, "rating": lambda p: -p.rating,
            "name": lambda p: p.name}
    return sorted(items, key=keys[sort]) if sort in keys else items


def paginate(items: list, page: int, per_page: int) -> tuple[list, int, int]:
    pages = max(1, math.ceil(len(items) / per_page))
    page = min(max(1, page), pages)
    return items[(page - 1) * per_page: page * per_page], page, pages


def add_review(slug: str, name: str, rating: int, text: str) -> str | None:
    if not 1 <= rating <= 5:
        return "Choose a rating from 1 to 5"
    if not 3 <= len(text.strip()) <= 500:
        return "Write 3 to 500 characters"
    REVIEWS.setdefault(slug, []).append({"name": name, "rating": rating, "text": text.strip()})
    return None


def average(slug: str) -> float:
    rs = REVIEWS.get(slug, [])
    return round(sum(r["rating"] for r in rs) / len(rs), 1) if rs else PRODUCTS[slug].rating


# ---------- cart ----------

def set_quantity(acc: Account, slug: str, quantity: int, add: bool = False) -> str | None:
    p = PRODUCTS.get(slug)
    if not p:
        return "No such product"
    want = acc.cart.get(slug, 0) + quantity if add else quantity
    if want <= 0:
        acc.cart.pop(slug, None)
        return None
    if want > 99:
        return "You can buy at most 99"
    if p.stock == 0:
        return f"{p.name} is sold out"
    if want > p.stock and "stock_oversell" not in bugs():
        return f"Only {p.stock} left in stock"
    acc.cart[slug] = want
    return None


def subtotal(acc: Account) -> float:
    return round(sum(PRODUCTS[s].price * q for s, q in acc.cart.items()), 2)


def discount(acc: Account) -> float:
    sub = subtotal(acc)
    off = {"WELCOME10": round(sub * 0.10, 2), "SAVE15": 15.0 if sub >= 100 else 0.0}.get(acc.coupon, 0.0)
    return min(sub, off * 2 if "coupon_twice" in bugs() else off)


def apply_coupon(acc: Account, code: str) -> str | None:
    code = code.strip().upper()
    if code not in COUPONS:
        return "That code is not valid"
    if code == "SAVE15" and subtotal(acc) < 100:
        return "SAVE15 needs an order of $100 or more"
    acc.coupon = code
    return None


def shipping_cost(acc: Account, method: str) -> float:
    if method == "standard" and subtotal(acc) - discount(acc) >= FREE_SHIPPING_FROM:
        return 0.0
    return SHIPPING[method][1]


def totals(acc: Account, method: str = "standard") -> dict:
    sub, off = subtotal(acc), discount(acc)
    ship = shipping_cost(acc, method) if acc.cart else 0.0
    tax = round((sub - off) * TAX_RATE, 2)
    return {"subtotal": sub, "discount": off, "shipping": ship, "tax": tax, "total": round(sub - off + ship + tax, 2)}


def cart_json(acc: Account) -> dict:
    items = [{"slug": s, "name": PRODUCTS[s].name, "price": PRODUCTS[s].price, "quantity": q,
              "line_total": round(PRODUCTS[s].price * q, 2)} for s, q in acc.cart.items()]
    return {"items": items, "coupon": acc.coupon or None, **{k: v for k, v in totals(acc).items() if k in ("subtotal", "discount")},
            "total": round(subtotal(acc) - discount(acc), 2)}


# ---------- checkout ----------

def address_problem(a: dict) -> str | None:
    for key, label in (("full_name", "full name"), ("line1", "address"), ("city", "city")):
        if not str(a.get(key, "")).strip():
            return f"Enter your {label}"
    if not POSTAL.fullmatch(str(a.get("postal_code", "")).strip()):
        return "Enter a valid postal code"
    if a.get("country") not in ("AE", "PK", "GB", "US"):
        return "Choose a country we ship to"
    return None


def place_order(acc: Account, address: dict, method: str) -> dict:
    if "checkout_500" in bugs():
        raise RuntimeError("payment provider timed out")
    for s, q in acc.cart.items():  # stock is taken when the order is placed
        PRODUCTS[s].stock = max(0, PRODUCTS[s].stock - q)
    ORDER_SEQ[0] += 1
    order = {"id": f"FW-{ORDER_SEQ[0]}", "status": "Processing", "shipping_method": method, "coupon": acc.coupon or None,
             "items": cart_json(acc)["items"], "address": {k: str(address.get(k, "")).strip() for k in
                                                           ("full_name", "line1", "city", "postal_code", "country")},
             **totals(acc, method)}
    acc.orders.insert(0, order)
    acc.address = order["address"]
    acc.cart.clear()
    acc.coupon, acc.pending = "", {}
    return order
