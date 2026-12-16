"""Product grouping on the storefront: by crop (Webstore Settings > Crops, each an Item Group whose sub-groups are
its categories) and by colour (an Item field, Webstore Settings > Item Colour Field).

With Group by Crop on, the catalogue is the published crops' products: both when Standard and Spray are published,
Standard alone when only it is. With Group by Colour on, each crop's products are grouped by colour."""

import frappe

from upande_webstore.services.settings import get_settings

OTHER = "Other"


def config():
	settings = get_settings()
	crops = []
	if settings.get("group_by_crop"):
		crops = [
			frappe._dict(value=r.item_group, label=r.label or r.item_group)
			for r in settings.get("crops") or []
			if r.published and r.item_group
		]
	field = (settings.get("color_field") or "custom_color").strip()
	by_color = bool(settings.get("group_by_color")) and frappe.get_meta("Item").has_field(field)
	return frappe._dict(by_crop=bool(crops), crops=crops, by_color=by_color, color_field=field)


def subtree(item_group):
	"""`item_group` and every item group under it (just itself when it is no item group)."""
	return _subtree(item_group) or [item_group]


def _subtree(item_group):
	bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
	if not bounds:
		return []
	return frappe.get_all(
		"Item Group",
		filters={"lft": [">=", bounds.lft], "rgt": ["<=", bounds.rgt]},
		pluck="name",
	)


def crop_of_category():
	"""{category (Item Group): crop value} for every category under a published crop."""
	out = {}
	for crop in config().crops:
		for name in _subtree(crop.value):
			out.setdefault(name, crop.value)
	return out


def categories_for(crop=None):
	"""The categories the catalogue shows: under `crop`, else under any published crop; None when crops are off."""
	cfg = config()
	if not cfg.by_crop:
		return None
	mapping = crop_of_category()
	return [c for c, owner in mapping.items() if not crop or owner == crop]


def colors_of(items):
	"""{item: colour} by the configured Item field; blank colours are left out."""
	cfg = config()
	if not cfg.by_color or not items:
		return {}
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", list(items)]},
		fields=["name", cfg.color_field],
	)
	return {r.name: r.get(cfg.color_field) for r in rows if r.get(cfg.color_field)}


def split_colors(color):
	"""The colours a filter names: one, or several separated by commas (the storefront's multi-select)."""
	if isinstance(color, (list, tuple)):
		return [c for c in color if c]
	return [c.strip() for c in str(color or "").split(",") if c.strip()]


def items_of_color(color):
	"""The items of `color` -- or of any of several (a list, or a comma-separated string)."""
	cfg = config()
	colors = split_colors(color)
	if not colors:
		return []
	return frappe.get_all("Item", filters={cfg.color_field: ["in", colors]}, pluck="name")


def group(products):
	"""[{value, label, colors: [{label, products}]}]: crop sections (one unlabelled section when crops are off), each
	split by colour (one unlabelled group when colours are off)."""
	cfg = config()
	crop_for = crop_of_category() if cfg.by_crop else {}
	colors = colors_of({p["item"] for p in products})
	order = {c.value: i for i, c in enumerate(cfg.crops)}
	labels = {c.value: c.label for c in cfg.crops}
	sections = {}
	for p in products:
		crop = crop_for.get(p.get("category")) if cfg.by_crop else None
		color = (colors.get(p["item"]) or OTHER) if cfg.by_color else None
		p["crop"], p["color"] = crop, color
		section = sections.setdefault(crop, {"value": crop, "label": labels.get(crop), "colors": {}})
		section["colors"].setdefault(color, []).append(p)
	out = []
	for crop in sorted(sections, key=lambda c: order.get(c, len(order))):
		section = sections[crop]
		section["colors"] = [
			{"label": color, "products": section["colors"][color]}
			for color in sorted(section["colors"], key=lambda c: (c is None or c == OTHER, c or ""))
		]
		out.append(section)
	return out
