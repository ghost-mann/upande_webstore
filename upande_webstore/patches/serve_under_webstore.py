import frappe


def execute():
	"""Serve the store under /webstore on a site with no shop address: its pages and links move there, the old
	addresses redirect. A site whose shop address gateway lets only the bare paths through is left as it is."""
	if not frappe.db.exists("DocType", "Webstore Settings"):
		return
	frappe.reload_doc("upande_webstore", "doctype", "webstore_settings")
	if (frappe.db.get_single_value("Webstore Settings", "shop_address") or "").strip():
		return
	frappe.db.set_single_value("Webstore Settings", "serve_under_webstore", 1)
	frappe.clear_document_cache("Webstore Settings", "Webstore Settings")
	from upande_webstore.services.store import reroute_products

	reroute_products()
