import frappe

from upande_webstore.services.bunches import stems_per_bunch
from upande_webstore.services.pricing import get_listing_price, get_variant_price_range
from upande_webstore.services.stock import get_stock_info


def _store_product_names(store):
	"""Every `Webstore Product` name visible in `store` (a slug).

	Membership is the `stores` child table when it has any rows at all - a
	product listed under several storefronts. An empty table falls back to
	the product's own `primary_store` (blank meaning the default store), so
	an unscoped product still shows in exactly the one catalogue it always
	has - its own, never nothing and never every store at once.
	"""
	from upande_webstore.services.store import DEFAULT_SLUG

	explicit = frappe.get_all("Webstore Product Store", filters={"webstore": store}, pluck="parent")
	assigned = frappe.get_all("Webstore Product Store", pluck="parent", distinct=True)

	filters = {"name": ["not in", assigned]} if assigned else {}
	filters["primary_store"] = ["in", ("", store)] if store == DEFAULT_SLUG else store
	implicit = frappe.get_all("Webstore Product", filters=filters, pluck="name")

	return list(set(explicit) | set(implicit))


def _apply_store_filter(filters):
	"""Narrow `filters` (a dict of Webstore Product filters, mutated in
	place) to the resolved store's catalogue - or leave it untouched when no
	store resolves at all, which is what keeps a site with no `Webstore` row
	yet (before Task 1's patch has ever run) showing every product exactly
	as it did before this feature existed."""
	from upande_webstore.services.store import current_store

	store = current_store()
	if store:
		filters["name"] = ["in", _store_product_names(store.name)]
	return filters


def product_for_item(item_code, published_only=True):
	"""The Webstore Product an orderable item belongs to.

	A product published as a template is ordered as one of its variants - the
	page resolves the chosen stem length to e.g. Athena-40cm - so a variant
	belongs to its template's product. A disabled item belongs to none."""
	item = frappe.db.get_value("Item", item_code, ["variant_of", "disabled"], as_dict=True)
	if not item or item.disabled:
		return None
	filters = {"published": 1} if published_only else {}
	for code in (item_code, item.variant_of):
		if code:
			product = frappe.db.get_value("Webstore Product", {"item": code, **filters})
			if product:
				return product
	return None


def is_in_current_store(product):
	"""Is this `Webstore Product` (by name) part of the resolved store's
	catalogue?

	The listing pages filter the catalogue, but a cart or wishlist call names
	a product directly, so without this a crafted request could put a dairy
	product into the flower store's cart — the listing would hide it and the
	cart would still carry it into a Sales Order stamped with the wrong shop.
	Answered per product rather than by reusing _store_product_names, which
	pulls the whole catalogue back to compare one name against it.
	"""
	from upande_webstore.services.store import DEFAULT_SLUG, current_store

	store = current_store()
	if not store:
		# No store resolved at all (a site whose patch has never run): the
		# catalogue is unfiltered, so nothing is out of store either.
		return True
	rows = frappe.get_all("Webstore Product Store", filters={"parent": product}, pluck="webstore")
	if rows:
		return store.name in rows
	primary = frappe.db.get_value("Webstore Product", product, "primary_store") or DEFAULT_SLUG
	return primary == store.name


def get_products(
	search=None,
	category=None,
	featured_only=False,
	start=0,
	page_length=12,
	crop=None,
	color=None,
	grouped=False,
):
	from upande_webstore.services import grouping

	filters = _catalogue_filters(category=category, crop=crop, color=color)
	if featured_only:
		filters["featured"] = 1
	cfg = grouping.config()
	grouped = grouped and (cfg.by_crop or cfg.by_color)
	if grouped:
		# a group is shown whole: no page cuts through it
		start, page_length = 0, 0
	or_filters = None
	if search:
		like = f"%{search}%"
		or_filters = [
			["web_title", "like", like],
			["short_description", "like", like],
			["item", "like", like],
		]
	fields = ["name", "web_title", "route", "image", "short_description", "item", "category", "featured"]
	products = frappe.get_all(
		"Webstore Product",
		filters=filters,
		or_filters=or_filters,
		fields=fields,
		order_by="featured desc, web_title asc",
		start=start,
		page_length=page_length,
	)
	if search:
		total = len(
			frappe.get_all("Webstore Product", filters=filters, or_filters=or_filters, pluck="name")
		)
	else:
		total = frappe.db.count("Webstore Product", filters)
	for product in products:
		# Item is not readable by Guest on newer frappe; the storefront must not
		# require exposing it, so read the two fields directly rather than via
		# a permission-checked cached document (one query instead of two).
		item_fields = frappe.db.get_value(
			"Item", product["item"], ["has_variants", "image"], as_dict=True
		) or {}
		has_variants = item_fields.get("has_variants")
		product["has_variants"] = has_variants
		# most people attach the photo to the Item in ERPNext, so use that when
		# the listing has none of its own
		if not product.get("image"):
			product["image"] = item_fields.get("image")
		product["price"] = None if has_variants else get_listing_price(product["item"])
		# a template has no price of its own; show the range across its variants
		product["price_range"] = (
			get_variant_price_range(product["item"]) if has_variants else None
		)
		product["stock"] = None if has_variants else get_stock_info(product["item"])
		product["bunch"] = 1 if has_variants else stems_per_bunch(product["item"])
	result = {"products": products, "total": total}
	if grouped:
		result["groups"] = grouping.group(products)
	return result


