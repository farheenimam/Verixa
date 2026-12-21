"""Fernway's page layout and look (T-087). Server-rendered HTML, no scripts: every journey works as plain links and forms.
Product pictures are inline SVG drawn in the chosen colour (--tone), so nothing is loaded from another site."""
from html import escape

from fastapi.responses import HTMLResponse

from store import CATEGORIES, Account, Product

CSS = """
:root{--ink:#16211b;--muted:#56635b;--line:#dde4de;--bg:#f5f7f5;--card:#fff;--brand:#1d5c42;--brand-d:#164833;--soft:#e4efe8;--sun:#f2b441;--ok:#1f7a4d;--bad:#b3261e;--r:14px}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg);min-height:100vh;display:flex;flex-direction:column}
a{color:var(--brand)}a:hover{color:var(--brand-d)}
:focus-visible{outline:3px solid var(--sun);outline-offset:2px;border-radius:6px}
h1,h2,h3{line-height:1.2;letter-spacing:-.015em;text-wrap:balance}h1{font-size:34px;margin:0 0 20px}h2{font-size:22px;margin:0 0 16px}h3{font-size:16px;margin:0}
.promo{background:var(--brand-d);color:#fff;text-align:center;font-size:14px;padding:7px 16px}
header{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid var(--line)}
.bar{max-width:1160px;margin:auto;display:flex;align-items:center;gap:20px;padding:12px 20px}
.logo{display:flex;align-items:center;gap:8px;font-weight:800;font-size:21px;letter-spacing:-.03em;text-decoration:none;color:var(--ink)}
nav{display:flex;gap:6px 18px;align-items:center;flex-wrap:wrap}header nav{margin-left:auto}nav a:not(.btn){color:var(--ink);text-decoration:none;font-weight:500}nav a:not(.btn):hover{color:var(--brand);text-decoration:underline;text-underline-offset:5px}
.count{display:inline-block;min-width:21px;padding:0 6px;border-radius:11px;background:var(--brand);color:#fff;font-size:12px;line-height:21px;text-align:center}
main{width:100%;max-width:1160px;margin:0 auto;padding:32px 20px 72px;flex:1}
section{margin-top:56px}
.hero{display:grid;grid-template-columns:1.05fr 1fr;border-radius:22px;overflow:hidden;background:var(--brand-d);color:#fff}
.hero>div{padding:56px 44px;align-self:center}.hero h1{font-size:clamp(34px,4.6vw,52px);letter-spacing:-.03em;line-height:1.06}.hero p{font-size:18px;max-width:46ch;color:#d5e5dc}.hero svg{width:100%;height:100%;min-height:300px;display:block}
.btn{display:inline-flex;justify-content:center;align-items:center;border:1px solid transparent;border-radius:10px;padding:10px 18px;font:600 15px/1.4 system-ui,sans-serif;background:var(--brand);color:#fff;cursor:pointer;text-decoration:none;transition:background .15s}
.btn:hover{background:var(--brand-d);color:#fff}.btn.light{background:#fff;color:var(--brand-d)}.btn.light:hover{background:var(--soft)}
.btn.ghost{background:#fff;color:var(--brand);border-color:var(--line)}.btn.ghost:hover{background:var(--soft)}.btn.clear{background:transparent;color:#fff;border-color:#7fa693}.btn.clear:hover{background:var(--brand)}
.btn.small{padding:6px 12px;font-size:14px}.btn.wide{width:100%}.btn.danger{background:#fff;color:var(--bad);border-color:#e6c3c0}.btn.danger:hover{background:#fbeeed}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:20px}
.three{grid-template-columns:repeat(3,minmax(0,1fr))}.two{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:24px;align-items:start}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:20px}.card>h2{font-size:18px}
.product{padding:0;overflow:hidden;position:relative;display:flex;flex-direction:column;transition:border-color .15s,box-shadow .15s}.product:hover{border-color:#aebfb4;box-shadow:0 8px 24px rgba(22,33,27,.09)}
.product .info{padding:16px;display:grid;gap:6px;flex:1;align-content:start}.product h3 a{color:var(--ink);text-decoration:none}.product h3 a::after{content:"";position:absolute;inset:0}
.product .row{justify-content:space-between;margin-top:4px}
.pic{display:block;width:100%;background:var(--tint,#e9efea)}.pic svg{display:block;width:100%;height:auto}
.badge{display:inline-block;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;background:var(--sun);color:#3a2700}.product .badge{position:absolute;top:12px;left:12px}
.dots{display:flex;gap:5px}.dots i{width:13px;height:13px;border-radius:50%;border:1px solid rgba(0,0,0,.18)}
.muted{color:var(--muted)}small,.muted.s{font-size:14px}.price{font-weight:700;font-size:18px;font-variant-numeric:tabular-nums}.stars{color:#9a6400;letter-spacing:1px}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.end{align-items:flex-end}
p.error,p.notice{padding:12px 16px;border-radius:10px;font-weight:600;margin:0 0 20px}p.error{color:var(--bad);background:#fbeeed}p.notice{color:var(--ok);background:#e5f3ea}span.error{color:var(--bad);font-weight:600;font-size:14px}
form.stack{display:grid;gap:14px}.narrow{max-width:460px}label{display:grid;gap:5px;font-weight:600;font-size:14px}
input,select,textarea{font:400 16px/1.4 system-ui,sans-serif;color:var(--ink);padding:10px 12px;border:1px solid #b9c5bd;border-radius:9px;background:#fff;width:100%}textarea{min-height:92px;resize:vertical}
input[type=radio],input[type=checkbox]{width:18px;height:18px;padding:0;accent-color:var(--brand);margin:0}input[type=number]{width:86px}.check{display:flex;align-items:center;gap:8px}
.filters{display:grid;grid-template-columns:2fr 1fr 1fr 110px;gap:14px;align-items:end;margin-bottom:22px}.filters .last{grid-column:1/-1;display:flex;gap:16px;align-items:center;justify-content:space-between;flex-wrap:wrap}
table{width:100%;border-collapse:collapse}td,th{padding:12px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}th{font-size:14px;color:var(--muted);font-weight:600}tbody tr:last-child>*{border-bottom:0}
.wide-table{overflow-x:auto}.item{display:flex;gap:14px;align-items:center;min-width:210px}.item .pic{width:84px;flex:none;border-radius:9px;overflow:hidden}
.sum td,.sum th{padding:8px 0;font-variant-numeric:tabular-nums}.sum td:last-child,.sum th:last-child{text-align:right}.sum th{font-size:18px;color:var(--ink);border-bottom:0;padding-top:14px}
.steps{display:flex;gap:8px;margin:0 0 24px;padding:0;flex-wrap:wrap}.steps li{list-style:none;padding:6px 14px;border-radius:999px;background:#e6ebe7;color:var(--muted);font-weight:600;font-size:14px}.steps li[aria-current]{background:var(--brand);color:#fff}
fieldset{border:0;padding:0;margin:0;min-width:0}legend{font-weight:600;font-size:14px;padding:0;margin-bottom:8px}
.crumbs{font-size:14px;margin-bottom:18px;color:var(--muted)}
.pdp{display:grid;grid-template-columns:1.15fr 1fr;gap:40px;align-items:start}.gallery{display:grid;grid-template-columns:1fr 1fr;gap:14px}.gallery figure{margin:0;border-radius:var(--r);overflow:hidden;border:1px solid var(--line);background:#fff}.gallery figure:first-child{grid-column:1/-1}.gallery figcaption{font-size:13px;color:var(--muted);padding:8px 12px}
.buy{display:grid;gap:20px}.buy .big{font-size:28px}.buy p{margin:0}
.swatches{display:flex;gap:10px;flex-wrap:wrap}.swatches label,.sizes label{position:relative;cursor:pointer;font-weight:500}
.swatches input,.sizes input{position:absolute;opacity:0;inset:0;width:100%;height:100%;cursor:pointer}
.swatches span{display:flex;align-items:center;gap:8px;padding:7px 13px 7px 8px;border:1px solid #b9c5bd;border-radius:999px;background:#fff}.swatches i{width:22px;height:22px;border-radius:50%;border:1px solid rgba(0,0,0,.2)}
.sizes{display:grid;gap:8px}.sizes span{display:flex;justify-content:space-between;gap:12px;padding:11px 14px;border:1px solid #b9c5bd;border-radius:10px;background:#fff}
.swatches input:checked+span,.sizes input:checked+span{border-color:var(--brand);box-shadow:inset 0 0 0 1px var(--brand);background:var(--soft)}
.swatches input:focus-visible+span,.sizes input:focus-visible+span{outline:3px solid var(--sun);outline-offset:2px}
.plain{list-style:none;margin:0;display:grid;gap:8px}.plain:not(.card){padding:0}.ticks li{padding-left:26px;position:relative}.ticks li::before{content:"";position:absolute;left:4px;top:7px;width:6px;height:11px;border:solid var(--ok);border-width:0 2px 2px 0;transform:rotate(42deg)}
.bars{display:grid;gap:6px;font-size:14px}.bars div{display:grid;grid-template-columns:44px 1fr 24px;gap:10px;align-items:center}.bars b{height:8px;border-radius:4px;background:linear-gradient(var(--sun),var(--sun)) no-repeat #e6ebe7}
.reviews{display:grid;grid-template-columns:300px minmax(0,1fr);gap:28px;align-items:start}.review p{margin:6px 0 0}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.tile{border-radius:var(--r);overflow:hidden;border:1px solid var(--line);background:#fff;text-decoration:none;color:var(--ink);font-weight:600}.tile>span:last-child{display:block;padding:12px 16px}.tile:hover{border-color:var(--brand)}
blockquote{margin:0}blockquote footer{all:unset;display:block;margin-top:10px;color:var(--muted);font-size:14px}
details{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:8px 0}summary{cursor:pointer;font-weight:600}details p{margin:8px 0 0;color:var(--muted);max-width:65ch}
.track{display:grid;grid-template-columns:repeat(4,1fr);margin:0 0 24px;padding:0;list-style:none;font-size:14px;color:var(--muted)}.track li{border-top:4px solid #dbe2dd;padding-top:8px}.track .done{border-color:var(--brand);color:var(--ink);font-weight:600}
nav[aria-label=Pages]{margin-top:28px;justify-content:center}nav[aria-label=Pages] a{min-width:42px;text-align:center;padding:8px 12px;border:1px solid var(--line);border-radius:9px;background:#fff}nav[aria-label=Pages] a[aria-current]{background:var(--brand);color:#fff;border-color:var(--brand)}
.empty{text-align:center;padding:48px 20px}
body>footer{border-top:1px solid var(--line);background:#fff;color:var(--muted);font-size:14px}body>footer>div{max-width:1160px;margin:auto;padding:28px 20px;display:flex;gap:16px 40px;flex-wrap:wrap;justify-content:space-between}
.pdp .buy{position:sticky;top:84px}.feature{display:grid;grid-template-columns:64px 1fr;gap:16px;align-items:start}.feature svg{width:64px;height:64px}.feature p{margin:4px 0 0;color:var(--muted);font-size:15px}
.set{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) 240px;gap:20px;align-items:center}.set .pic{border-radius:10px;overflow:hidden}.set a{font-weight:600}
.sort{display:flex;gap:14px;font-size:14px;margin-bottom:12px}.sort a[aria-current]{color:var(--ink);font-weight:700;text-decoration:none}
.meter{height:8px;border-radius:4px;background:#e6ebe7;overflow:hidden;margin:6px 0 16px}.meter i{display:block;height:100%;background:var(--brand)}.freeship{font-size:14px;font-weight:600;margin:0}
.qa dt{font-weight:600}.qa dd{margin:4px 0 0;color:var(--muted)}.qa div+div{border-top:1px solid var(--line);margin-top:14px;padding-top:14px}.qa{margin:0}
@media(max-width:640px){.cart thead{display:none}.cart,.cart tbody{display:block}.cart tr{display:grid;grid-template-columns:1fr auto;gap:10px 12px;padding:16px 0;border-bottom:1px solid var(--line)}.cart tr:last-child{border-bottom:0}.cart td{border:0;padding:0}.cart td:first-child{grid-column:1/-1}.cart td:nth-child(2){display:none}.cart td:nth-child(4){font-weight:700;align-self:center}.cart td:last-child{grid-column:1/-1;display:flex;gap:10px}.cart td:last-child form{margin:0!important}}
@media(max-width:880px){.pdp .buy{position:static}.set{grid-template-columns:1fr 1fr}.three{grid-template-columns:repeat(auto-fill,minmax(250px,1fr))}.hero,.pdp,.two,.reviews{grid-template-columns:minmax(0,1fr)}.hero>div{padding:36px 24px}.tiles{grid-template-columns:1fr 1fr}.filters{grid-template-columns:1fr 1fr}.bar{flex-wrap:wrap}header{position:static}header nav{margin-left:0}section{margin-top:44px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
"""
TINTS = {"desk": "#e8ece4", "lighting": "#f7eed8", "audio": "#e6eaf0", "carry": "#efe8e0"}
LEAF = ('<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true"><path d="M4 22C3 10 10 3 23 3c0 13-7 19-16 17" fill="#1d5c42"/>'
        '<path d="M4 23C8 16 12 12 18 8" stroke="#fff" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>')

