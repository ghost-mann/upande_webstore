import frappe
from frappe import _
from frappe.utils import add_days, flt, formatdate, get_url_to_form, getdate, nowdate

from upande_webstore.api.cart import _get_open_cart, _require_login
from upande_webstore.services import dropoff
from upande_webstore.services.elevation import as_administrator
from upande_webstore.services.pricing import get_customer, get_item_price, get_price_list
from upande_webstore.services.settings import checkout_mode_permits, get_settings, orders_submitted
from upande_webstore.services import allocation
from upande_webstore.services.stock import get_source_warehouse, get_stock_qty
from upande_webstore.theme.features import enabled, guard

QUOTATION = "quotation"
ORDER = "order"
MODES = (QUOTATION, ORDER)

@frappe.whitelist(methods=["POST"])
@guard("cart")
def place_order(
	address_name=None,
	po_reference=None,
	notes=None,
	mode=QUOTATION,
	shipping_date=None,
	dropoff_points=None,
	delivery_point=None,
):
	"""Turn the open cart into a Quotation (price confirmation first) or a
	Sales Order (commit now). Sales Orders are left as drafts for the sales
	team to confirm."""
	mode = (mode or QUOTATION).strip().lower()
	if mode not in MODES:
		frappe.throw(_("Unknown checkout mode {0}.").format(mode), frappe.ValidationError)
	if mode == ORDER and not enabled()["direct_order"]:
		frappe.throw(_("Direct ordering is not enabled."), frappe.PermissionError)
	# The cart page only ever renders the button(s) checkout_mode permits, but
	# that is presentation — a client can still post any mode directly, so the
	# setting is re-checked here, server-side, before anything is created.
	if not checkout_mode_permits(mode):
		frappe.throw(_("This storefront does not accept this checkout mode."), frappe.ValidationError)

	_require_login()
	customer = get_customer()
	if not customer:
		frappe.throw(_("Your account is not linked to a customer. Please contact us."), frappe.ValidationError)
	cart = _get_open_cart()
	if not cart or not cart.items:
		frappe.throw(_("Your cart is empty."), frappe.ValidationError)

	# what is no longer in stock is cut from the basket, never a reason the order cannot be placed
	trimmed = _fit_to_stock(cart, shipping_date)
	_assert_whole_bunches(cart)
	allocation.lock_and_check((row.item_code, row.qty) for row in cart.items)
	_assert_packable(cart)
	_assert_repeats_allowed(cart)
	# an order is packed and trucked for its delivery date: the buyer must choose one
	if mode == ORDER and not shipping_date:
		frappe.throw(_("Choose a delivery date."), frappe.ValidationError)
	_assert_shipping_date(shipping_date)

	settings = get_settings()
	price_list = get_price_list()
	contact_name = frappe.db.get_value("Contact", {"user": frappe.session.user}, "name")
	# resolved as the buyer: inside as_administrator() there is no customer,
	# so "which of this customer's specs" would find none
	from upande_webstore.api.cart import _cart_specs

	cart.flags.webstore_spec_map = _cart_specs(cart)
	# the same for rates: priced as Administrator, a line would get the guest
	# price list instead of this customer's
	from upande_webstore.api.cart import line_length

	cart.flags.webstore_rates = {
		row.name: get_item_price(
			row.item_code, qty=row.qty, length=line_length(row, cart.flags.webstore_spec_map)
		)["rate"]
		for row in cart.items
	}
	_assert_priced(cart)

	# All inputs above are resolved from the session user; the document itself
	# is system-constructed, so create it under elevated context (ERPNext's
	# account permission check has no bypass flag for website users).
	build = _create_sales_order if mode == ORDER else _create_quotation
	# Built as Administrator, the document would say Administrator created it.
	# The desk needs to see which portal user placed it.
	buyer = frappe.session.user
	submit_now = mode == ORDER and orders_submitted() and bool(frappe.get_hooks("webstore_submit_order"))
	frappe.flags.webstore_submits_inline = submit_now
	with as_administrator():
		doc = build(
			cart, customer, settings, price_list, contact_name, address_name,
			po_reference, notes, shipping_date, dropoff_points, delivery_point,
			owner=buyer,
		)

	cart.status = "Ordered"
	if mode == ORDER:
		cart.sales_order = doc.name
	else:
		cart.quotation = doc.name
	cart.save(ignore_permissions=True)

	# submitted as placed: in this request, so a reason it cannot be is shown to the buyer, not lost in a log
	not_submitted = None
	if submit_now:
		with as_administrator():
			for path in frappe.get_hooks("webstore_submit_order"):
				not_submitted = frappe.get_attr(path)(doc.name) or not_submitted

	_notify_sales_team(doc)

	result = {"doctype": doc.doctype, "name": doc.name, "trimmed": trimmed}
	if submit_now:
		result["submitted"] = not not_submitted
		result["not_submitted"] = not_submitted
	# legacy key, kept so existing callers keep working
	result["sales_order" if mode == ORDER else "quotation"] = doc.name
	return result


