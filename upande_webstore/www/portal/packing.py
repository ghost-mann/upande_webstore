import frappe

from upande_webstore.services.store import site_path


def get_context(context):
	from upande_webstore.services import portal_packing
	from upande_webstore.services.portal import portal_page_context
	from upande_webstore.services.pricing import get_customer
	from upande_webstore.theme.features import require

	require("portal", "packing")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={site_path('/portal/packing')}"
		raise frappe.Redirect
	staff = portal_packing.sees_every_customer()
	customer = get_customer()
	# a customer sees their own orders in the portal; staff pick the customer, in a frame of their own
	context.pk_portal = bool(customer) or not staff
	if context.pk_portal:
		customer = portal_page_context(context, "/portal/packing", "packing")
	else:
		context.no_cache = 1
		context.full_width = 1
	# one customer at a time: a customer only ever sees their own orders; staff pick the customer
	dates = portal_packing.delivery_dates(customer)
	chosen = frappe.form_dict.get("date") or portal_packing.default_date(dates)
	context.pk_dates = dates
	context.pk_date = str(frappe.utils.getdate(chosen))
	context.pk_customers = []
	if not customer:
		context.pk_customers = portal_packing.customers_on(context.pk_date)
		wanted = frappe.form_dict.get("customer")
		known = [c.customer for c in context.pk_customers]
		customer = wanted if wanted in known else (known[0] if known else None)
	context.pk_customer = customer
	context.pk_orders = portal_packing.board(context.pk_date, customer) if customer else []
	context.pk_total = frappe._dict(
		orders=len(context.pk_orders),
		ordered=sum(o["ordered"] for o in context.pk_orders),
		packed=sum(o["packed"] for o in context.pk_orders),
		mono=sum(o["mono"] for o in context.pk_orders),
		mixed=sum(o["mixed"] for o in context.pk_orders),
	)
	context.pk_total.boxes = context.pk_total.mono + context.pk_total.mixed
	context.pk_total.pct = round(context.pk_total.packed * 100 / context.pk_total.ordered) if context.pk_total.ordered else 0
	return context
