app_name = "upande_webstore"
app_title = "Webstore"
app_publisher = "Upande"
app_description = "E-commerce webstore and customer portal for ERPNext v16"
app_email = "james@upande.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": "upande_webstore",
		"logo": "/assets/upande_webstore/images/upande-logo.png",
		"title": "Webstore",
		# /desk, not /app: this is the route the deployed sites serve the desk on
		# (e.g. https://mona-flowers.upande.com/desk/upande-webstore), and it is
		# where ERPNext's own apps-screen entry points too
		"route": "/desk/upande-webstore",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/upande_webstore/css/upande_webstore.css"
# Animated logos play only on hover -- see the file.
app_include_js = "/assets/upande_webstore/js/hover_logos.js"

# include js, css files in header of web template
# web_include_css = "/assets/upande_webstore/css/upande_webstore.css"
web_include_css = ["/assets/upande_webstore/css/tailwind.css", "webstore.bundle.css"]
web_include_js = "webstore.bundle.ts"

# inject webstore appearance (images, brand colors) into every website page context
update_website_context = ["upande_webstore.services.settings.update_website_context"]

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "upande_webstore/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "upande_webstore/public/icons.svg"

# Website Routing
# ----------------

# A non-default store's storefront lives at /<slug>/store, /<slug>/cart and
# /<slug>/wishlist; the default store keeps the bare /store, /cart, /wishlist
# it has always had (no rule needed - those paths are the www/ files
# themselves). Each rule only has to land the request on the same controller
# the unprefixed page already uses; www/store.py's own get_context() (via
# services.store.current_store_or_404) is what turns <slug> into a resolved
# store or a 404 - werkzeug's route match only has to pick the right file.
website_route_rules = [
	# Webstore Settings > Serve Under /webstore: every page also answers under /webstore (old addresses redirect
	# there while it is on -- services.store._redirect_to_prefix)
	{"from_route": "/webstore/store", "to_route": "store"},
	{"from_route": "/webstore/cart", "to_route": "cart"},
	{"from_route": "/webstore/wishlist", "to_route": "wishlist"},
	{"from_route": "/webstore/signup", "to_route": "signup"},
	{"from_route": "/webstore/portal", "to_route": "portal"},
	{"from_route": "/webstore/portal/account", "to_route": "portal/account"},
	{"from_route": "/webstore/portal/claim", "to_route": "portal/claim"},
	{"from_route": "/webstore/portal/claims", "to_route": "portal/claims"},
	{"from_route": "/webstore/portal/contact", "to_route": "portal/contact"},
	{"from_route": "/webstore/portal/invoice", "to_route": "portal/invoice"},
	{"from_route": "/webstore/portal/invoices", "to_route": "portal/invoices"},
	{"from_route": "/webstore/portal/issue", "to_route": "portal/issue"},
	{"from_route": "/webstore/portal/order", "to_route": "portal/order"},
	{"from_route": "/webstore/portal/orders", "to_route": "portal/orders"},
	{"from_route": "/webstore/portal/packing", "to_route": "portal/packing"},
	{"from_route": "/webstore/portal/quotation", "to_route": "portal/quotation"},
	{"from_route": "/webstore/portal/quotations", "to_route": "portal/quotations"},
	{"from_route": "/webstore/portal/statement", "to_route": "portal/statement"},
	{"from_route": "/webstore/portal/support", "to_route": "portal/support"},
	{"from_route": "/webstore/<slug>/store", "to_route": "store"},
	{"from_route": "/webstore/<slug>/cart", "to_route": "cart"},
	{"from_route": "/webstore/<slug>/wishlist", "to_route": "wishlist"},
	{"from_route": "/<slug>/store", "to_route": "store"},
	{"from_route": "/<slug>/cart", "to_route": "cart"},
	{"from_route": "/<slug>/wishlist", "to_route": "wishlist"},
]

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# frappe consults this only once Role.home_page and
# Portal Settings.default_portal_home both come up empty - see the docstring
# on get_website_user_home_page for the precedence this defers to
get_website_user_home_page = "upande_webstore.services.portal.get_website_user_home_page"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "upande_webstore.utils.jinja_methods",
# 	"filters": "upande_webstore.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "upande_webstore.install.before_install"
# after_install = "upande_webstore.install.after_install"
after_install = "upande_webstore.setup.install.after_install"
after_migrate = "upande_webstore.setup.install.after_migrate"

# Uninstallation
# ------------