def _fit_to_stock(cart, shipping_date=None):
	"""Each line cut to the stems still in stock (on the delivery date too, when an app says what is fresh then),
	a line with none left removed; the basket saved when anything changed. Returns what was cut, for the buyer."""
	hooks = frappe.get_hooks("webstore_stock_on_date") or []
	trimmed, keep, left = [], [], {}
	for row in cart.items:
		item = frappe.db.get_value("Item", row.item_code, ["is_stock_item", "item_name"], as_dict=True)
		if not item or not item.is_stock_item:
			keep.append(row)
			continue
		if row.item_code not in left:
			have = get_stock_qty(row.item_code)
			if hooks and shipping_date:
				have = min(have, flt(frappe.get_attr(hooks[-1])(row.item_code, shipping_date)))
			left[row.item_code] = max(0, int(have))
		qty = min(flt(row.qty), left[row.item_code])
		left[row.item_code] -= qty
		if qty < flt(row.qty):
			trimmed.append({"item_name": item.item_name or row.item_code, "was": flt(row.qty), "now": qty})
		if qty > 0:
			row.qty = qty
			keep.append(row)
	if not trimmed:
		return []
	if not keep:
		frappe.throw(_("None of your basket is in stock any more."), frappe.ValidationError)
	from upande_webstore.api.cart import _recompute_boxes, _reprice

	cart.items = keep
	_reprice(cart)
	_recompute_boxes(cart)
	cart.save(ignore_permissions=True)
	return trimmed


def _assert_available(cart):
	unavailable = []
	for row in cart.items:
		# Item is not readable by Guest/Customer on newer frappe; the storefront
		# must not require exposing it, so read only the fields this needs.
		item = frappe.db.get_value(
			"Item", row.item_code, ["is_stock_item", "item_name"], as_dict=True
		)
		if item.is_stock_item and flt(row.qty) > get_stock_qty(row.item_code):
			unavailable.append(item.item_name)
	if unavailable:
		frappe.throw(
			_("These items are no longer available in the requested quantity: {0}. Please adjust your cart.").format(", ".join(unavailable)),
			frappe.ValidationError,
		)


def _assert_whole_bunches(cart):
	"""Every line a whole number of its variety's bunches (a spec line packs to its spec's own rate)."""
	from upande_webstore.services.bunches import assert_whole_bunches

	for row in cart.items:
		if not row.get("specification"):
			assert_whole_bunches(row.item_code, row.qty, row.item_name)


def _assert_priced(cart):
	"""Every line carries a price: a line at 0 would go to the team as free stems."""
	rates = cart.flags.webstore_rates
	unpriced = [row.item_name or row.item_code for row in cart.items if not flt(rates.get(row.name))]
	if unpriced:
		frappe.throw(
			_("These items have no price yet: {0}. Please remove them or contact us.").format(", ".join(unpriced)),
			frappe.ValidationError,
		)


def _assert_packable(cart):
	"""Whole-box fill per box-type group, the order minimum, and every spec
	line still the customer's to order under a spec that still allows it.

	The same summary the cart page renders, so the page and this check cannot
	disagree. Inert when neither the packing module nor a spec line applies.
	"""
	from upande_webstore.api.cart import packing_summary

	summary = packing_summary(cart)
	if summary and summary["problems"]:
		frappe.throw("<br>".join(summary["problems"]), frappe.ValidationError)


def _assert_repeats_allowed(cart):
	"""A variety ordered both plain and under a spec, or under two specs, is two
	lines of one item. ERPNext refuses that unless Selling Settings allows it
	(Kaitet does), and its own message points a buyer at a desk page they
	cannot open, so say what to change in the basket instead."""
	if frappe.db.get_single_value("Selling Settings", "allow_multiple_items"):
		return
	seen = {}
	for row in cart.items:
		seen.setdefault(row.item_code, []).append(row)
	repeated = [rows[0].item_name or code for code, rows in seen.items() if len(rows) > 1]
	if repeated:
		frappe.throw(
			_("{0} is in your basket more than once (for example under two specifications). "
			  "This store takes each variety once per order: combine or remove the extra line.").format(
				", ".join(repeated)
			),
			frappe.ValidationError,
		)


