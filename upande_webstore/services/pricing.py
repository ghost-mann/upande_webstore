import frappe

from upande_webstore.services.elevation import as_administrator
from upande_webstore.services.settings import get_settings

# Name matches what it holds: the resolved Price List, not the currency the
# picker displays. The picker offers currencies, but resolution needs a price
# list, and the table's own uniqueness rule (at most one row per currency)
# means the two are interchangeable — storing the price list saves every
# reader a currency->price-list lookup on top of the cookie read.
GUEST_PRICE_LIST_COOKIE = "webstore_price_list"


def get_customer(user=None):
	"""Customer linked to the user via their Contact, or None."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None
	# asked many times while one page renders: looked up once per request
	known = getattr(frappe.local, "webstore_customer_of", None)
	if known is None:
		known = frappe.local.webstore_customer_of = {}
	if user in known:
		return known[user]
	contact_name = frappe.db.get_value("Contact", {"user": user}, "name")
	known[user] = (
		frappe.db.get_value(
			"Dynamic Link",
			{"parenttype": "Contact", "parent": contact_name, "link_doctype": "Customer"},
			"link_name",
		)
		if contact_name
		else None
	)
	return known[user]


def get_offered_price_lists(settings=None):
	"""Configured guest price lists that are still valid right now.

	Re-checked live rather than trusting validate-time checks alone: a price
	list can be disabled, or flipped to buying-only, after it was added to the
	table, and a stale row must stop being offered rather than silently keep
	resolving. Order follows the table (a farm's own row order), except that
	callers needing the default should look at `is_default`, not position.
	"""
	settings = settings or get_settings()
	rows = []
	for row in settings.guest_price_lists or []:
		info = frappe.db.get_value(
			"Price List", row.price_list, ["enabled", "selling", "currency"], as_dict=True
		)
		if not info or not info.enabled or not info.selling:
			continue
		rows.append(
			frappe._dict(
				price_list=row.price_list,
				label=row.label or info.currency,
				currency=info.currency,
				is_default=bool(row.is_default),
			)
		)
	return rows


def _cookie_price_list():
	# A cookie just set on the outgoing response is not yet the incoming
	# request's cookie — the browser only sends it back on the *next*
	# request, after the reload the picker triggers. Without this override,
	# api.pricing.set_price_list's own call to _reprice(cart) would still
	# resolve against the price list the visitor is switching *away* from,
	# because request.cookies still holds whatever it arrived with. The
	# override is frappe.local, so it lives only for the current request/job
	# and never leaks into the next one.
	override = getattr(frappe.local, "webstore_guest_price_list_override", None)
	if override:
		return override
	request = getattr(frappe.local, "request", None)
	if not request:
		return None
	# frappe's CookieManager quote()s what it sets ("Standard USD" goes out as
	# "Standard%20USD") and the browser sends it back still quoted, so a price
	# list with a space in its name only matches once decoded.
	from urllib.parse import unquote

	return unquote(request.cookies.get(GUEST_PRICE_LIST_COOKIE) or "") or None


def _remember_price_list(price_list):
	"""Write the resolved choice back to the cookie, when there is a response
	to carry it on (a real request; not a console session or a background job).

	Only ever called to correct a cookie that failed to resolve, so a forged
	or stale value does not keep failing the same check on every request —
	the next one starts from a value that is actually valid.
	"""
	manager = getattr(frappe.local, "cookie_manager", None)
	if manager:
		manager.set_cookie(GUEST_PRICE_LIST_COOKIE, price_list)


def resolve_guest_price_list(settings=None):
	"""The guest-facing half of get_price_list's resolution order: cookie
	choice, if it names an offered row, else the row marked default, else the
	first row. Returns None when the table is empty — the caller falls back
	to the legacy single `guest_price_list`.

	The cookie is never trusted on its own: a value naming a price list not
	(or no longer) in the table is exactly the same as no cookie at all. That
	is what stops a visitor reading an unpublished price list by setting a
	cookie by hand — this function is the one place that check happens, so
	every caller gets it for free.
	"""
	offered = get_offered_price_lists(settings)
	if not offered:
		return None
	by_name = {row.price_list: row for row in offered}
	cookie_value = _cookie_price_list()
	if cookie_value and cookie_value in by_name:
		return cookie_value
	default_row = next((row for row in offered if row.is_default), offered[0])
	if cookie_value:
		# the cookie named something no longer offered; heal it now rather
		# than re-failing this same check on every request until it changes
		_remember_price_list(default_row.price_list)
	return default_row.price_list


def _hooked(name, *args):
	"""The first answer the farm's own app gives through hook `name`, else None."""
	for path in frappe.get_hooks(name):
		value = frappe.get_attr(path)(*args)
		if value is not None:
			return value
	return None


def get_price_list(user=None):
	# the farm's own app may sell every customer on one list (a local market's)
	hooked = _hooked("webstore_price_list", user)
	if hooked:
		return hooked
	customer = get_customer(user)
	if customer:
		price_list = frappe.db.get_value("Customer", customer, "default_price_list")
		if price_list:
			return price_list
	resolved = resolve_guest_price_list()
	if resolved:
		return resolved
	return get_settings().guest_price_list


def get_guest_currency_picker(user=None):
	"""Storefront picker payload, or None when there is nothing to pick.

	None covers three cases: fewer than two price lists offered (nothing to
	choose between), and a visitor whose linked customer already has a
	negotiated price list — their price is not theirs to change, and a
	control that would do nothing is worse than no control.
	"""
	customer = get_customer(user)
	if customer and frappe.db.get_value("Customer", customer, "default_price_list"):
		return None
	offered = get_offered_price_lists()
	if len(offered) < 2:
		return None
	return {
		"options": [
			{"price_list": row.price_list, "label": row.label, "currency": row.currency}
			for row in offered
		],
		"current": resolve_guest_price_list(),
	}


def _length_price(item_code, price_list, length):
	"""The price for one stem length, where this site prices by length.

	upande_packhouse gives Item Price a `custom_length` and prices Roses orders
	per (variety, length); on Kaitet all but a handful of selling prices carry
	one. Returns None when the site, or this item on this list, is not priced
	by length — the ordinary price then stands — and 0 when it is but has no
	price for this length, so the line is not offered at some other length's
	rate. A line with no length takes the lowest length price, the "from" price
	the product page shows; left to ERPNext it adds every length's row up.
	"""
	if not frappe.get_meta("Item Price").get_field("custom_length"):
		return None
	rows = frappe.get_all(
		"Item Price",
		filters={
			"item_code": item_code,
			"price_list": price_list,
			"selling": 1,
			"custom_length": ["is", "set"],
		},
		fields=["custom_length", "price_list_rate", "valid_from", "valid_upto"],
	)
	if not rows:
		return None
	today = frappe.utils.getdate()
	in_force = [
		row
		for row in rows
		if (not length or row.custom_length == length)
		and (not row.valid_from or frappe.utils.getdate(row.valid_from) <= today)
		and (not row.valid_upto or frappe.utils.getdate(row.valid_upto) >= today)
	]
	if not in_force:
		return 0.0
	# a newer price for the same length supersedes the older one, the way the
	# farm re-prices a list mid-season without deleting the previous row
	latest = {}
	for row in in_force:
		held = latest.get(row.custom_length)
		if not held or frappe.utils.getdate(row.valid_from or "1900-01-01") >= frappe.utils.getdate(
			held.valid_from or "1900-01-01"
		):
			latest[row.custom_length] = row
	return float(min(row.price_list_rate for row in latest.values()))


def get_item_price(item_code, qty=1, user=None, length=None):
	"""Server-resolved price. Never trust client prices.

	`length` is the stem length when the line has one (a spec line does), for
	sites that price by length."""
	from erpnext.stock.get_item_details import get_item_details

	settings = get_settings()
	customer = get_customer(user)
	price_list = get_price_list(user)
	# the farm's own app may price every stem the same (a local market's flat price)
	flat = _hooked("webstore_item_price", item_code, qty, length)
	if flat is not None:
		return {
			"rate": float(flat),
			"currency": frappe.db.get_value("Price List", price_list, "currency"),
			"price_list": price_list,
			"is_customer_price": False,
		}
	is_customer_price = bool(
		customer and frappe.db.get_value("Customer", customer, "default_price_list") == price_list
	)
	currency = frappe.db.get_value("Price List", price_list, "currency")
	args = frappe._dict({
		"doctype": "Quotation",
		"item_code": item_code,
		"qty": qty or 1,
		"transaction_type": "selling",
		"company": settings.company,
		"selling_price_list": price_list,
		"price_list": price_list,
		"customer": customer,
		"currency": currency,
		"price_list_currency": currency,
		"conversion_rate": 1,
		"plc_conversion_rate": 1,
		# The storefront quotes in the price list's own currency, so there is
		# nothing to convert. Without this flag ERPNext does convert: passing
		# conversion_rate=1 is exactly what trips `validate_conversion_rate`
		# (erpnext/stock/get_item_details.py) into replacing it with the
		# currency -> company-currency rate, while plc_conversion_rate stays
		# the 1 we passed, and the rate is then computed as
		# `price_list_rate * plc_conversion_rate / conversion_rate`. On a KES
		# company selling from a EUR list that quoted a 0.15 EUR stem at
		# EUR 0.001. Only sites whose company currency differs from the price
		# list's were affected, which is why single-currency tests missed it.
		"ignore_conversion_rate": 1,
		"ignore_pricing_rule": 0,
		"transaction_date": frappe.utils.nowdate(),
	})
	# get_item_details authorises its caller, and a storefront visitor holds
	# none of what it asks for: it loads the Item (not readable by Guest or
	# the Customer role -- Item carries cost/valuation data), and from
	# ERPNext 16.51 it first runs `validate_pricing_context`
	# (erpnext/accounts/doctype/pricing_rule/pricing_rule.py), which demands
	# permission on the transaction doctype (Quotation) and `select` on the
	# Customer. Granting those roles would expose the desk's data, so the
	# lookup runs as Administrator instead. Everything visitor-specific --
	# customer, price list, currency -- was resolved above, as the visitor,
	# and only the price comes back out.
	with as_administrator():
		details = get_item_details(args)
	rate = details.get("rate") or details.get("price_list_rate") or 0.0
	by_length = _length_price(item_code, price_list, length)
	if by_length is not None:
		rate = by_length
	return {
		"rate": float(rate),
		"currency": currency,
		"price_list": price_list,
		"is_customer_price": is_customer_price,
	}


#: How long a catalogue card's price is reused (seconds). Listing only: the basket and checkout price afresh.
LISTING_PRICE_TTL = 120


def get_listing_price(item_code, user=None):
	"""get_item_price for a catalogue card, reused for LISTING_PRICE_TTL per price list and customer: pricing
	every card through ERPNext took most of the store page's time."""
	key = "ws_listing_price|{0}|{1}|{2}|{3}".format(
		get_price_list(user) or "", get_customer(user) or "", item_code, frappe.utils.nowdate()
	)
	hit = frappe.cache.get_value(key)
	if hit is not None:
		return hit
	price = get_item_price(item_code, user=user)
	frappe.cache.set_value(key, price, expires_in_sec=LISTING_PRICE_TTL)
	return price


def get_variant_price_range(template_item, user=None):
	"""Cheapest and dearest published variant of a template.

	A template has no price of its own, so a catalogue of templates showed no
	price at all — useless for a grower whose whole range is graded varieties.
	One query against the resolved price list rather than pricing each variant.
	"""
	variants = frappe.get_all(
		"Item", filters={"variant_of": template_item, "disabled": 0}, pluck="name"
	)
	if not variants:
		return None
	price_list, rates = _variant_rates(variants, user)
	if not rates:
		return None

	return {
		"min": min(row.price_list_rate for row in rates),
		"max": max(row.price_list_rate for row in rates),
		"currency": frappe.db.get_value("Price List", price_list, "currency"),
		"price_list": price_list,
		"variants": len(variants),
	}


def get_priced_variants(variants, user=None):
	"""The variants among `variants` that have a price for this visitor, by
	the same price list (and fallback) the template's price range uses."""
	return {row.item_code for row in _variant_rates(variants, user)[1]}


def _variant_rates(variants, user=None):
	"""(price_list, priced Item Price rows) for the visitor's price list, falling
	back to the guest price list when theirs prices none of these variants."""

	def rates_in(price_list):
		# deliberately not filtering on `selling`: the flag is derived from the
		# price list when ERPNext creates the row, but an imported or
		# scripted Item Price can arrive without it, and excluding those made
		# templates look priceless
		found = frappe.get_all(
			"Item Price",
			filters={"item_code": ["in", variants], "price_list": price_list},
			fields=["item_code", "price_list_rate"],
			ignore_permissions=True,
		)
		return [row for row in found if row.price_list_rate]

	price_list = get_price_list(user)
	rates = rates_in(price_list)
	if not rates:
		# a customer price list may cover only some items; showing the public
		# price beats showing none at all
		fallback = get_settings().guest_price_list
		if fallback and fallback != price_list:
			rates = rates_in(fallback)
			if rates:
				price_list = fallback
	return price_list, rates
