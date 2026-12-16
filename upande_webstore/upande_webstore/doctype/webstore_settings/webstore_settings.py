import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from upande_webstore.theme import fonts


class WebstoreSettings(Document):
	def validate(self):
		# not a submittable doctype; anything other than 0 makes the desk offer
		# Cancel/Amend on what should be a plain settings form
		if self.docstatus:
			self.docstatus = 0
		self.validate_font_url()
		self.validate_occasion()
		self.validate_boxes()
		self.validate_default_box_type()
		self.validate_guest_price_lists()
		self.apply_feature_dependencies()
		self.validate_shop_address()
		self.validate_stock_allocations()

	def validate_shop_address(self):
		from upande_webstore.services.shop import (
			CHECK_FRESH_MINUTES,
			_lines,
			check_is_fresh,
			normalise_shop_address,
			validate_extra_methods,
			validate_extra_pages,
		)

		validate_extra_pages(_lines(self.shop_extra_pages))
		validate_extra_methods(_lines(self.shop_extra_methods))

		self.shop_address = normalise_shop_address(self.shop_address) or ""
		if not self.shop_address:
			self.send_customers_to_shop = 0
			return
		before = self.get_doc_before_save()
		was_on = bool(before and before.send_customers_to_shop)
		if self.has_value_changed("shop_address"):
			if was_on and self.send_customers_to_shop:
				frappe.throw(
					_(
						"Switch off Send Customers to the Shop Address before changing the address, "
						"then check the new address and switch it back on."
					),
					frappe.ValidationError,
				)
			# a check of the old address says nothing about the new one
			self.shop_last_check_ok = None
		turning_on = self.send_customers_to_shop and not was_on
		if turning_on and not check_is_fresh(self.shop_last_check_ok):
			frappe.throw(
				_(
					"Check the shop address first: customers can only be sent there within "
					"{0} minutes of a successful check."
				).format(CHECK_FRESH_MINUTES),
				frappe.ValidationError,
			)
		if turning_on:
			self.warn_about_customer_desk_accounts()

	def warn_about_customer_desk_accounts(self):
		"""A warning, not a refusal: a staff member may also be linked to a
		customer on purpose (they stay on the ERP, which is right for them)."""
		from upande_webstore.services.shop import customer_logins_with_desk_accounts

		names = customer_logins_with_desk_accounts()
		if not names:
			return
		shown = ", ".join(names[:20]) + (_(" and {0} more").format(len(names) - 20) if len(names) > 20 else "")
		frappe.msgprint(
			_(
				"{0} login(s) linked to a customer are desk accounts (System Users), so the shop will "
				"refuse them as staff: {1}. If they are customers, make them Website Users - remove "
				"any role with desk access (e.g. Wiki User) - before telling them to use the shop."
			).format(len(names), shown),
			title=_("Customers with desk accounts"),
			indicator="orange",
		)

	def validate_stock_allocations(self):
		"""Each row names one variant, found from its variety and length.

		Taken is copied fresh from the allocation log on every save: a form
		opened before an order came in must not write its stale Taken back."""
		from upande_webstore.services import allocation

		seen = {}
		for row in self.get("stock_allocations") or []:
			row.length = (row.length or "").strip()
			row.item_code = _variant_for_length(row.variety, row.length)
			if row.item_code in seen:
				frappe.throw(
					_("Row {0}: {1} {2} is already allocated in row {3}.").format(
						row.idx, row.variety, row.length, seen[row.item_code]
					),
					frappe.ValidationError,
				)
			seen[row.item_code] = row.idx
			if flt(row.allocated) < 0:
				frappe.throw(_("Row {0}: Allocated can't be negative.").format(row.idx), frappe.ValidationError)
			row.taken = allocation.taken(row.item_code)
			row.remaining = flt(row.allocated) - row.taken

	def on_update(self):
		before = self.get_doc_before_save()
		if self.enable_stock_allocation and not (before and before.enable_stock_allocation):
			# orders already open when the switch goes on count from day one
			from upande_webstore.services import allocation

			allocation.recount()
		if before and bool(before.get("serve_under_webstore")) != bool(self.get("serve_under_webstore")):
			# product pages follow the store under /webstore, or back out of it
			frappe.clear_document_cache("Webstore Settings", "Webstore Settings")
			from upande_webstore.services.store import reroute_products

			reroute_products()
		self.reconcile_role_permissions()

	def reconcile_role_permissions(self):
		"""Apply the Roles section to real Custom DocPerms.

		Deliberately on_update, not validate: this writes Custom DocPerm
		records for *other* doctypes, a side effect with consequences well
		beyond this form, so it must run against the configuration that is
		actually about to be saved — after validate has had its say on what
		that configuration is — and exactly once per save, not once per
		validate call. A failure here must not pass silently: it is logged
		and re-raised, which rolls the whole save back rather than leaving
		Webstore Settings claiming a grant that was never actually applied.
		"""
		from upande_webstore.services import roles

		try:
			applied = roles.reconcile(self)
		except Exception:
			frappe.log_error(
				title=_("Webstore Settings role permission reconcile failed"),
				message=frappe.get_traceback(),
			)
			raise
		if applied != (self.applied_role_permissions or ""):
			self.db_set("applied_role_permissions", applied, update_modified=False)

	def validate_occasion(self):
		if not self.occasion:
			return
		from upande_webstore.theme import occasion

		if self.occasion not in occasion.list_names():
			frappe.throw(_("No shipped occasion named {0}.").format(self.occasion))

	def validate_default_box_type(self):
		"""The farm default is the box most cart lines actually get, so a typo
		here turns box enforcement off across the whole storefront while the form
		still says it is on: every line falls back to no box, get_pack_rate
		returns 0 and compute_boxes reports is_full. The field is an Autocomplete
		rather than a Link — the doctype box types live in differs per farm — so
		nothing but this check stands between a mistyped name and that silence.
		Blank is valid: it means "no farm default".

		Only checked when the value actually changed. Webstore Settings is one
		big form — Theme, Branding, nineteen feature toggles — and a default that
		was valid when it was set can go stale on its own: the box Item gets
		disabled, or the `Box Type` table gets emptied, with nobody touching this
		field. Without the change guard, an operator changing an unrelated colour
		hits a box-type error about a field they never touched, and a theme
		import (which saves the whole form including this field untouched)
		fails the same way. An operator who breaks it by
		setting it themselves still gets told at that moment, which is the point
		of the check; a stale value inherited from before no longer holds the
		whole form hostage."""
		if not self.default_box_type:
			return
		if not self.has_value_changed("default_box_type"):
			return
		from upande_webstore.services.packing import box_source_hint, is_usable_box

		if self.boxes:
			# this save's own table, not the stored one get_settings() still returns
			usable = {
				row.box_name
				for row in self.boxes
				if not frappe.utils.cint(row.disabled) and frappe.utils.cint(row.pack_rate) > 0
			}
			if self.default_box_type not in usable:
				frappe.throw(
					_("{0} is not an enabled box in the Boxes table.").format(self.default_box_type),
					frappe.ValidationError,
				)
			return
		if not is_usable_box(self.default_box_type):
			frappe.throw(
				_("{0} is not a usable box type on this site. {1}").format(
					self.default_box_type, box_source_hint()
				),
				frappe.ValidationError,
			)

	def validate_boxes(self):
		"""A box row names what a cart line stores, so the name must be unique,
		and a box with no stems per box would silently never be checked."""
		seen = set()
		for row in self.boxes or []:
			row.box_name = (row.box_name or "").strip()
			if row.box_name in seen:
				frappe.throw(
					_("Box {0} is listed twice. Each box needs its own name.").format(row.box_name),
					frappe.ValidationError,
				)
			seen.add(row.box_name)
			if frappe.utils.cint(row.pack_rate) <= 0:
				frappe.throw(
					_("Box {0}: enter how many stems fill one box.").format(row.box_name),
					frappe.ValidationError,
				)

	def validate_guest_price_lists(self):
		"""Every row offered to guests must actually be usable, and the table
		as a whole must resolve unambiguously.

		A visitor picks a *currency*, not a price list, so two rows sharing a
		currency could never be told apart by the picker — and a row pointing
		at a buying-only or disabled price list would let a guest choose a
		list that was never meant to be public. Both are refused at save time
		rather than discovered later as a silently-skipped row (see
		pricing.get_offered_price_lists, which re-checks the same two things
		live, since a row valid at save can still go stale afterwards).
		"""
		seen_currencies = {}
		default_seen = False
		for row in self.guest_price_lists or []:
			info = frappe.db.get_value(
				"Price List", row.price_list, ["enabled", "selling", "currency"], as_dict=True
			)
			if not info or not info.enabled or not info.selling:
				frappe.throw(
					_("{0} must be an enabled, selling price list to be offered to guests.").format(
						row.price_list
					)
				)
			if info.currency in seen_currencies:
				frappe.throw(
					_(
						"{0} and {1} are both priced in {2}. Only one guest price list per "
						"currency may be offered, since the visitor picks a currency."
					).format(seen_currencies[info.currency], row.price_list, info.currency)
				)
			seen_currencies[info.currency] = row.price_list
			if row.is_default:
				if default_seen:
					frappe.throw(_("Only one guest price list may be marked Default."))
				default_seen = True

	def apply_feature_dependencies(self):
		# the drawer has nothing to show without a cart
		if not self.enable_cart and self.enable_cart_drawer:
			self.enable_cart_drawer = 0

		# "Sales order only" says the sales order IS the checkout, so the flag
		# that gates it cannot stay off: the cart page would render no checkout
		# button at all and place_order would refuse both modes, leaving a buyer
		# with a full basket and no way out and nothing on screen explaining why
		if self.checkout_mode == "Sales order only" and not self.enable_direct_order:
			self.enable_direct_order = 1

	def validate_font_url(self):
		url = (self.google_fonts_url or "").strip()
		if url and not fonts.is_allowed_url(url):
			frappe.throw(
				_("Google Fonts URL must be an https link to {0}.").format(fonts.ALLOWED_FONT_HOST)
			)
		for role in ("sans", "display", "mono"):
			if self.get(f"font_{role}") == "Custom" and not self.get(f"font_{role}_name"):
				frappe.throw(_("Set a family name for the custom {0} font.").format(role))


def _variant_for_length(variety, length):
	"""The variant of `variety` carrying `length` as an attribute value."""
	if not frappe.db.get_value("Item", variety, "has_variants"):
		frappe.throw(
			_("{0} is not a variety with lengths (an item template).").format(variety),
			frappe.ValidationError,
		)
	variants = frappe.get_all("Item", filters={"variant_of": variety}, pluck="name")
	matches = sorted(
		set(
			frappe.get_all(
				"Item Variant Attribute",
				filters={"parent": ["in", variants or [""]], "parenttype": "Item", "attribute_value": length},
				pluck="parent",
			)
		)
	)
	if len(matches) == 1:
		return matches[0]
	if len(matches) > 1:
		frappe.throw(
			_("{0} {1} matches more than one item: {2}.").format(variety, length, ", ".join(matches)),
			frappe.ValidationError,
		)
	lengths = sorted(
		set(
			frappe.get_all(
				"Item Variant Attribute",
				filters={"parent": ["in", variants or [""]], "parenttype": "Item"},
				pluck="attribute_value",
			)
		)
	)
	frappe.throw(
		_("{0} has no {1} length. Its lengths are: {2}.").format(variety, length, ", ".join(lengths) or _("none")),
		frappe.ValidationError,
	)
