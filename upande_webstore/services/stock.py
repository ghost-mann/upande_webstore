import frappe
from frappe.utils import flt

from upande_webstore.services.settings import get_settings, get_warehouses

_ITEM_FIELDS = ["name", "has_variants", "is_stock_item", "image"]


def prime_items(item_codes):
	"""Read the Item fields the storefront needs for a whole page of products in one query."""
	known = _known_items()
	missing = [code for code in set(item_codes) if code and code not in known]
	if missing:
		for row in frappe.get_all("Item", filters={"name": ["in", missing]}, fields=_ITEM_FIELDS):
			known[row.name] = row


def item_fields(item_code):
	"""has_variants, is_stock_item, image of an Item, kept for the request. Item is not readable by Guest on newer
	frappe; the storefront must not require exposing it, so this reads the fields directly."""
	known = _known_items()
	if item_code not in known:
		known[item_code] = frappe.db.get_value("Item", item_code, _ITEM_FIELDS, as_dict=True)
	return known[item_code]


def _known_items():
	known = getattr(frappe.local, "webstore_items", None)
	if known is None:
		known = frappe.local.webstore_items = {}
	return known


def get_stock_qty(item_code):
	item = item_fields(item_code)
	from upande_webstore.services import allocation

	if allocation.enabled():
		# allocations are per length; a template (or a spec line, which carries
		# the template) has none of its own, so it is not sold on its own
		if item.has_variants:
			return 0.0
		left = allocation.remaining(item_code)
		if left is None:
			return 0.0  # the table is the full list of what sells
		return max(0.0, min(left, _available_qty(item_code)))
	if item.has_variants:
		variants = frappe.get_all("Item", filters={"variant_of": item_code}, pluck="name")
		return max((_available_qty(v) for v in variants), default=0.0)
	return _available_qty(item_code)


def _available_qty(item_code):
	# an app answering the `webstore_stock_qty` hook says what is really there
	# to sell (a packhouse: the stems on its shelves); else the warehouses' Bins
	hooks = frappe.get_hooks("webstore_stock_qty") or []
	there = flt(frappe.get_attr(hooks[-1])(item_code)) if hooks else _bin_qty(item_code)
	# less what other buyers' baskets hold of it
	shares = basket_shares(item_code, there)
	me = frappe.session.user
	return max(0.0, there - sum(stems for user, stems in shares.items() if user != me))


def basket_shares(item_code, there):
	"""{user: stems} each open basket holds of `item_code` out of the `there` stems in stock. While stock covers
	them every basket holds all it asks; short of them, Webstore Settings > Stock Short of Baskets splits the
	stock: Share Equally (each basket an equal part, never more than it asks, an odd stem to the first to add
	the variety) or First Come (in the order the variety was added)."""
	wants = _basket_wants().get(item_code) or []
	there = max(0, int(flt(there)))
	if sum(w for _u, w in wants) <= there:
		return {u: w for u, w in wants}
	if (get_settings().get("basket_sharing") or "Share Equally") == "First Come":
		shares, left = {}, there
		for user, want in wants:
			shares[user] = min(want, left)
			left -= shares[user]
		return shares
	return share_equally(wants, there)


def share_equally(wants, there):
	"""{user: stems}: `there` stems split equally over [(user, want), ...] (first come first), none more than it
	wants; what one does not need goes to the rest, and stems that do not divide go one each to the first."""
	shares = {u: 0 for u, _w in wants}
	want = dict(wants)
	left = there
	active = [u for u, w in wants if w > 0]
	while left > 0 and active:
		each = left // len(active)
		if not each:
			for u in active[:left]:
				shares[u] += 1
			break
		for u in active:
			give = min(each, want[u] - shares[u])
			shares[u] += give
			left -= give
		active = [u for u in active if shares[u] < want[u]]
	return shares


def _basket_wants():
	"""{item_code: [(user, stems), ...]} in the open baskets changed within Webstore Settings > Basket Hold
	(Hours), first to add the variety first; read once a request."""
	held = getattr(frappe.local, "webstore_basket_holds", None)
	if held is None:
		hours = get_settings().get("basket_hold_hours")
		hours = 2 if hours in (None, "") else int(flt(hours))
		rows = []
		if hours > 0:
			rows = frappe.db.sql(
				"""SELECT ci.item_code, c.user, SUM(ci.qty), MIN(ci.creation) AS added
				   FROM `tabWebstore Cart Item` ci
				   INNER JOIN `tabWebstore Cart` c ON c.name = ci.parent
				   WHERE c.status = 'Open' AND c.modified >= %(since)s AND ci.qty > 0
				   GROUP BY ci.item_code, c.user
				   ORDER BY added""",
				{"since": frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-hours)},
			)
		held = {}
		for code, user, qty, _added in rows:
			held.setdefault(code, []).append((user, int(flt(qty))))
		frappe.local.webstore_basket_holds = held
	return held


def _bin_qty(item_code):
	warehouses = get_warehouses()
	if not warehouses:
		return 0.0
	rows = frappe.get_all(
		"Bin",
		filters={"item_code": item_code, "warehouse": ["in", warehouses]},
		fields=["actual_qty"],
	)
	return float(sum(row.actual_qty or 0 for row in rows))


def get_source_warehouse(item_code):
	"""The configured webstore warehouse to fulfil an item from.

	Availability is summed across every configured warehouse, so a direct Sales
	Order has to name one. Picks the warehouse actually holding the most of this
	item, falling back to the first configured one so a non-stock or zero-stock
	item still gets a valid warehouse.
	"""
	warehouses = get_warehouses()
	if not warehouses:
		return None
	rows = frappe.get_all(
		"Bin",
		filters={"item_code": item_code, "warehouse": ["in", warehouses]},
		fields=["warehouse", "actual_qty"],
		order_by="actual_qty desc",
		limit=1,
	)
	if rows and (rows[0].actual_qty or 0) > 0:
		return rows[0].warehouse
	return warehouses[0]


def get_stock_info(item_code):
	item = item_fields(item_code)
	settings = get_settings()
	if not item.is_stock_item:
		return {"in_stock": True, "qty": None, "show_qty": False, "low": False}
	# what is left to add: what this buyer's own basket holds is already theirs, so it is not shown again
	qty = max(0.0, get_stock_qty(item_code) - _in_my_basket(item_code))
	# Low Stock Warning shows a number only when it is small: buyers see
	# scarcity without ever seeing how much the coldstore holds
	low = (
		settings.stock_display == "Low Stock Warning"
		and 0 < qty <= (settings.get("low_stock_threshold") or 0)
	)
	show_qty = settings.stock_display == "Exact Quantity" or low
	return {
		"in_stock": qty > 0,
		"qty": qty if show_qty else None,
		"show_qty": show_qty,
		"low": bool(low),
	}


def _in_my_basket(item_code):
	"""Stems of `item_code` in the signed-in buyer's open basket; read once a request."""
	mine = getattr(frappe.local, "webstore_my_basket", None)
	if mine is None:
		mine = {}
		if frappe.session.user != "Guest":
			for code, qty in frappe.db.sql(
				"""SELECT ci.item_code, SUM(ci.qty) FROM `tabWebstore Cart Item` ci
				   INNER JOIN `tabWebstore Cart` c ON c.name = ci.parent
				   WHERE c.status = 'Open' AND c.user = %s GROUP BY ci.item_code""",
				frappe.session.user,
			):
				mine[code] = flt(qty)
		frappe.local.webstore_my_basket = mine
	return mine.get(item_code, 0.0)