# One drawing per product on a 400 x 300 board. var(--tone) is the product's colour.
SHADOW = '<ellipse cx="200" cy="252" rx="{rx}" ry="9" fill="#16211b" opacity=".12"/>'
KEYS = "".join(f'<rect x="{128 + c * 13}" y="{143 + r * 13}" width="10" height="10" rx="2" fill="#fff"/>' for r in range(3) for c in range(9))
ART = {
    "felt-desk-mat": '<rect width="400" height="300" fill="#d9b98c"/><path d="M0 72h400M0 150h400M0 228h400" stroke="#c9a675" stroke-width="2"/>'
                     '<rect x="45" y="66" width="318" height="184" rx="12" fill="#16211b" opacity=".16"/><rect x="40" y="58" width="318" height="184" rx="12" fill="var(--tone)"/>'
                     '<rect x="47" y="65" width="304" height="170" rx="8" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="1.6" stroke-dasharray="6 5"/>'
                     '<rect x="120" y="135" width="131" height="54" rx="7" fill="#e3e6e4"/>' + KEYS +
                     '<rect x="273" y="138" width="32" height="48" rx="16" fill="#f7f8f7"/><path d="M289 145v11" stroke="#9aa59e" stroke-width="2.5" stroke-linecap="round"/>'
                     '<rect x="62" y="82" width="42" height="58" rx="3" fill="#fff"/><path d="M69 95h28M69 105h28M69 115h18" stroke="#b9c5bd" stroke-width="2"/>'
                     '<circle cx="322" cy="96" r="21" fill="#fff"/><circle cx="322" cy="96" r="15" fill="#5b3a26"/><path d="M341 88q13 8 0 17" stroke="#fff" stroke-width="5" fill="none"/>',
    "oak-monitor-stand": SHADOW.format(rx=140) + '<rect x="110" y="62" width="180" height="108" rx="8" fill="#2b3530"/><rect x="118" y="70" width="164" height="92" rx="3" fill="#8fb5a3"/><path d="M190 170h20v22h-20z" fill="#2b3530"/>'
                         '<rect x="62" y="190" width="276" height="16" rx="5" fill="#c78f4f"/><path d="M76 206h18v44H76zM306 206h18v44h-18z" fill="#a87238"/><path d="M80 197h110M220 200h90" stroke="#a87238" stroke-width="1.6"/><rect x="130" y="238" width="140" height="11" rx="4" fill="#dfe4e0"/>',
    "cable-tidy-kit": SHADOW.format(rx=120) + '<path d="M70 110c60-60 90 60 150 10s70 20 110-20" stroke="#38423c" stroke-width="9" fill="none" stroke-linecap="round"/><path d="M70 170c60-40 100 40 150 0s80 20 110 0" stroke="#1d5c42" stroke-width="9" fill="none" stroke-linecap="round"/>'
                      '<rect x="176" y="88" width="36" height="104" rx="9" fill="#e9a13b"/><path d="M186 100v80" stroke="#fff" stroke-opacity=".6" stroke-width="3"/><rect x="92" y="212" width="60" height="32" rx="16" fill="#38423c"/><rect x="170" y="212" width="60" height="32" rx="16" fill="#e9a13b"/><rect x="248" y="212" width="60" height="32" rx="16" fill="#1d5c42"/>',
    "halo-desk-lamp": '<circle cx="200" cy="112" r="98" fill="#ffe9ad" opacity=".75"/>' + SHADOW.format(rx=80) + '<circle cx="200" cy="112" r="62" fill="none" stroke="#2b3530" stroke-width="20"/><circle cx="200" cy="112" r="62" fill="none" stroke="#fff3cd" stroke-width="10"/><path d="M200 184v54" stroke="#2b3530" stroke-width="10"/><rect x="148" y="236" width="104" height="14" rx="7" fill="#2b3530"/>',
    "glow-light-strip": '<rect x="72" y="52" width="256" height="164" rx="26" fill="#ffd36e" opacity=".5"/><rect x="86" y="66" width="228" height="136" rx="14" fill="#ffc343"/><rect x="98" y="76" width="204" height="116" rx="8" fill="#2b3530"/><rect x="106" y="84" width="188" height="100" rx="3" fill="#4d6a5d"/><path d="M190 202h20v36h-20z" fill="#2b3530"/><rect x="150" y="236" width="100" height="12" rx="6" fill="#2b3530"/>',
    "clip-reading-light": SHADOW.format(rx=110) + '<path d="M90 236l110-22 110 22v14l-110-18-110 18z" fill="#fff" stroke="#9aa59e" stroke-width="2"/><path d="M236 72l-118 128h150z" fill="#ffe08a" opacity=".6"/><path d="M296 226c30-60 0-130-54-152" stroke="#2b3530" stroke-width="8" fill="none"/><rect x="204" y="54" width="54" height="24" rx="12" fill="#1d5c42" transform="rotate(20 231 66)"/><rect x="280" y="216" width="30" height="26" rx="5" fill="#1d5c42"/>',
    "studio-headphones": SHADOW.format(rx=100) + '<path d="M112 168v-20c0-122 176-122 176 0v20" stroke="var(--tone)" stroke-width="17" fill="none"/><path d="M134 92c30-36 102-36 132 0" stroke="#fff" stroke-opacity=".28" stroke-width="5" fill="none"/><rect x="90" y="150" width="48" height="86" rx="22" fill="var(--tone)"/><rect x="262" y="150" width="48" height="86" rx="22" fill="var(--tone)"/><rect x="128" y="158" width="20" height="70" rx="10" fill="#1f2422"/><rect x="252" y="158" width="20" height="70" rx="10" fill="#1f2422"/><circle cx="108" cy="193" r="7" fill="#f2b441"/>',
    "mini-speaker": SHADOW.format(rx=90) + '<rect x="122" y="82" width="156" height="166" rx="34" fill="#1d5c42"/><circle cx="200" cy="172" r="52" fill="#164833"/><circle cx="200" cy="172" r="35" fill="#2f7a5a"/><circle cx="200" cy="172" r="13" fill="#e4efe8"/><circle cx="200" cy="104" r="6" fill="#f2b441"/><path d="M160 82c0-30 80-30 80 0" stroke="#a87238" stroke-width="8" fill="none"/>',
    "usb-desk-microphone": SHADOW.format(rx=80) + '<rect x="164" y="48" width="72" height="128" rx="36" fill="#2b3530"/><path d="M172 78h56M172 94h56M172 110h56" stroke="#7d8c84" stroke-width="4"/><rect x="164" y="124" width="72" height="9" fill="#f2b441"/><path d="M146 116v26c0 72 108 72 108 0v-26" stroke="#7d8c84" stroke-width="8" fill="none"/><path d="M200 196v42" stroke="#7d8c84" stroke-width="9"/><rect x="146" y="236" width="108" height="14" rx="7" fill="#2b3530"/>',
    "wool-laptop-sleeve": SHADOW.format(rx=130) + '<rect x="78" y="56" width="244" height="20" rx="8" fill="#c3cac6"/><rect x="70" y="68" width="260" height="182" rx="14" fill="var(--tone)"/><path d="M70 82c0-8 6-14 14-14h232c8 0 14 6 14 14v28L200 158 70 110z" fill="#fff" fill-opacity=".17"/><rect x="78" y="76" width="244" height="166" rx="9" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="1.6" stroke-dasharray="6 5"/><circle cx="200" cy="144" r="7" fill="#c78f4f"/>',
    "commuter-backpack": SHADOW.format(rx=100) + '<path d="M176 56c0-28 48-28 48 0" stroke="#1f2422" stroke-width="9" fill="none"/><rect x="118" y="52" width="164" height="198" rx="40" fill="var(--tone)"/><path d="M118 112h164" stroke="#fff" stroke-opacity=".35" stroke-width="3"/><rect x="138" y="146" width="124" height="86" rx="15" fill="#16211b" fill-opacity=".22"/><path d="M150 166h100" stroke="#f2b441" stroke-width="4" stroke-linecap="round"/><rect x="180" y="80" width="40" height="17" rx="4" fill="#c78f4f"/>',
    "tech-pouch": SHADOW.format(rx=110) + '<path d="M150 90V46M176 90V56" stroke="#38423c" stroke-width="7"/><rect x="142" y="34" width="16" height="22" rx="3" fill="#9aa59e"/><rect x="224" y="52" width="44" height="44" rx="7" fill="#fff" stroke="#9aa59e" stroke-width="2"/><rect x="82" y="84" width="236" height="166" rx="24" fill="#a87238"/><path d="M100 118h200" stroke="#5b3a26" stroke-width="6" stroke-linecap="round" stroke-dasharray="4 7"/><rect x="286" y="110" width="12" height="34" rx="5" fill="#f2b441"/><rect x="112" y="156" width="176" height="72" rx="13" fill="#8c5a28"/>',
}
FELT = ('<svg viewBox="0 0 400 300" role="img" aria-label="Close view of the wool felt and cork base"><defs><pattern id="felt" width="22" height="22" patternUnits="userSpaceOnUse">'
        '<path d="M2 5l7 3M13 3l5-2M4 16l5-4M14 13l6 4M10 20l4-1" stroke="#fff" stroke-opacity=".3" stroke-width="1.4"/><path d="M8 2l3 5M17 8l-4 3M2 11l3 2" stroke="#000" stroke-opacity=".2" stroke-width="1.4"/></pattern></defs>'
        '<rect width="400" height="300" fill="#c99b63"/><path d="M0 0h400v170L0 250z" fill="var(--tone)"/><path d="M0 0h400v170L0 250z" fill="url(#felt)"/><path d="M0 236l400-80" stroke="#fff" stroke-opacity=".6" stroke-width="2.5" stroke-dasharray="11 8"/></svg>')