def _earliest_delivery_date():
	"""Today plus the lead time set in Webstore Settings; blank is the same day."""
	from upande_webstore.services.settings import get_settings

	lead_days = int(flt(get_settings().get("default_lead_days")))
	return add_days(nowdate(), lead_days)


def _latest_delivery_date():
	"""The last delivery date the farm's app allows (`webstore_last_delivery_date` hook: the last day its stock is
	still fresh), or None for no limit."""
	for path in frappe.get_hooks("webstore_last_delivery_date") or []:
		latest = frappe.get_attr(path)()
		return str(getdate(latest)) if latest else str(getdate(_earliest_delivery_date()))
	return None


def _assert_shipping_date(shipping_date):
	"""Reject a requested date the farm cannot ship.

	The cart's date input carries a min= attribute, but that is client-side only;
	this is the check that actually holds. A past date is necessarily inside the
	lead window, so one comparison covers both.

	Deliberately does not substitute a default: webstore_shipping_date records
	what the buyer asked for, and stamping a derived date into it would claim a
	request they never made.
	"""
	if not shipping_date:
		return
	earliest = _earliest_delivery_date()
	latest = _latest_delivery_date()
	if latest and getdate(shipping_date) > getdate(latest):
		frappe.throw(
			_("Delivery must be on or before {0}: stock is not kept fresh longer.").format(
				frappe.format(latest, "Date")
			)
		)
	if getdate(shipping_date) < getdate(earliest):
		frappe.throw(
			_("The earliest shipping date we can accept is {0}.").format(
				formatdate(earliest)
			),
			frappe.ValidationError,
		)


def _stamp_webstore(fields, target_doctype):
	"""Which shop this order came from - the single most useful thing
	checkout can tell the desk now that one site can run more than one
	storefront. Guarded like every other custom field write here: skipping
	is always safe, the order still places without it."""
	if not _writable(target_doctype, "custom_webstore", expect_options="Webstore", expect_fieldtype="Link"):
		return
	from upande_webstore.services.store import current_store

	store = current_store()
	if store:
		fields["custom_webstore"] = store.name


def _record_buyer(doc, owner):
	"""Make the portal user the document's owner.

	Frappe stamps the session user (here Administrator) as owner on insert and
	ignores any owner passed in, so it is written straight after."""
	if not owner or owner == doc.owner:
		return
	frappe.db.set_value(doc.doctype, doc.name, "owner", owner, update_modified=False)
	doc.owner = owner


def _store_delivery_point(doc, delivery_point):
	"""Written after insert, and only where it can be stored.

	The field is another app's, and on Mona live it Links to a Delivery Point
	doctype that is not installed — writing to it there would fail validation.
	"""
	stored = dropoff.resolve(delivery_point)
	if stored and _writable(doc.doctype, "custom_delivery_point"):
		doc.db_set("custom_delivery_point", stored)


def _writable(doctype, fieldname, expect_options=None, expect_fieldtype=None):
	"""True when we may write this field on this site.

	A field of the same name may be something else entirely: Karen Roses'
	`Sales Order Item.custom_box_type` links to its own `Box Type` doctype, and
	writing an Item code there would fail validation and corrupt a field ops
	reads. The type matters as much as the link target — a `custom_pack_rate` the
	site models as a Select or a Link is not ours to write a number into. The
	installer never touches a field the site already has, so this is the only
	place that decides whether an existing field is ours to write; comparing the
	name alone would write into whatever happens to carry it.

	Skipping is always safe — the order still places, just without the box
	detail.
	"""
	field = frappe.get_meta(doctype).get_field(fieldname)
	if not field:
		return False
	if expect_fieldtype and field.fieldtype != expect_fieldtype:
		return False
	if expect_options is None:
		return True
	return (field.options or "") == expect_options


