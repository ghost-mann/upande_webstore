import frappe

from upande_webstore.services.portal_data import get_customer_addresses
from upande_webstore.services.pricing import get_customer


def _snapshot(cart):
	"""The basket's lines as they stand, to tell whether repricing changed anything."""
	skip = {
		"modified",
		"modified_by",
		"creation",
		"owner",
		"idx",
		"parent",
		"parenttype",
		"parentfield",
		"docstatus",
	}
	return frappe.as_json(
		[
			{k: v for k, v in row.as_dict(no_default_fields=True).items() if k not in skip}
			for row in cart.get_all_children()
		]
	)


def get_context(context):
	from upande_webstore.services.store import current_store_or_404, storefront_path
	from upande_webstore.theme.features import require

	# An explicit /<slug>/cart must 404 for an unknown or unpublished slug
	# rather than silently showing the default store's cart.
	current_store_or_404()
	require("cart")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={storefront_path('cart')}"
		raise frappe.Redirect
	from upande_webstore.api.cart import (
		_get_open_cart,
		_recompute_boxes,
		_reprice,
		serialize_cart,
	)
	from upande_webstore.services.settings import get_checkout_mode

	context.no_cache = 1
	# Presentation only — place_order re-checks this server-side, since the
	# button a farm has hidden is not a security boundary on its own.
	context.checkout_mode = get_checkout_mode()
	from upande_webstore.services.settings import orders_submitted

	context.orders_submitted = orders_submitted()
	from upande_webstore.api.checkout import _earliest_delivery_date

	context.earliest_shipping_date = str(_earliest_delivery_date())
	from upande_webstore.api.checkout import _latest_delivery_date

	context.latest_shipping_date = _latest_delivery_date() or ""
	cart = _get_open_cart()
	if cart:
		before = _snapshot(cart)
		_reprice(cart)
		# also resolves each line's box from its product, so a cart that predates
		# the packing feature shows boxes on the next page load
		_recompute_boxes(cart)
		# saved only when something moved: opening the basket stays a read, and never waits on the basket's own lock
		if _snapshot(cart) != before:
			cart.save(ignore_permissions=True)
	context.cart = serialize_cart(cart)
	customer = get_customer()
	context.addresses = get_customer_addresses(customer) if customer else []

	from upande_webstore.services import dropoff
	from upande_webstore.services.packing import get_box_types, packing_enabled

	context.box_types = get_box_types() if packing_enabled() else []
	context.delivery_points_available = dropoff.delivery_points_available()
	context.delivery_points = dropoff.get_delivery_points()
	return context
