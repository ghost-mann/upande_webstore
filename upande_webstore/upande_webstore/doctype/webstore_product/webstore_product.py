import frappe
from frappe.website.website_generator import WebsiteGenerator


class WebstoreProduct(WebsiteGenerator):
	website = frappe._dict(
		page_title_field="web_title",
		condition_field="published",
		template="templates/generators/webstore_product.html",
	)

	def make_route(self):
		"""One product, one canonical URL: `store/<title>` for the default
		store (unchanged from before multi-store existed), `<slug>/store/<title>`
		for any other. A blank primary_store belongs to the default store -
		see the field's own description."""
		from upande_webstore.services.store import DEFAULT_SLUG, url_prefix

		suffix = "store/" + self.scrub(self.web_title)
		primary = (self.primary_store or DEFAULT_SLUG).strip()
		route = suffix if primary == DEFAULT_SLUG else f"{primary}/{suffix}"
		# Serve Under /webstore: the product's page is there too
		return (url_prefix().strip("/") + "/" + route) if url_prefix() else route

	def validate(self):
		if self.has_value_changed("primary_store"):
			# WebsiteGenerator.set_route() only computes a route while
			# self.route is still blank; a primary store change must force
			# that recompute or the product keeps answering at its old URL.
			self.route = None
		super().validate()
		if not self.image:
			self.image = frappe.db.get_value("Item", self.item, "image")
		self.validate_box_type()

	def validate_box_type(self):
		"""A box that is not a box would silently fall back to the farm default,
		which looks like the setting being ignored. Say so, and name where box
		types come from on this site — it differs per farm."""
		from frappe import _

		if not self.box_type:
			return
		from upande_webstore.services.packing import box_source_hint, is_usable_box

		if not is_usable_box(self.box_type):
			frappe.throw(
				_("{0} is not a usable box type on this site. {1}").format(
					self.box_type, box_source_hint()
				),
				frappe.ValidationError,
			)

	def get_context(self, context):
		from upande_webstore.api.variants import get_attributes
		from upande_webstore.services.pricing import get_item_price
		from upande_webstore.services.stock import get_stock_info

		context.no_cache = 1
		# Item is not readable by Guest on newer frappe; the public product page
		# must not require exposing it, so read only the two fields this uses
		# rather than the whole document (context.item_doc was never read by
		# the template, so it is dropped rather than narrowed).
		item_fields = frappe.db.get_value(
			"Item", self.item, ["image", "has_variants"], as_dict=True
		) or {}
		# a photo set on the Item counts as the product photo
		context.image = self.image or item_fields.get("image")
		context.is_template = bool(item_fields.get("has_variants"))
		if context.is_template:
			from upande_webstore.services.pricing import get_variant_price_range

			context.attributes = get_attributes(self.item)
			context.price = None
			context.stock = None
			# so the page is not priceless before a length is chosen
			context.price_range = get_variant_price_range(self.item)
		else:
			context.attributes = []
			context.price_range = None
			context.price = get_item_price(self.item)
			context.stock = get_stock_info(self.item)
			from upande_webstore.services.bunches import stems_per_bunch

			context.bunch = stems_per_bunch(self.item)
		return context
