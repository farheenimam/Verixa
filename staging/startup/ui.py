"""Fernway's page layout and look (T-087). Server-rendered HTML, no scripts: every journey works as plain links and forms."""
from html import escape

from fastapi.responses import HTMLResponse

from store import CATEGORIES, Account, Product

CSS = """
:root{--ink:#0f172a;--muted:#5b6475;--line:#e6e8ef;--bg:#f7f8fb;--card:#fff;--brand:#3b5bdb;--brand2:#7048e8;--ok:#2b8a3e;--bad:#c92a2a}
*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--brand)}header{position:sticky;top:0;z-index:5;background:rgba(255,255,255,.92);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.bar{max-width:1120px;margin:auto;display:flex;align-items:center;gap:20px;padding:12px 20px}
.logo{font-weight:800;font-size:20px;text-decoration:none;color:var(--ink)}.logo span{color:var(--brand2)}
nav{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-left:auto}nav a{color:var(--ink);text-decoration:none;font-weight:500}
.count{display:inline-block;min-width:20px;padding:0 6px;border-radius:10px;background:var(--brand);color:#fff;font-size:12px;text-align:center}
main{max-width:1120px;margin:auto;padding:28px 20px 60px}h1{font-size:32px;line-height:1.2;margin:0 0 16px}
.hero{padding:56px 32px;border-radius:20px;color:#fff;background:linear-gradient(135deg,#3b5bdb,#7048e8 60%,#c2255c)}
.hero h1{font-size:44px;max-width:640px}.hero p{font-size:19px;max-width:560px;opacity:.92}
.btn{display:inline-block;border:0;border-radius:10px;padding:10px 18px;font:600 15px system-ui;background:var(--brand);color:#fff;cursor:pointer;text-decoration:none}
.btn.light{background:#fff;color:var(--brand)}.btn.ghost{background:transparent;color:var(--brand);border:1px solid var(--line)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}
.product .thumb{height:120px;border-radius:10px;margin-bottom:12px;display:grid;place-items:center;font-size:42px;font-weight:800;color:#fff}
.badge{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;background:#edf2ff;color:var(--brand)}
.muted{color:var(--muted)}.price{font-weight:700;font-size:18px}.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.error{color:var(--bad);font-weight:600}.notice{color:var(--ok);font-weight:600}
form.stack{display:grid;gap:12px;max-width:440px}label{display:grid;gap:4px;font-weight:600;font-size:14px}
input,select,textarea{font:inherit;padding:9px 11px;border:1px solid var(--line);border-radius:9px;background:#fff}
table{width:100%;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid var(--line);text-align:left}
.steps{display:flex;gap:8px;margin-bottom:18px}.steps li{list-style:none;padding:6px 12px;border-radius:999px;background:#eef0f6}
.steps li[aria-current]{background:var(--brand);color:#fff}.sum td:last-child{text-align:right}
section{margin-top:44px}footer{border-top:1px solid var(--line);padding:24px 20px;text-align:center;color:var(--muted)}
details{background:#fff;border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin:8px 0}
"""
COLORS = {"desk": "#3b5bdb", "lighting": "#f08c00", "audio": "#7048e8", "carry": "#2b8a3e"}


def e(value: object) -> str:
    return escape(str(value))


def money(value: float) -> str:
    return f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}"


def page(title: str, body: str, acc: Account | None = None, status: int = 200, heading: bool = True) -> HTMLResponse:
    count = sum(acc.cart.values()) if acc else 0
    who = (f'<a href="/account" id="account-link">{e(acc.name)}</a><a href="/logout">Log out</a>' if acc
           else '<a href="/login">Log in</a><a class="btn" href="/signup">Sign up</a>')
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} | Fernway</title><style>{CSS}</style></head>
<body><header><div class="bar"><a class="logo" href="/">fern<span>way</span></a>
<nav aria-label="Main"><a href="/shop">Shop</a><a href="/pricing">Pricing</a>
<a href="/cart" aria-label="Cart, {count} items">Cart <span class="count" id="cart-count">{count}</span></a>{who}</nav></div></header>
<main>{f"<h1>{e(title)}</h1>" if heading else ""}{body}</main>
<footer>Fernway is a staging demo for Verixa's Test Agent. Nothing here is real.</footer></body></html>""", status_code=status)


def product_card(p: Product) -> str:
    stock = '<span class="error">Sold out</span>' if p.stock == 0 else (
        f'<span class="muted">Only {p.stock} left</span>' if p.stock <= 5 else '<span class="muted">In stock</span>')
    return (f'<article class="card product" data-slug="{p.slug}"><div class="thumb" style="background:{COLORS[p.category]}" '
            f'aria-hidden="true">{e(p.name[0])}</div>{f"<span class=badge>{e(p.badge)}</span>" if p.badge else ""}'
            f'<h3><a href="/shop/{p.slug}">{e(p.name)}</a></h3><p class="muted">{e(CATEGORIES[p.category])} · ★ {p.rating}</p>'
            f'<div class="row"><span class="price">{money(p.price)}</span>{stock}</div></article>')


def message(text: str | None, ok: bool = False) -> str:
    if not text:
        return ""
    return f'<p class="notice" role="status">{e(text)}</p>' if ok else f'<p class="error" role="alert">{e(text)}</p>'
