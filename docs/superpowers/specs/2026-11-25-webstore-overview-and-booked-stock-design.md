# Webstore Overview page and selling from "Left"

Date: 2026-11-25. Asked for by James (Upande) for the Karen Roses store on kaitet-group.

## Why

On 24–25 Nov a Karen Roses buyer (June, The Floral Boutique Ltd) ordered all 4,600
Athena stems in Grade B (SAL-ORD-2026-05562, draft), then the next morning put the same
4,600 back in a basket. The store still showed Athena "in stock" because it only looks at
physical stock (Bin `actual_qty`), and a webstore order does not change that until a
Delivery Note moves the stems. Nobody on the sales side saw the first order land
(notification emails were blank; now set on live).

Two outcomes are wanted:

1. **Everyone working the store** (Daisy Kotut, June, James, Wilfred, Austin, and staff on
   other farms using the app) can open one screen and see, per variety, what is in the
   store's warehouses, what is already booked, what sits in baskets, and what is left — plus
   the latest orders.
2. **The store sells from Left**, so stems already booked cannot be ordered a second time.

## Goals

- A desk Page "Webstore Overview" in upande_webstore, linked from the Upande Webstore
  workspace, readable by the roles that see that workspace (Sales Manager, Sales User,
  System Manager).
- Per item row: In stock · Booked · In baskets · Left, with each Booked number clickable to
  the documents that make it up. Recent webstore orders/quotations list (status, customer,
  date, total, link). Excel export of the item table.
- One shared function computes Left; the catalogue badge/quantity, add-to-cart / update-qty
  check and checkout check all use it.

## Non-goals

- No change to ERPNext stock reservation or Bin values. No Stock Reservation Entries.
- Baskets do **not** hold stock: an open cart is shown for information only and does not
  reduce Left (otherwise one idle basket would block everyone).
- No new notification types (checkout email already exists, `notification_emails`).
- No pricing work (the 0 / 0.001 KES Standard Selling prices are a separate data problem).

## Anti-goals

- The store must not show more than Left anywhere a buyer can see a number or a badge.
- Staff on the desk must never be blocked by this — desk orders may go past Left; only the
  storefront refuses.
- The dashboard must not be slow enough that people stop opening it (target: <2 s on
  kaitet-group with ~300 published items).

## Definitions

For a store (its warehouse list as resolved by `get_warehouses()`; a store record's
non-empty table overrides Webstore Settings):

- **In stock** = sum of Bin `actual_qty` over the store's warehouses (today's `_bin_qty`).
- **Booked** = stems promised but not yet delivered, per item, from:
  - Webstore **Sales Orders** (`order_type = "Shopping Cart"`), draft or submitted, not
    Closed/Completed/Cancelled: `stock_qty − delivered_qty × conversion_factor` per line,
    floored at 0.
  - **Submitted desk Sales Orders** (any order type) whose line `warehouse` is one of the
    store's warehouses: same undelivered formula. (So Grade B sold on the desk is not sold
    again online.) Desk **drafts** are not counted — they are often scratch work.
  - Webstore **Quotations**, draft or submitted, not Lost/Expired/past `valid_till`, minus
    what Sales Orders made from them already hold (same rule as
    `allocation.wanted` / `held_by_orders`), so a converted quote is not counted twice.
- **In baskets** = sum of `Webstore Cart Item.qty` on carts with status Open for that store.
  Display only.
- **Left** = max(0, In stock − Booked).

Scoping and matching (builder-check answers; marked *my call* where Claude decided):

- **Per store.** Quotation and Sales Order carry `custom_webstore` (set by
  `checkout._stamp_webstore`, backfilled by `stamp_existing_records_with_default_store`).
  A store's Booked counts webstore documents stamped with that store. Unstamped webstore
  documents count for every store whose warehouses hold the item (*my call*: safer to
  under-sell than double-sell). Desk SOs are matched by line warehouse, as above.