# before_uninstall = "upande_webstore.uninstall.before_uninstall"
# after_uninstall = "upande_webstore.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "upande_webstore.utils.before_app_install"
# after_app_install = "upande_webstore.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "upande_webstore.utils.before_app_uninstall"
# after_app_uninstall = "upande_webstore.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "upande_webstore.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "upande_webstore.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	# ERPNext's quotation -> sales order mapper drops custom fields, so the
	# buyer's requested shipping date and dropoff have to be carried across
	# explicitly. Fires for desk conversions too, not just the portal.
	"Sales Order": {
		"before_insert": "upande_webstore.services.conversion.carry_webstore_fields",
		# stock allocation follows each webstore order as it stands; on_change
		# also fires on db_set, which is how ERPNext sets status
		"on_change": [
			"upande_webstore.services.allocation.on_change",
			# every open storefront window shows the stems it took or freed
			"upande_webstore.services.live_stock.order_changed",
		],
		"on_trash": "upande_webstore.services.allocation.on_trash",
	},
	# a basket's stems leave (or come back to) what every other open window shows
	"Webstore Cart": {
		"on_update": "upande_webstore.services.live_stock.cart_changed",
		"on_trash": "upande_webstore.services.live_stock.cart_changed",
	},
	"Quotation": {
		"on_change": "upande_webstore.services.allocation.on_change",
		"on_trash": "upande_webstore.services.allocation.on_trash",
	},
	# A desk-bearing role granted to a portal customer flips frappe's own
	# user_type to System User silently (User.has_desk_access) - this refuses
	# the save outright so that promotion can never happen for someone this
	# app granted portal access to. See guard_desk_access_for_portal_customers.
	"User": {
		"validate": "upande_webstore.services.provisioning.guard_desk_access_for_portal_customers",
	},
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"upande_webstore.tasks.all"
# 	],
# 	"daily": [
# 		"upande_webstore.tasks.daily"
# 	],
# 	"hourly": [
# 		"upande_webstore.tasks.hourly"
# 	],
# 	"weekly": [
# 		"upande_webstore.tasks.weekly"
# 	],
# 	"monthly": [
# 		"upande_webstore.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "upande_webstore.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "upande_webstore.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "upande_webstore.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "upande_webstore.task.get_dashboard_data"
# }

override_doctype_dashboards = {
	"Customer": "upande_webstore.dashboards.claims.customer",
	"Sales Invoice": "upande_webstore.dashboards.claims.sales_invoice",
	"Delivery Note": "upande_webstore.dashboards.claims.delivery_note",
	"Contact": "upande_webstore.dashboards.claims.contact",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# sends a portal customer past frappe's unbranded /me page and into the
# portal instead - see redirect_me_to_portal's docstring for why this is a
# before_request hook and not the get_website_user_home_page hook above,
# which only fires on login.
before_request = [
	# first: a customer sent to the shop address needs nothing else resolved here
	"upande_webstore.services.shop.before_request",
	"upande_webstore.services.store.resolve_webstore_prefix",
	"upande_webstore.services.portal.redirect_me_to_portal",
]
# marks responses to requests recognised as coming through the shop gateway
after_request = ["upande_webstore.services.shop.after_request"]

# staff sign in on the ERP, customers on the shop address
on_login = ["upande_webstore.services.shop.on_login"]

scheduler_events = {
	# warns System Managers if the shop address stops answering
	"daily": [
		"upande_webstore.services.shop.daily_watch",
		# ERPNext expires quotations with a bare SQL update that fires no hook
		"upande_webstore.services.allocation.daily",
	],
}

# Job Events
# ----------
# before_job = ["upande_webstore.utils.before_job"]
# after_job = ["upande_webstore.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"upande_webstore.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


standard_portal_menu_items = [
	{"title": "Store", "route": "/store", "role": "Customer"},
	{"title": "Cart", "route": "/cart", "role": "Customer"},
	{"title": "Wishlist", "route": "/wishlist", "role": "Customer"},
	{"title": "My Dashboard", "route": "/portal", "role": "Customer"},
	{"title": "Quotations", "route": "/portal/quotations", "role": "Customer"},
	{"title": "Orders", "route": "/portal/orders", "role": "Customer"},
	{"title": "Invoices", "route": "/portal/invoices", "role": "Customer"},
	{"title": "Statement", "route": "/portal/statement", "role": "Customer"},
	{"title": "Support", "route": "/portal/support", "role": "Customer"},
	{"title": "Account", "route": "/portal/account", "role": "Customer"},
]