def _catalogue_filters(category=None, crop=None, color=None):
	"""Webstore Product filters for the catalogue: published, in this store, in the published crops (in `crop` when
	given) when Group by Crop is on, of `color` when Group by Colour is on."""
	from upande_webstore.services import grouping

	filters = _apply_store_filter({"published": 1})
	allowed = grouping.categories_for(crop)
	# a category is its item group and every group under it: Spray Roses takes Spray Roses - Garden too
	within = grouping.subtree(category) if category else None
	if allowed is not None:
		if category:
			filters["category"] = ["in", [c for c in within if c in allowed] or [""]]
		else:
			filters["category"] = ["in", allowed or [""]]
	elif category:
		filters["category"] = ["in", within]
	if color and grouping.config().by_color:
		filters["item"] = ["in", grouping.items_of_color(color) or [""]]
	return filters


def get_crops():
	"""The storefront's crop list: [{value, label, count}] of the published crops with products, when Group by Crop
	is on."""
	from upande_webstore.services import grouping

	cfg = grouping.config()
	if not cfg.by_crop:
		return []
	mapping = grouping.crop_of_category()
	counts = {}
	for c in frappe.get_all("Webstore Product", filters=_catalogue_filters(), pluck="category"):
		owner = mapping.get(c)
		if owner:
			counts[owner] = counts.get(owner, 0) + 1
	return [{"value": c.value, "label": c.label, "count": counts[c.value]} for c in cfg.crops if counts.get(c.value)]


def get_colors(category=None, crop=None):
	"""The storefront's colour list: [{value, label, count}] of the products shown, when Group by Colour is on."""
	from upande_webstore.services import grouping

	if not grouping.config().by_color:
		return []
	items = frappe.get_all(
		"Webstore Product", filters=_catalogue_filters(category=category, crop=crop), pluck="item"
	)
	colors = grouping.colors_of(set(items))
	counts = {}
	for item in items:
		color = colors.get(item)
		if color:
			counts[color] = counts.get(color, 0) + 1
	return [{"value": c, "label": c, "count": n} for c, n in sorted(counts.items())]


def get_categories(crop=None):
	"""The storefront's category filter list.

	A farm's curated `categories` table on Webstore Settings wins once it has
	rows: table order (operators drag rows to reorder), published rows only,
	`label` for display when set else the Item Group's own name. Empty table
	falls back to deriving the list from published products, alphabetically,
	exactly as before this table existed — so the feature is inert until an
	operator configures it.

	Every entry carries both `value` (the Item Group name stored on
	Webstore Product.category — what /store?category= must keep matching, so
	a display rename never breaks a bookmark or the filter itself) and
	`label` (what the storefront prints).
	"""
	from collections import Counter

	from upande_webstore.services.settings import get_settings

	categories = frappe.get_all("Webstore Product", filters=_catalogue_filters(crop=crop), pluck="category")
	counts = Counter(c for c in categories if c)

	configured = get_settings().get("categories") or []
	if configured:
		entries = []
		for row in configured:
			if not row.published:
				continue
			count = counts.get(row.item_group, 0)
			if not count:
				# a configured category with no published products behind it
				# would just be a link to an empty page
				continue
			entries.append(
				{"value": row.item_group, "label": row.label or row.item_group, "count": count}
			)
		return entries

	return [{"value": name, "label": name, "count": count} for name, count in sorted(counts.items())]
