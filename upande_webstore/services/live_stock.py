"""Stock on every open storefront window, kept in step as baskets and orders change.

A basket or order that changes a variety's stock announces the variety to every open storefront page (the
"website" realtime room, guests included). No figure travels with it: what a buyer sees depends on their own
basket, so each page asks for its own figures (api.cart.stock_now)."""

import frappe

EVENT = "webstore_stock"


def announce(item_codes):
	codes = sorted({c for c in item_codes or [] if c})
	if codes:
		frappe.publish_realtime(EVENT, {"items": codes}, room="website", after_commit=True)


def _codes(doc):
	return {row.item_code for row in doc.get("items") or []}


def cart_changed(doc, method=None):
	"""Webstore Cart on_update / on_trash: what it holds now and what it held before."""
	before = doc.get_doc_before_save() if method != "on_trash" else None
	codes = _codes(doc) | (_codes(before) if before else set())
	if before and doc.status == before.status:
		# only the lines whose stems changed
		was = {}
		for row in before.get("items") or []:
			was[row.item_code] = was.get(row.item_code, 0) + (row.qty or 0)
		now = {}
		for row in doc.get("items") or []:
			now[row.item_code] = now.get(row.item_code, 0) + (row.qty or 0)
		codes = {c for c in codes if was.get(c, 0) != now.get(c, 0)}
	announce(codes)


def order_changed(doc, method=None):
	"""A webstore order placed, submitted or cancelled takes or frees its stems."""
	if (doc.get("order_type") or "") == "Shopping Cart":
		announce(_codes(doc))
