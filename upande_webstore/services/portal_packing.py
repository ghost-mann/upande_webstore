"""The portal's Packing page: how a customer's orders for a delivery day are being packed, as the farm's app
records it (`webstore_packing_board` hook: its pick lists and pack lists). Read only, one customer at a time."""

import frappe
from frappe.utils import getdate, nowdate

#: who may look at any customer's packing (picking the customer); everyone else sees only their own
STAFF_ROLES = {"System Manager", "Sales Manager", "Sales User"}


def sees_every_customer(user=None):
	return bool(set(frappe.get_roles(user or frappe.session.user)) & STAFF_ROLES)


def _order_filter(customer):
	conditions = ["so.docstatus = 1", "so.status NOT IN ('Closed', 'Cancelled')"]
	values = {}
	if customer:
		conditions.append("so.customer = %(customer)s")
		values["customer"] = customer
	else:
		conditions.append("so.order_type = 'Shopping Cart'")
	return " AND ".join(conditions), values


def delivery_dates(customer=None):
	"""Delivery dates of open orders from a week back on, soonest first."""
	conditions, values = _order_filter(customer)
	return [
		str(d)
		for (d,) in frappe.db.sql(
			f"""SELECT DISTINCT so.delivery_date FROM `tabSales Order` so
			WHERE {conditions} AND so.delivery_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
			ORDER BY so.delivery_date""",
			values,
		)
	]


def customers_on(delivery_date):
	"""[{customer, customer_name}] with open webstore orders for the day, by name."""
	conditions, values = _order_filter(None)
	values["date"] = getdate(delivery_date)
	return frappe.db.sql(
		f"""SELECT DISTINCT so.customer, so.customer_name FROM `tabSales Order` so
		WHERE {conditions} AND so.delivery_date = %(date)s ORDER BY so.customer_name""",
		values,
		as_dict=True,
	)


def board(delivery_date, customer):
	"""[order] of one customer for one delivery day: varieties (ordered, packed), boxes (mono/mixed) and totals,
	from the farm's app; empty where no app reports packing."""
	for path in frappe.get_hooks("webstore_packing_board") or []:
		try:
			return frappe.get_attr(path)(customer, getdate(delivery_date)) or []
		except Exception:
			frappe.log_error("Webstore portal: packing board", frappe.get_traceback())
			return []
	return []


def default_date(dates):
	"""Today's date when it has orders, else the next one with orders, else the last."""
	today = nowdate()
	upcoming = [d for d in dates if d >= today]
	return upcoming[0] if upcoming else (dates[-1] if dates else today)
