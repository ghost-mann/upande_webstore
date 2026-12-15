def get_context(context):
	"""Open to anyone, logged in or not: it is the one /portal page that is
	not the customer's own account, and it skips the portal's login guard.
	It sits under /portal because Frappe ships its own /contact page and the
	app does not take routes outside its own prefixes."""
	from upande_webstore.theme.features import require

	require("contact")
	context.no_cache = 1
	return context