FEATURES = [  # the desk mat's three reasons, each with a small drawing
    ("Quieter typing", "Dense felt takes the knock out of every key press.",
     '<rect x="12" y="26" width="40" height="18" rx="4" fill="#1d5c42"/><path d="M18 32h28M18 38h28" stroke="#fff" stroke-width="3" stroke-dasharray="4 3"/><path d="M24 18q8-7 16 0" stroke="#f2b441" stroke-width="3" fill="none" stroke-linecap="round"/>'),
    ("Warm on your wrists", "Wool stays comfortable on a cold desk, all year.",
     '<path d="M16 46V30q0-14 16-14t16 14v16z" fill="#b0593a"/><path d="M24 12q-4-4 0-8M32 12q-4-4 0-8M40 12q-4-4 0-8" stroke="#f2b441" stroke-width="3" fill="none" stroke-linecap="round"/>'),
    ("Stays where you put it", "A natural cork base grips the desk without glue.",
     '<rect x="8" y="24" width="48" height="9" rx="3" fill="#6f8463"/><rect x="8" y="33" width="48" height="9" rx="3" fill="#c99b63"/><path d="M4 48h56" stroke="#1d5c42" stroke-width="4" stroke-linecap="round"/>')]


def features() -> str:
    return '<section><h2>Why felt</h2><div class="grid three">' + "".join(
        f'<div class="card feature"><svg viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="14" fill="#e4efe8"/>{art}</svg><div><h3>{t}</h3><p>{d}</p></div></div>'
        for t, d, art in FEATURES) + "</div></section>"


