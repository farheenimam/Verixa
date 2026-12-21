# Demo Shop (staging app and test repo, T-018)

The app the Test Agent tests against. It runs locally (D-017), never in production.

- `shop/app.py`: pages (home, login, products, cart, checkout) and a JSON API (`/api/health`, `/api/version`, login,
  products, cart, checkout). State is in memory. Demo account: `demo@shop.test` / `shop-demo-pass` (staging only).
- `tests/playwright/*.spec.ts`: 7 navigation and checkout tests. `tests/postman/demo-shop.postman_collection.json`:
  8 API requests with test scripts. Both pass Verixa's Test Library checks, so they can be uploaded as-is.

Run the shop:

    .venv\Scripts\python.exe -m uvicorn app:app --app-dir staging/shop --port 8030

Run its browser tests by hand (uses the Playwright already installed in tests/e2e):

    cd tests/e2e
    set NODE_PATH=%CD%\node_modules
    set STAGING_BASE_URL=http://localhost:8030
    npx playwright test -c ../../staging/tests

Settings: `SHOP_COMMIT` is the commit `/api/version` reports (the deployment_pending check, T-043, compares it with
a PR's head). `SHOP_BUGS=cart_total,checkout_500` switches on known bugs, so the runners can be checked against real
failures. Verified by `scripts/verify/T-018.py`.

# Fernway (startup demo store, T-087)

A second, larger staging app in the style of a real startup's store, for demos and for checking the Test Agent on
journeys a customer actually takes. The Demo Shop above stays the runners' small fixture and is not changed.

- `startup/app.py` (pages and JSON API), `startup/store.py` (catalog, accounts, carts, coupons, orders; in memory, a
  restart starts clean), `startup/ui.py` (server-rendered HTML, no scripts: every journey works with plain links and forms).
- Product options: colour and size on the desk mat, sleeve, headphones and backpack. The picture follows the choice, a larger size
  costs more, and each option is its own cart line. Product pictures are SVG drawn in `startup/ui.py`.
- Desk mat page: the price follows the size, a three-product desk set, reviews sorted by rating, questions and answers.
- Also: free shipping progress in the cart, price and stock filters, save for later, remove a coupon, cancel an order (its stock comes back), buy again, change name and
  password, an email when a sold out product is back, and a help form with a reference.
- Pages: landing (hero, categories, featured, testimonials, FAQ, newsletter), pricing (Free, Pro, Team), sign up, log in,
  shop (search, category, sort, pages of six), product pages with reviews, cart with coupons (`WELCOME10` 10% off,
  `SAVE15` $15 off from $100), a 3-step checkout (address and shipping, review with 8% tax, confirmation; standard
  shipping free from $75), account with orders and plan.
- API under `/api`: health, version, categories, products (q, category, sort, page, per_page), auth (signup, login),
  me, cart items, coupon, saved, checkout, orders (cancel, again), back-in-stock, support, subscribe, newsletter. A token from login or signup goes in
  `Authorization: Bearer ...`. Another account's order is never shown (404).
- Demo account (staging only, not a secret): `demo@fernway.test` / `fernway-demo-1`.
- Tests: `startup/tests/playwright/*.spec.ts` hold 49 TypeScript journeys; `startup/tests/postman/fernway.postman_collection.json`
  holds 38 API requests, each with a test script. Every run signs up its own shopper, so runs never share a cart. Both
  pass Verixa's Test Library checks and can be uploaded as they are.

Run Fernway:

    .venv\Scripts\python.exe -m uvicorn app:app --app-dir staging/startup --port 8040

Settings: `SHOP_COMMIT` is the commit `/api/version` reports (deployment_pending check, T-043).
`SHOP_BUGS=coupon_twice,search_case,stock_oversell,checkout_500,option_price,filter_stock,cancel_stock` switches on known bugs: the coupon is taken off twice,
search only matches the exact case, the cart accepts more than is in stock, placing an order answers 500, a larger
size is charged at the small price, "In stock only" still lists sold out products, and a cancelled order does not give its stock
back. With the first six on, exactly 10 of the 49 journeys and 13 of the 38 requests fail, and Verixa classifies each as a real bug by a rule.

Verified by `scripts/verify/T-087.py`: the pages and API with their negative cases, the Test Library checks, the
collection through Verixa's Newman runner, the journeys through Verixa's Playwright runner, the known bugs caught and
classified, and the deployment_pending check reading Fernway's commit.
