# Webstore Overview & Selling From Left Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Count stems already promised on webstore and desk orders ("Booked"), sell only what is Left, and give staff a desk page showing In stock / Booked / In baskets / Left per item plus recent orders.

**Architecture:** A new `services/booked.py` computes Booked per store in a few batched queries (memoised per request). `services/stock.get_stock_qty` subtracts it, so every storefront check (badge, add-to-cart, checkout) sells from Left; checkout takes a global lock and re-reads Booked with locking reads. A desk Page `webstore-overview` reads one whitelisted method in `api/overview.py`.

**Tech Stack:** Frappe v16 / ERPNext 16, Python, desk Page (vanilla JS + frappe.ui), `frappe.utils.xlsxutils.make_xlsx`.

**Spec:** `docs/superpowers/specs/2026-11-25-webstore-overview-and-booked-stock-design.md`

## Global Constraints

- Webstore document = Quotation/Sales Order with `order_type = "Shopping Cart"`, OR `custom_webstore` set, OR (Sales Order) any line with `prevdoc_docname` pointing at a webstore Quotation.
- Undelivered stems per SO line = `max(0, (qty − delivered_qty) × conversion_factor)`.
- Webstore SO counts when draft or submitted, status not Closed/Completed/Cancelled; a **draft** stops counting once `delivery_date < today`.
- Desk SO (not a webstore document) counts only when **submitted**, status not Closed/Completed, and the line `warehouse` is in the store's warehouses. Desk drafts never count.
- Webstore Quotation counts when docstatus 0/1, status not Lost/Expired, not past `valid_till` (unless Ordered/Partially Ordered), minus what Sales Orders made from it hold (`allocation.held_by_orders`).
- Per store: a webstore document counts for store S when `custom_webstore = S` or `custom_webstore` is blank.
- Template lines: map to the variant whose attribute value equals the line's `custom_length` (only where the child doctype has that field); no length / no match → count against every variant of the template.
- Baskets never reduce Left. Left = `max(0, In stock − Booked)`.
- Only the storefront refuses; desk saves are never blocked by Booked.
- Stock Allocation on: no allocation row → 0; else `min(allocation remaining, Left)`.
- Page roles: Sales Manager, Sales User, System Manager. Target <2 s with ~300 items.
- Commits: author and committer `ghost-mann <iamaob8@protonmail.com>`, no Claude co-author line. Push to the `github` remote only when asked.
- Tests run on `webstore-test.localhost`: `bench --site webstore-test.localhost run-tests --app upande_webstore --module <module>` from `/home/austin/frappe-v16-bench`. 11 failures pre-exist on main (test_stock exact qty, test_shop_address ×4, test_portal_settings ×3, test_cart_page, test_install_fields, test_portal_orders); don't chase them.

## Review Focus

1. **Desk order from a webstore quotation with order_type changed** — must still count once (not zero, not twice). Test in Task 1.
2. **Partially delivered order** — only the undelivered remainder counts. Test in Task 1.
3. **Buyer re-adds stock they themselves already ordered** (the June case) — refused with Left = 0 and the badge says out of stock. Test in Task 2.
4. **Two stores sharing an item** — store A's stamped order doesn't reduce store B's Left; unstamped orders reduce both. Test in Task 1.
5. **Item with no Bin row / non-stock item** — no crash, non-stock items still always available. Test in Task 2.

---

### Task 1: Booked computation (`services/booked.py`)

**Files:**
- Create: `upande_webstore/services/booked.py`
- Create: `upande_webstore/tests/test_booked.py`
- Modify: `upande_webstore/services/settings.py` (add `store_warehouses`)

**Interfaces:**
- Consumes: `allocation.held_by_orders(quotation_name) -> {item_code: qty}`, `allocation.WEBSTORE_ORDER_TYPE`, `services.store.current_store()`.
- Produces:
  - `settings.store_warehouses(store_name: str | None) -> list[str]` — the store record's `warehouses` rows when non-empty, else Webstore Settings' rows; `None` → `get_warehouses()`.
  - `booked.booked_by_item(store: str | None = None, for_update: bool = False) -> dict[str, float]` — store defaults to `current_store().name` (or None if no store); memoised in `frappe.local.webstore_booked[store]` unless `for_update`.
  - `booked.booked_documents(store: str | None, item_code: str) -> list[dict]` — `{doctype, name, customer, qty, status, docstatus, delivery_date, stale}` per document contributing to that item, plus stale drafts (`stale=True`, qty they would hold).
  - `booked.clear_memo() -> None`.
  - `booked.is_webstore_document(doc_or_row) -> bool` per the Global Constraints rule (accepts dict with order_type/custom_webstore/name/doctype).

