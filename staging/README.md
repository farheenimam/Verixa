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