def _link_value(doctype, fieldname, value):
	"""`value` if this site can store it in that Link field, else None.

	A field of the same name may link somewhere else entirely: Karen Roses'
	`Sales Order Item.custom_box_type` links to its own `Box Type`, the
	webstore's own Quotation Item field to Item. Writing a value the target
	doctype does not hold would raise a raw LinkValidationError at the
	customer, so the value must exist in whatever the field actually links to.
	"""
	if not value:
		return None
	field = frappe.get_meta(doctype).get_field(fieldname)
	if not field or field.fieldtype != "Link" or not field.options:
		return None
	return value if frappe.db.exists(field.options, value) else None


def _document_currency(price_list):
	"""Quote in the currency the buyer was shown: the price list's.

	Left unset, ERPNext takes the company's currency, so a EUR customer of a
	KES company (Karen Roses' Trade Debtors EUR customers) got their EUR rates
	written as KES — or, where the customer's receivable account is in EUR, the
	order was refused outright ("can only be made in currency: EUR"). ERPNext
	fills the exchange rate to the company currency itself.
	"""
	currency = frappe.db.get_value("Price List", price_list, "currency") if price_list else None
	return {"currency": currency} if currency else {}


def _cart_items(cart, target_doctype):
	"""Cart lines as document rows.

	`target_doctype` decides which box fields are safe to write — Quotation Item
	and Sales Order Item are not guaranteed to model box type the same way.
	"""
	from upande_webstore.api.cart import _cart_specs
	from upande_webstore.services import packing, specs

	include_boxes = packing.packing_enabled()
	spec_map = _cart_specs(cart)
	# Both are derived from the box type, so neither may be written without it.
	# A row carrying "400 stems per box, 3 boxes" and no box name tells ops the
	# pack rate of a box nobody named, and the quotation -> sales order mapper
	# carries that emptiness onward.
	write_rate = _writable(target_doctype, "custom_pack_rate", expect_fieldtype="Float")
	write_count = _writable(target_doctype, "custom_number_of_boxes", expect_fieldtype="Int")

	rows = []
	for row in cart.items:
		rates = cart.flags.get("webstore_rates") or {}
		line = {
			"item_code": row.item_code,
			"qty": row.qty,
			"rate": rates[row.name] if row.name in rates else get_item_price(row.item_code, qty=row.qty)["rate"],
		}
		spec = spec_map.get(row.get("specification")) if row.get("specification") else None
		if spec:
			# the packhouse already reads one line per variety tagged with its spec
			spec_link = _link_value(target_doctype, "custom_line", spec.name)
			if spec_link:
				line["custom_line"] = spec_link
			# and prices Roses lines per (variety, length) on save
			length = _link_value(target_doctype, "custom_length", spec.price_length)
			if length:
				line["custom_length"] = length
			record = spec.box_type
			pack_rate = spec.pack_rate
			boxes = specs.boxes_in(spec, row.qty)
		else:
			# Re-derived here, not trusted from the cart: a box is master data
			# that can be renamed or removed between add-to-cart and checkout.
			# A rate of 0 means the box no longer resolves, so the line simply
			# carries no box detail.
			pack_rate = packing.get_pack_rate(row.box_type) if include_boxes and row.box_type else 0
			record = packing.box_record(row.box_type) if pack_rate else None
			# a line sharing a mixed box has no whole-box count of its own
			boxes = row.number_of_boxes or 0
		box_link = _link_value(target_doctype, "custom_box_type", record)
		if box_link:
			line["custom_box_type"] = box_link
			if write_rate and pack_rate:
				line["custom_pack_rate"] = pack_rate
			if write_count and pack_rate:
				line["custom_number_of_boxes"] = boxes
		rows.append(line)
	return rows


def _has_mixed_boxes(cart):
	"""True when some line has to share a box with another.

	A line whose quantity is a whole number of boxes packs on its own; anything
	else must share, which is what tells the desk this order needs mixed-box
	handling. Two lines of 600 at 300/box are not mixed; 150 + 150 are.
	"""
	from upande_webstore.api.cart import _cart_specs
	from upande_webstore.services import packing, specs

	# a Mixed Box spec is a mixed box by definition, however it was entered
	for spec in _cart_specs(cart).values():
		if spec.box_assortment == specs.MIXED_BOX:
			return 1
	if not packing.packing_enabled():
		return 0
	plain = [row for row in cart.items if not row.get("specification")]
	if len(plain) < 2:
		return 0
	for row in plain:
		pack_rate = packing.get_pack_rate(row.box_type)
		if pack_rate and flt(row.qty) % pack_rate:
			return 1
	return 0