- [ ] **Step 1: Write the failing tests** in `test_booked.py` (IntegrationTestCase; build items with `make_test_product`, stock with `set_stock`, orders inserted directly as Administrator with `order_type`, `custom_webstore`, `delivery_date`, `items[].warehouse` set; `tearDown` → `frappe.db.rollback()` + `booked.clear_memo()`):
  - `test_webstore_draft_order_counts`: draft SO, Shopping Cart, 4600 of item, delivery tomorrow → `booked_by_item()[item] == 4600`.
  - `test_stale_draft_does_not_count`: same, delivery_date yesterday → item absent (or 0); `booked_documents` lists it with `stale=True`.
  - `test_partial_delivery_counts_remainder`: submitted webstore SO qty 100, set line `delivered_qty=40` via `db_set` → 60.
  - `test_closed_order_does_not_count`: submitted SO, `status` Closed → 0.
  - `test_desk_draft_ignored_desk_submitted_counts`: order_type "Sales", warehouse in store → draft 0, after submit = qty; with warehouse outside the store's list → 0.
  - `test_quotation_counts_until_ordered`: webstore Quotation 50 → 50; make SO from it via `erpnext.selling.doctype.quotation.quotation.make_sales_order`, set SO `order_type="Sales"`, insert as draft → total stays 50 (counted once via the SO's `prevdoc_docname`).
  - `test_expired_or_lost_quotation_ignored`: `valid_till` yesterday → 0; status Lost → 0.
  - `test_store_scoping`: two Webstore records A and B (reuse `delete_all_webstores` + create), order stamped A → `booked_by_item("A")` has it, `booked_by_item("B")` doesn't; unstamped order appears in both.
  - `test_template_line_maps_by_length`: only if `Sales Order Item` has `custom_length` (skipTest otherwise): template line with length "60cm" → counts on the 60cm variant only; blank length → counts on every variant.
  - `test_memo_and_for_update`: call twice → one result object reused; `for_update=True` bypasses memo and sees a newly inserted order.

- [ ] **Step 2: Run to verify they fail**

Run: `bench --site webstore-test.localhost run-tests --app upande_webstore --module upande_webstore.tests.test_booked`
Expected: FAIL — `ModuleNotFoundError: upande_webstore.services.booked`

- [ ] **Step 3: Implement `store_warehouses` and `booked.py`**

Three batched queries via `frappe.qb` (no `count(...)` strings — v16 rejects SQL functions in `fields=`): (a) Sales Order Item ⨝ Sales Order for docstatus<2 with the webstore rule or the desk-submitted-in-warehouse rule; (b) Quotation Item ⨝ Quotation for webstore quotations; (c) one `Sales Order Item` lookup for `prevdoc_docname in (quotation names)` to subtract holdings (generalise `held_by_orders` to many quotations, or call it per quotation if under ~50). With `for_update`, append `.for_update()` to (a) and (b). Template expansion: collect template codes, one `Item` query for `variant_of in templates`, one `Item Variant Attribute` query for their values; a line's `custom_length` read only if `frappe.get_meta(child).has_field("custom_length")`.

- [ ] **Step 4: Run tests to verify they pass**

Run: same command. Expected: all `test_booked` tests PASS.

- [ ] **Step 5: Commit**

```bash
git add upande_webstore/services/booked.py upande_webstore/services/settings.py upande_webstore/tests/test_booked.py
git -c user.name=ghost-mann -c user.email=iamaob8@protonmail.com commit -m "feat(stock): compute booked stems per store from open orders and quotations"
```

---

### Task 2: Storefront sells from Left

**Files:**
- Modify: `upande_webstore/services/stock.py` (`get_stock_qty`)
- Modify: `upande_webstore/api/cart.py:33-44` (`_validate_stock` message)
- Modify: `upande_webstore/api/checkout.py:108-123` (`_assert_available`)
- Modify: `upande_webstore/services/allocation.py` (export a lock that works when the Singles row is absent)
- Test: `upande_webstore/tests/test_stock.py`, `upande_webstore/tests/test_checkout.py`

**Interfaces:**
- Consumes: `booked.booked_by_item(store, for_update)`, `booked.clear_memo()`.
- Produces:
  - `stock.get_stock_qty(item_code: str, for_update: bool = False) -> float` — Left (non-allocation), `min(remaining, Left)` (allocation), templates = max over variants' Left.
  - `allocation.checkout_lock() -> None` — ensures the `tabSingles` row `('Webstore Settings', 'enable_stock_allocation')` exists (`insert ignore` with value from `get_single_value`, default 0), then `select … for update` on it. `_global_lock` becomes an alias.

- [ ] **Step 1: Write the failing tests**
  - `test_stock.py::test_left_subtracts_booked`: stock 4600, webstore draft SO 4600 (delivery tomorrow) → `get_stock_qty == 0`, `get_stock_info(...)["in_stock"] is False`.
  - `test_stock.py::test_left_partial`: stock 100, booked 30 → 70; Exact Quantity mode shows `qty == 70`.
  - `test_stock.py::test_baskets_do_not_reduce_left`: open Webstore Cart with 50 of item, stock 100 → 100.
  - `test_stock.py::test_no_bin_row`: item never stocked, booked 10 → 0, no exception.
  - `test_checkout.py::test_reorder_of_booked_stock_refused`: buyer checks out 4600 (all stock) as a Sales Order, then `cart.add_item(item, bunch)` raises `ValidationError` containing "not available in the requested quantity" (badge mode) — the June case.
  - `test_checkout.py::test_checkout_rechecks_left`: buyer A has 60 in cart; desk submits SO for 50 of 100 in a store warehouse; A's `place_order` raises "no longer available".
  - `test_checkout.py::test_desk_can_oversell`: desk SO for more than Left inserts and submits fine.

- [ ] **Step 2: Run to verify they fail**

Run: `bench --site webstore-test.localhost run-tests --app upande_webstore --module upande_webstore.tests.test_stock` and `... --module upande_webstore.tests.test_checkout`
Expected: the new tests FAIL (qty still equals bin qty).

- [ ] **Step 3: Implement**
  - `get_stock_qty`: `left = max(0, _bin_qty(code) − booked_by_item(None, for_update).get(code, 0))`.
  - `_validate_stock`: when the store's display mode may show numbers (reuse `allocation._may_show`), message "Only {0} left of {1}." else the existing message.
  - `_assert_available`: call `allocation.checkout_lock()` first, then `booked.clear_memo()`, then compare each line (summed per item_code across lines) to `get_stock_qty(code, for_update=True)`.

- [ ] **Step 4: Run all stock/cart/checkout/allocation suites**

Run: modules `test_booked`, `test_stock`, `test_cart`, `test_cart_variants`, `test_checkout`, `test_stock_allocation`, `test_catalog`, `test_variants`.
Expected: new tests PASS; no new failures beyond the pre-existing list.

- [ ] **Step 5: Commit**

```bash
git add upande_webstore/services/stock.py upande_webstore/services/allocation.py upande_webstore/api/cart.py upande_webstore/api/checkout.py upande_webstore/tests/test_stock.py upande_webstore/tests/test_checkout.py
git -c user.name=ghost-mann -c user.email=iamaob8@protonmail.com commit -m "feat(stock): the storefront sells only what is left after booked orders"
```

---

### Task 3: Overview API (`api/overview.py`)

**Files:**
- Create: `upande_webstore/api/overview.py`
- Create: `upande_webstore/tests/test_overview.py`

**Interfaces:**
- Consumes: `booked.booked_by_item`, `booked.booked_documents`, `settings.store_warehouses`.
- Produces (all `@frappe.whitelist()`, first line `frappe.only_for(("Sales Manager", "Sales User", "System Manager"))`):
  - `get_overview(store: str | None = None) -> dict` with keys
    `store, stores: [{name, title}], as_of, totals: {in_stock, booked, left, in_baskets, open_orders, open_baskets}, items: [{item_code, item_name, variant_of, length, in_stock, booked, in_baskets, left}], recent: [{doctype, name, customer, date, status, grand_total, currency}], stale_drafts: [{name, customer, delivery_date, qty}]`.
    Items = the store's published products' items (variants expanded for templates) ∪ items with booked > 0. Default store: first published Webstore by name. `recent` = last 20 webstore Quotations + Sales Orders for the store by `creation desc`.
  - `get_booked_documents(store: str, item_code: str) -> list[dict]` — passthrough.
  - `export_overview(store: str | None = None) -> None` — xlsx of `items` via `make_xlsx`, `frappe.response.filename = f"webstore-overview-{store}-{nowdate()}.xlsx"`, `type="binary"`.

- [ ] **Step 1: Write the failing tests**
  - `test_overview_numbers`: stock 4600, webstore SO 4600, open cart 200 → item row `{in_stock: 4600, booked: 4600, in_baskets: 200, left: 0}`; totals match sums.
  - `test_overview_permission`: a portal (Customer) user calling `get_overview` raises `frappe.PermissionError`.
  - `test_stale_draft_listed`: draft SO with past delivery date appears in `stale_drafts`, not in booked.
  - `test_export_returns_xlsx`: `frappe.response.type == "binary"` and filename ends `.xlsx`.

- [ ] **Step 2: Run to verify they fail** — `--module upande_webstore.tests.test_overview`, expected ImportError.

- [ ] **Step 3: Implement** — In stock per item in one Bin query over `store_warehouses(store)`; baskets in one Webstore Cart Item ⨝ Webstore Cart (status Open, webstore=store) query.

- [ ] **Step 4: Run tests to verify they pass.**

- [ ] **Step 5: Commit** — `feat(overview): api for booked, left and recent webstore orders`.

---

### Task 4: Desk page and workspace link

**Files:**
- Create: `upande_webstore/upande_webstore/page/__init__.py`, `page/webstore_overview/__init__.py`, `page/webstore_overview/webstore_overview.json`, `page/webstore_overview/webstore_overview.js`
- Modify: `upande_webstore/upande_webstore/workspace/upande_webstore/upande_webstore.json` (link card "Webstore Overview", `link_type: "Page"`, `link_to: "webstore-overview"`)
- Modify: `upande_webstore/workspace_sidebar/upande_webstore.json` (same link, first item)
- Test: `upande_webstore/tests/test_overview.py` (page record)

**Interfaces:**
- Consumes: Task 3 methods by dotted path `upande_webstore.api.overview.*`.
- Produces: Page `webstore-overview`, module "Upande Webstore", roles Sales Manager / Sales User / System Manager, title "Webstore Overview".

- [ ] **Step 1: Write the failing test** `test_page_installed`: after `frappe.reload_doc("upande_webstore", "page", "webstore_overview")`, Page `webstore-overview` exists with exactly those three roles; workspace JSON contains a link with `link_to == "webstore-overview"`.

- [ ] **Step 2: Run to verify it fails.**

- [ ] **Step 3: Build the page** — layout per spec: store select + "as of" + Refresh + Export (opens `/api/method/upande_webstore.api.overview.export_overview?store=…`); five number cards; search box; table sorted Booked desc, rows with `left == 0 && booked > 0` highlighted (use `--red-50`/`--red-600` desk tokens); clicking Booked opens a `frappe.ui.Dialog` listing `get_booked_documents` rows with `frappe.utils.get_form_link`; "Stale drafts" section (hidden when empty); "Recent orders" list. Numbers formatted with `format_number(v, null, 0)`.

- [ ] **Step 4: Verify**
  - Run `test_overview` → PASS; `test_workspace` → no new failures.
  - `bench --site webstore.localhost migrate` then open `http://webstore.localhost:8000/app/webstore-overview` as a Sales User (not Administrator) and confirm: numbers match the API, Booked dialog links open the orders, Export downloads an xlsx, works at phone width without horizontal scroll.

- [ ] **Step 5: Commit** — `feat(overview): Webstore Overview desk page`.

---

### Task 5: Release notes & live hand-off (no code)

- [ ] **Step 1:** Run the full suite once: `bench --site webstore-test.localhost run-tests --app upande_webstore`; confirm failures ⊆ the pre-existing list.
- [ ] **Step 2:** Write the deploy note in the final report: needs deploy + `bench migrate` on kaitet-group (Page record); after deploy, Athena on the `store` shows Left 0 while SAL-ORD-2026-05562 is open; the page should show 05562 as booked until 1 Dec, then stale if still draft.
- [ ] **Step 3:** Do **not** push or deploy without the user's go-ahead.
