"""Fernway's data and rules (T-087): catalog, accounts, carts, coupons, orders. In memory: a restart starts clean.

Known bugs for checking the Test Agent (SHOP_BUGS, comma list):
  coupon_twice    the coupon discount is taken off twice
  search_case     search only matches the exact case
  stock_oversell  the cart accepts more than is in stock
  checkout_500    placing an order fails with a server error
  option_price    a larger size is charged at the smallest size's price
  filter_stock    "In stock only" still lists sold out products
  cancel_stock    cancelling an order does not put its items back in stock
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
    colors: tuple[tuple[str, str, str], ...] = ()  # id, name, hex. The first is the default
    sizes: tuple[tuple[str, str, float], ...] = ()  # id, name, added to the price. The first is the default
    details: tuple[tuple[str, str], ...] = ()


PRODUCTS = {p.slug: p for p in [
    Product("felt-desk-mat", "Felt Desk Mat", "desk", 29.00, 40, 4.6, "Merino felt mat that keeps your desk quiet and warm.", "Bestseller",
            colors=(("charcoal", "Charcoal", "#4a5157"), ("sand", "Sand", "#c9b08a"), ("moss", "Moss", "#6f8463"), ("rust", "Rust", "#b0593a")),
            sizes=(("m", "Medium, 60 x 30 cm", 0), ("l", "Large, 80 x 40 cm", 10), ("xl", "Extra large, 100 x 45 cm", 20)),
            details=(("Material", "Merino wool felt, 4 mm"), ("Base", "Natural cork, does not slide"),
                     ("Care", "Brush off dust, spot clean with cold water"), ("In the box", "Desk mat and a cotton storage tube"))),
    Product("oak-monitor-stand", "Oak Monitor Stand", "desk", 89.00, 12, 4.8, "Solid oak riser with room for a keyboard underneath."),
    Product("cable-tidy-kit", "Cable Tidy Kit", "desk", 14.50, 100, 4.1, "Clips, sleeves and ties for a desk without a cable mess."),
    Product("halo-desk-lamp", "Halo Desk Lamp", "lighting", 64.00, 8, 4.7, "Dimmable ring lamp with warm and cool light.", "New",
            details=(("Light", "2700 to 6500 K, 5 brightness steps"), ("Power", "USB-C, 12 W"), ("Height", "42 cm"))),
    Product("glow-light-strip", "Glow Light Strip", "lighting", 24.00, 30, 4.0, "Soft bias lighting for the back of your monitor."),
    Product("clip-reading-light", "Clip Reading Light", "lighting", 18.00, 0, 4.3, "A small clip-on light for late reading."),
    Product("studio-headphones", "Studio Headphones", "audio", 149.00, 6, 4.9, "Closed-back headphones tuned for long calls and focus.", "Staff pick",
            colors=(("graphite", "Graphite", "#3b4046"), ("stone", "Stone", "#b9b2a5")),
            details=(("Battery", "38 hours"), ("Connection", "Bluetooth 5.3 and 3.5 mm cable"), ("Weight", "265 g"))),
    Product("mini-speaker", "Mini Speaker", "audio", 45.00, 22, 4.2, "Palm-sized speaker with a surprisingly full sound."),
    Product("usb-desk-microphone", "USB Desk Microphone", "audio", 79.00, 3, 4.5, "Plug-in microphone that makes every meeting clearer."),
    Product("wool-laptop-sleeve", "Wool Laptop Sleeve", "carry", 39.00, 25, 4.4, "Padded wool sleeve for 13 to 14 inch laptops.",
            colors=(("ash", "Ash", "#8a9096"), ("navy", "Navy", "#34466b")), sizes=(("13", "13 inch", 0), ("14", "14 inch", 4)),
            details=(("Material", "Wool felt with a cotton lining"), ("Closure", "Magnetic flap"))),
    Product("commuter-backpack", "Commuter Backpack", "carry", 119.00, 9, 4.7, "Water-resistant pack with a padded laptop pocket.", "Bestseller",
            colors=(("pine", "Pine", "#2f5d4a"), ("black", "Black", "#2b2e31")),
            details=(("Volume", "20 litres"), ("Laptop", "Up to 16 inch"), ("Fabric", "Recycled polyester"))),
    Product("tech-pouch", "Tech Pouch", "carry", 22.00, 50, 4.1, "Keeps chargers, cables and adapters in one place."),
]}
REVIEWS: dict[str, list[dict]] = {
    "felt-desk-mat": [{"name": "Amal", "rating": 5, "text": "Soft, big and it does not slide."},
                      {"name": "Idris", "rating": 5, "text": "Typing is so much quieter. The large size fits a keyboard and a notebook."},
                      {"name": "Noor", "rating": 4, "text": "Lovely felt. It picks up a little lint, a quick brush fixes it."}],
    "studio-headphones": [{"name": "Omar", "rating": 5, "text": "I wear them all day."},
                          {"name": "Lina", "rating": 4, "text": "Great sound, a bit tight at first."}],
}
TOPICS = {"order": "An order", "product": "A product", "account": "My account", "other": "Something else"}
QUESTIONS: dict[str, list[dict]] = {"felt-desk-mat": [
    {"name": "Hana", "text": "Does an optical mouse work on it?", "answer": "Yes. The felt is dense enough for optical and laser mice."},
    {"name": "Yusuf", "text": "Can I cut it to fit my desk?", "answer": "You can, with a sharp knife, but the stitched edge will be gone on that side."}]}
DESK_SET = ("felt-desk-mat", "oak-monitor-stand", "cable-tidy-kit")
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
    saved: list[str] = field(default_factory=list)  # cart lines kept for later


ACCOUNTS: dict[str, Account] = {}
TOKENS: dict[str, str] = {}
NEWSLETTER: set[str] = set()
ALERTS: dict[str, set[str]] = {}  # sold out product: who wants an email when it is back
MESSAGES: list[dict] = []
ORDER_SEQ = [1000]


def reset() -> None:
    """Fresh state with the staging-only demo account (not a real secret)."""
    ACCOUNTS.clear(), TOKENS.clear(), NEWSLETTER.clear(), ALERTS.clear(), MESSAGES.clear()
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
    return password_problem(password)


def password_problem(password: str) -> str | None:
    if len(password) < 8 or not any(c.isdigit() for c in password):
        return "Use at least 8 characters with a number"
    return None


def rename(acc: Account, name: str) -> str | None:
    if not 1 <= len(name.strip()) <= 60:
        return "Enter a name of 1 to 60 characters"
    acc.name = name.strip()
    return None


def change_password(acc: Account, current: str, new: str) -> str | None:
    if not secrets.compare_digest(acc.password.encode(), current.encode()):
        return "Your current password is not right"
    problem = password_problem(new)
    if not problem:
        acc.password = new
    return problem


def signup(name: str, email: str, password: str) -> str:
    ACCOUNTS[email.strip().lower()] = Account(name.strip(), email.strip().lower(), password)
    return new_token(email.strip().lower())


def login(email: str, password: str) -> str | None:
    acc = ACCOUNTS.get(email.strip().lower())
    return new_token(acc.email) if acc and secrets.compare_digest(acc.password.encode(), password.encode()) else None


def new_token(email: str) -> str:
    token = secrets.token_urlsafe(18)
    TOKENS[token] = email
    return token


def account_of(token: str) -> Account | None:
    email = TOKENS.get(token)
    return ACCOUNTS.get(email) if email else None


# ---------- catalog ----------

def search(q: str = "", category: str = "", sort: str = "featured", max_price: float | None = None,
           in_stock: bool = False) -> list[Product]:
    items = list(PRODUCTS.values())
    if category:
        items = [p for p in items if p.category == category]
    if max_price is not None:
        items = [p for p in items if p.price <= max_price]
    if in_stock and "filter_stock" not in bugs():
        items = [p for p in items if p.stock > 0]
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


def add_question(slug: str, name: str, text: str) -> str | None:
    if not 5 <= len(text.strip()) <= 300:
        return "Write a question of 5 to 300 characters"
    QUESTIONS.setdefault(slug, []).insert(0, {"name": name, "text": text.strip(), "answer": None})
    return None


def average(slug: str) -> float:
    rs = REVIEWS.get(slug, [])
    return round(sum(r["rating"] for r in rs) / len(rs), 1) if rs else PRODUCTS[slug].rating


def add_alert(slug: str, email: str) -> str | None:
    if PRODUCTS[slug].stock > 0:
        return "This product is in stock"
    if not EMAIL.fullmatch(email.strip()):
        return "Enter a valid email address"
    ALERTS.setdefault(slug, set()).add(email.strip().lower())
    return None


def send_message(email: str, topic: str, text: str) -> tuple[str | None, str]:
    """(problem, reference)"""
    if not EMAIL.fullmatch(email.strip()):
        return "Enter a valid email address", ""
    if topic not in TOPICS:
        return "Choose a topic", ""
    if not 10 <= len(text.strip()) <= 1000:
        return "Write 10 to 1000 characters", ""
    ref = f"HELP-{len(MESSAGES) + 101}"
    MESSAGES.append({"ref": ref, "email": email.strip().lower(), "topic": topic, "text": text.strip()})
    return None, ref


# ---------- cart ----------
# A cart line is keyed "slug" for the default options, or "slug:color:size" for a chosen variant.

@dataclass
class Line:
    key: str
    product: Product
    price: float
    options: str  # "Sand, Large, 80 x 40 cm", empty for a product without options
    color: str  # hex, for the picture


def line_key(slug: str, color: str = "", size: str = "") -> str | None:
    """None when the product, or that option of it, does not exist."""
    p = PRODUCTS.get(slug)
    if not p:
        return None
    colors, sizes = [c[0] for c in p.colors] or [""], [x[0] for x in p.sizes] or [""]
    color, size = color or colors[0], size or sizes[0]
    if color not in colors or size not in sizes:
        return None
    return slug if (color, size) == (colors[0], sizes[0]) else f"{slug}:{color}:{size}"


def line(key: str) -> Line | None:
    slug, _, rest = key.partition(":")
    color, _, size = rest.partition(":")
    if line_key(slug, color, size) != key:
        return None
    p = PRODUCTS[slug]
    c = next((c for c in p.colors if c[0] == color), p.colors[0] if p.colors else None)
    z = next((z for z in p.sizes if z[0] == size), p.sizes[0] if p.sizes else None)
    extra = z[2] if z and "option_price" not in bugs() else 0
    return Line(key, p, p.price + extra, ", ".join(x[1] for x in (c, z) if x), c[2] if c else "")


def set_quantity(acc: Account, key: str, quantity: int, add: bool = False) -> str | None:
    found = line(key)
    if not found:
        return "No such product"
    p = found.product
    want = acc.cart.get(key, 0) + quantity if add else quantity
    if want <= 0:
        acc.cart.pop(key, None)
        return None
    if want > 99:
        return "You can buy at most 99"
    if p.stock == 0:
        return f"{p.name} is sold out"
    others = sum(q for k, q in acc.cart.items() if k != key and k.partition(":")[0] == p.slug)  # one stock for every option
    if want + others > p.stock and "stock_oversell" not in bugs():
        return f"Only {p.stock} left in stock"
    acc.cart[key] = want
    return None


def save_for_later(acc: Account, key: str) -> str | None:
    if key not in acc.cart:
        return "That product is not in your cart"
    acc.cart.pop(key)
    if key not in acc.saved:
        acc.saved.append(key)
    return None


def move_to_cart(acc: Account, key: str) -> str | None:
    if key not in acc.saved:
        return "That product is not saved"
    problem = set_quantity(acc, key, 1, add=True)
    if not problem:
        acc.saved.remove(key)
    return problem


def subtotal(acc: Account) -> float:
    return round(sum(line(k).price * q for k, q in acc.cart.items()), 2)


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
    items = [{"key": k, "slug": n.product.slug, "name": n.product.name, "options": n.options or None, "price": n.price, "quantity": q,
              "line_total": round(n.price * q, 2)} for k, q in acc.cart.items() if (n := line(k))]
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
    for k, q in acc.cart.items():  # stock is taken when the order is placed
        p = PRODUCTS[k.partition(":")[0]]
        p.stock = max(0, p.stock - q)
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


def cancel_order(order: dict) -> str | None:
    if order["status"] != "Processing":
        return "Only an order that is still processing can be cancelled"
    order["status"] = "Cancelled"
    if "cancel_stock" not in bugs():
        for i in order["items"]:
            PRODUCTS[i["slug"]].stock += i["quantity"]
    return None


def buy_again(acc: Account, order: dict) -> str | None:
    """Puts an order's items back in the cart. Says which could not be added; the rest are added."""
    problems = [p for i in order["items"] if (p := set_quantity(acc, i["key"], i["quantity"], add=True))]
    return ". ".join(problems) or None
