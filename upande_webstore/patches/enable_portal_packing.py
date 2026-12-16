import frappe


def execute():
	"""The portal's Packing page, on a site whose farm app reports packing."""
	if not frappe.db.exists("DocType", "Webstore Settings"):
		return
	frappe.reload_doc("upande_webstore", "doctype", "webstore_settings")
	if frappe.get_hooks("webstore_packing_board"):
		frappe.db.set_single_value("Webstore Settings", "enable_packing", 1)