- **What makes a Sales Order "webstore"** (*my call*): `order_type = "Shopping Cart"`, or
  `custom_webstore` set, or any line made from a webstore Quotation (`prevdoc_docname`).
  So a desk-converted order whose order type was changed still counts, and a quotation's
  stems never fall out of Booked between quote and order.
- **Item matching** (*my call*): Booked is keyed by the line's `item_code`. Karen Roses
  stock sits on plain items (e.g. `Athena`, no variants; length lives only on Item Price
  `custom_length`), so this is exact there. Where a line carries a template and the store
  stocks per-length variants, the line maps to the variant whose length attribute equals
  the line's `custom_length`; a template line with no length counts against every variant
  of that template (under-sell rather than double-sell).
- **Stock Allocation on** (*my call*): unchanged rule that the allocation table is the full
  list of what sells: no row → 0; otherwise available = min(allocation remaining, Left).

James's answers (2026-11-25):

- **Stale drafts:** a *draft* webstore Sales Order stops counting once its
  `delivery_date` has passed. The page lists such orders as "stale draft" so someone
  submits or deletes them. Submitted orders keep counting until delivered or closed.
- **Stock moved before the Delivery Note:** unknown. Build the simple rule
  (In stock − undelivered). The page shows In stock and Booked side by side, so a
  double-count (Left reading low because stems already left Grade B by Stock Entry) is
  visible; if it shows up, a follow-up tracks those transfers per order.

## Approaches considered

- **A. Desk Page in the app (chosen).** Custom layout, links through to documents, ships
  to every site using upande_webstore; needs a deploy + migrate.
- B. Script Report + number cards: standard filters/export, but a grid rather than an
  overview. Its export benefit is folded into A as an Excel button.
- C. Server Script + Web Page on live only: fast, but outside the repo and no other store
  gets it.

James picked A, and asked that the store sell from Left.

## Design

### `services/booked.py` (new)

- `booked_by_item(item_codes=None) -> {item_code: qty}` — batched: at most one query per
  source (webstore SOs, desk SOs in store warehouses, webstore quotations + their SO
  holdings), not per item. Used by the store and the page.
- `left(item_code)` and `left_many(item_codes)`.
- Request-level memo (`frappe.local`) so a catalogue page computing badges for many items
  runs the batch once.

### `services/stock.py`

- `get_stock_qty` returns Left (non-allocation path) instead of raw bin qty; for templates,
  max of variants' Left as today. With Stock Allocation on, available =
  min(allocation remaining, Left).
- `get_source_warehouse` unchanged.

### Checks

- `cart._validate_stock` and checkout's per-line check use the new `get_stock_qty`; the
  "not available in the requested quantity" message is unchanged, but where the store's
  stock display allows a number, say "Only N left".
- Checkout takes a lock before the final check so two simultaneous checkouts cannot both
  take the last stems (reuse the allocation module's global-lock pattern on a row that
  always exists, independent of whether allocation is enabled), and re-reads Booked with
  locking reads.

### Page `webstore-overview`

- Header: store picker (Webstore records; default the first published one), "as of" time, Refresh, Export.
- Cards: total In stock, Booked, Left (stems), open webstore orders count, open baskets.
- Table: one row per item that the store publishes or that has Booked > 0, with columns
  Variety · Length (if variant) · In stock · Booked · In baskets · Left; sort by Booked
  desc by default; search box; rows with Left = 0 and Booked > 0 highlighted.
- Booked cell opens a small list of the documents (name, customer, qty, status) with links.
- Recent: last 20 webstore Quotations/Sales Orders (name, customer, date, status, grand
  total, currency).
- Data from one whitelisted method `upande_webstore.api.overview.get_overview(store)`,
  role-checked.

## What's left to the builder

Query shapes, memo invalidation, page styling (follow desk conventions), test layout,
how the store picker discovers stores.