def e(value: object) -> str:
    return escape(str(value))


def money(value: float) -> str:
    return f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}"


def stars(n: float) -> str:
    full = round(n)
    return f'<span class="stars" aria-hidden="true">{"★" * full}{"☆" * (5 - full)}</span>'


def picture(p: Product, tone: str = "") -> str:
    tone = tone or (p.colors[0][2] if p.colors else "#1d5c42")
    return (f'<span class="pic" style="--tint:{TINTS[p.category]};--tone:{tone}"><svg viewBox="0 0 400 300" aria-hidden="true">{ART[p.slug]}</svg></span>')


def gallery(p: Product) -> str:
    """The product in the chosen colour. The desk mat also shows its felt up close and its sizes to scale."""
    more = ""
    if p.slug == "felt-desk-mat":
        rects = "".join(  # to scale, from one shared corner
            f'<rect class="z-{k}" x="30" y="{235 - h * 3.4:.0f}" width="{w * 3.4:.0f}" height="{h * 3.4:.0f}"/>'
            f'<text x="{24 + w * 3.4:.0f}" y="{249 - h * 3.4:.0f}" text-anchor="end" font-size="12" fill="#16211b" stroke="none">{w} x {h} cm</text>'
            for k, w, h in (("xl", 100, 45), ("l", 80, 40), ("m", 60, 30)))
        more = (f'<figure>{FELT}<figcaption>4 mm merino felt on natural cork</figcaption></figure><figure><svg viewBox="0 0 400 300" role="img" '
                f'aria-label="The three sizes compared" fill="#fff" stroke="#9aa59e" stroke-width="2">{rects}</svg>'
                '<figcaption>The three sizes, to scale. Yours is filled in</figcaption></figure>')
    return f'<div class="gallery"><figure>{picture(p, "var(--pick)")}</figure>{more}</div>'