def _create_quotation(
	cart, customer, settings, price_list, contact_name, address_name,
	po_reference, notes, shipping_date=None, dropoff_points=None,
	delivery_point=None, owner=None,
):
	fields = {
		"doctype": "Quotation",
		"quotation_to": "Customer",
		"party_name": customer,
		"order_type": "Shopping Cart",
		"company": settings.company,
		"selling_price_list": price_list,
		**_document_currency(price_list),
		"valid_till": add_days(nowdate(), settings.quotation_validity_days or 14),
		"contact_person": contact_name,
		"customer_address": address_name,
		"shipping_address_name": address_name,
		"customer_po_reference": po_reference,
		"webstore_notes": notes,
		"webstore_shipping_date": shipping_date or None,
		"webstore_dropoff_points": dropoff_points or None,
		"items": _cart_items(cart, "Quotation Item"),
	}
	_stamp_webstore(fields, "Quotation")
	quotation = frappe.get_doc(fields)
	quotation.flags.ignore_permissions = True
	quotation.insert()
	quotation.submit()
	_record_buyer(quotation, owner)
	_store_delivery_point(quotation, delivery_point)
	return quotation


def _create_sales_order(
	cart, customer, settings, price_list, contact_name, address_name,
	po_reference, notes, shipping_date=None, dropoff_points=None,
	delivery_point=None, owner=None,
):
	"""Left as a draft on purpose: the customer has committed, but the sales
	team confirms freight and stock before it is submitted."""
	# the customer's requested shipping date is the Sales Order's delivery date,
	# which is what ERPNext plans and picks against
	# validated in place_order; falls back to the farm's lead time
	delivery_date = shipping_date or _earliest_delivery_date()
	fields = {
		"doctype": "Sales Order",
		"customer": customer,
		"order_type": "Shopping Cart",
		"company": settings.company,
		"selling_price_list": price_list,
		**_document_currency(price_list),
		"transaction_date": nowdate(),
		"delivery_date": delivery_date,
		"contact_person": contact_name,
		"customer_address": address_name,
		"shipping_address_name": address_name,
		# Sales Order has its own standard field for the customer's PO
		"po_no": po_reference,
		"webstore_notes": notes,
		"webstore_dropoff_points": dropoff_points or None,
		# Sales Order needs a warehouse per stock item; availability is summed
		# across the configured webstore warehouses, so name the one holding it.
		"items": [
			dict(row, delivery_date=delivery_date, warehouse=get_source_warehouse(row["item_code"]))
			for row in _cart_items(cart, "Sales Order Item")
		],
		**(
			{"custom_has_mixed_boxes": _has_mixed_boxes(cart)}
			if _writable("Sales Order", "custom_has_mixed_boxes", expect_fieldtype="Check")
			else {}
		),
	}
	_stamp_webstore(fields, "Sales Order")
	# the farm's own app may add it to an order the customer already has (same delivery date)
	for path in frappe.get_hooks("webstore_merge_order"):
		merged = frappe.get_attr(path)(fields)
		if merged:
			return merged
	order = frappe.get_doc(fields)
	order.flags.ignore_permissions = True
	# Other apps make freight fields mandatory on Sales Order (upande_packhouse:
	# delivery point, shipping agent, consignee, truck details). The buyer
	# cannot know those, and this draft exists for the sales team to fill them
	# in and confirm; submitting it still enforces every mandatory field.
	order.flags.ignore_mandatory = True
	order.insert()
	_record_buyer(order, owner)
	_store_delivery_point(order, delivery_point)
	return order


def _notify_sales_team(doc):
	settings = get_settings()
	recipients = [e.strip() for e in (settings.notification_emails or "").split(",") if e.strip()]
	if not recipients:
		return
	party = doc.get("party_name") or doc.get("customer")
	if doc.doctype == "Sales Order":
		subject = _("New webstore order {0} from {1}").format(doc.name, party)
		body = _("A customer placed an order directly on the webstore. It is a draft awaiting your confirmation.<br>Review it here: {0}")
	else:
		subject = _("New webstore quotation {0} from {1}").format(doc.name, party)
		body = _("A new quotation request was placed on the webstore.<br>Review it here: {0}")
	from upande_webstore.services.shop import as_erp

	with as_erp():  # the sales team opens this on the desk, never the shop
		link = get_url_to_form(doc.doctype, doc.name)
	frappe.sendmail(
		recipients=recipients,
		subject=subject,
		message=body.format(link),
	)