def picker_css(p: Product) -> str:
    """The picture follows the chosen options without a script."""
    if not p.colors:
        return ""
    rules = f".pdp{{--pick:{p.colors[0][2]};--tone:var(--pick)}}" + "".join(
        f".pdp:has([name=color][value={i}]:checked){{--pick:{hex_}}}" for i, _, hex_ in p.colors)
    return "<style>" + rules + "".join(
        f".pdp:has([name=size][value='{i}']:checked) .z-{i}{{fill:var(--pick);fill-opacity:.55}}" for i, _, _ in p.sizes) + "".join(  # the headline price follows the size
        f"{'' if n == 0 else '.p-' + i + '{display:none}'}.pdp:has([name=size][value='{i}']:checked) [class^=p-]:not(.p-{i}){{display:none}}"
        f".pdp:has([name=size][value='{i}']:checked) .p-{i}{{display:inline}}" for n, (i, _, _) in enumerate(p.sizes)) + "</style>"


def page(title: str, body: str, acc: Account | None = None, status: int = 200, heading: bool = True) -> HTMLResponse:
    count = sum(acc.cart.values()) if acc else 0
    who = (f'<a href="/account" id="account-link">{e(acc.name)}</a><a href="/logout">Log out</a>' if acc
           else '<a href="/login">Log in</a><a class="btn small" href="/signup">Sign up</a>')
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} | Fernway</title><style>{CSS}</style></head>
<body><div class="promo">New here? Code WELCOME10 takes 10% off your order</div>
<header><div class="bar"><a class="logo" href="/">{LEAF}fernway</a>
<nav aria-label="Main"><a href="/shop">Shop</a><a href="/pricing">Pricing</a><a href="/support">Help</a>
<a href="/cart" aria-label="Cart, {count} items">Cart <span class="count" id="cart-count">{count}</span></a>{who}</nav></div></header>
<main>{f"<h1>{e(title)}</h1>" if heading else ""}{body}</main>
<footer><div><span>Fernway is a staging demo for Verixa's Test Agent. Nothing here is real.</span>
<nav aria-label="Footer"><a href="/shop">Products</a><a href="/pricing">Plans</a><a href="/support">Contact</a></nav></div></footer></body></html>""", status_code=status)


def product_card(p: Product) -> str:
    stock = '<span class="error">Sold out</span>' if p.stock == 0 else (
        f'<span class="muted s">Only {p.stock} left</span>' if p.stock <= 5 else '<span class="muted s">In stock</span>')
    dots = f'<span class="dots" aria-hidden="true">{"".join(f"<i style=background:{c[2]}></i>" for c in p.colors)}</span>' if p.colors else ""
    more = "From " if p.sizes else ""
    return (f'<article class="card product" data-slug="{p.slug}">{picture(p)}{f"<span class=badge>{e(p.badge)}</span>" if p.badge else ""}'
            f'<div class="info"><h3><a href="/shop/{p.slug}">{e(p.name)}</a></h3><span class="muted s">{e(CATEGORIES[p.category])} · {p.rating} out of 5</span>{dots}'
            f'<div class="row"><span class="price">{more}{money(p.price)}</span>{stock}</div></div></article>')


def message(text: str | None, ok: bool = False) -> str:
    if not text:
        return ""
    return f'<p class="notice" role="status">{e(text)}</p>' if ok else f'<p class="error" role="alert">{e(text)}</p>'
