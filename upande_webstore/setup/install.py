import json
import os

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

# The workspace body is a Custom HTML Block — a tile grid, matching the
# navigation blocks upande_scp and upande_crm ship on the same production
# site. It cannot ship as a module fixture: `Custom HTML Block` is not in
# Frappe's IMPORTABLE_DOCTYPES, so `sync_all()` walks straight past it, and
# the workspace JSON only ever references it by name. Hence this upsert.
#
# The markup lives in upande_webstore/custom_html_block/ as real
# .html/.css/.js files rather than as strings in here, so it stays diffable
# and editable without touching this module.
NAVIGATION_BLOCK = "Webstore Navigation"
_BLOCK_DIR = "custom_html_block"
_BLOCK_SLUG = "webstore_navigation"

WEBSTORE_CUSTOM_FIELDS = {
	"Quotation": [
		{
			"fieldname": "webstore_section",
			"fieldtype": "Section Break",
			"label": "Webstore",
			"insert_after": "order_type",
			"collapsible": 1,
		},
		{
			"fieldname": "customer_po_reference",
			"fieldtype": "Data",
			"label": "Customer PO Reference",
			"insert_after": "webstore_section",
			"read_only": 1,
		},
		{
			"fieldname": "webstore_notes",
			"fieldtype": "Small Text",
			"label": "Webstore Notes",
			"insert_after": "customer_po_reference",
			"read_only": 1,
		},
		{
			"fieldname": "webstore_shipping_date",
			"fieldtype": "Date",
			"label": "Requested Shipping Date",
			"insert_after": "webstore_notes",
			"read_only": 1,
		},
		{
			"fieldname": "webstore_dropoff_points",
			"fieldtype": "Small Text",
			"label": "Dropoff Points",
			"insert_after": "webstore_shipping_date",
			"read_only": 1,
		},
		{
			"fieldname": "webstore_portal_status",
			"fieldtype": "Select",
			"label": "Portal Status",
			"options": "\nAccepted\nDeclined",
			"insert_after": "webstore_notes",
			"read_only": 1,
		},
		{
			# Which storefront this quotation came from - the one thing
			# checkout can tell the desk that nothing else on the document
			# does, now that one site can run more than one shop.
			"fieldname": "custom_webstore",
			"fieldtype": "Link",
			"label": "Webstore",
			"options": "Webstore",
			"insert_after": "webstore_portal_status",
			"read_only": 1,
		},
	],
	# Direct webstore orders carry the customer's notes too. The PO reference
	# uses Sales Order's own standard po_no field rather than a custom one.
	"Sales Order": [
		{
			"fieldname": "webstore_section",
			"fieldtype": "Section Break",
			"label": "Webstore",
			"insert_after": "order_type",
			"collapsible": 1,
		},
		{
			"fieldname": "webstore_notes",
			"fieldtype": "Small Text",
			"label": "Webstore Notes",
			"insert_after": "webstore_section",
			"read_only": 1,
		},
		{
			"fieldname": "webstore_dropoff_points",
			"fieldtype": "Small Text",
			"label": "Dropoff Points",
			"insert_after": "webstore_notes",
			"read_only": 1,
		},
		{
			"fieldname": "custom_has_mixed_boxes",
			"fieldtype": "Check",
			"label": "Mixed Box Grading",
			"insert_after": "webstore_dropoff_points",
			"default": "0",
		},
		{
			# Which storefront this order came from - see Quotation.custom_webstore.
			"fieldname": "custom_webstore",
			"fieldtype": "Link",
			"label": "Webstore",
			"options": "Webstore",
			"insert_after": "custom_has_mixed_boxes",
			"read_only": 1,
		},
	],
	# Line-level box detail, on both the quotation and the order. `custom_`
	# rather than `webstore_` because these are the names ops already reads on
	# live; matching them is the point of sourcing box types from Items.
	"Quotation Item": [
		{
			# options is resolved per site by _resolved_fields(): the doctype a
			# farm keeps its box types in differs, and a Link cannot be shipped
			# pointing at one of them.
			"fieldname": "custom_box_type",
			"fieldtype": "Link",
			"label": "Box Type",
			"insert_after": "qty",
			"read_only": 1,
		},
		{
			"fieldname": "custom_pack_rate",
			"fieldtype": "Float",
			"label": "Pack Rate",
			"insert_after": "custom_box_type",
			"read_only": 1,
		},
		{
			"fieldname": "custom_number_of_boxes",
			"fieldtype": "Int",
			"label": "Number of Boxes",
			"insert_after": "custom_pack_rate",
			"read_only": 1,
		},
	],
	"Sales Order Item": [
		{
			# options is resolved per site by _resolved_fields(): the doctype a
			# farm keeps its box types in differs, and a Link cannot be shipped
			# pointing at one of them.
			"fieldname": "custom_box_type",
			"fieldtype": "Link",
			"label": "Box Type",
			"insert_after": "qty",
			"read_only": 1,
		},
		{
			"fieldname": "custom_pack_rate",
			"fieldtype": "Float",
			"label": "Pack Rate",
			"insert_after": "custom_box_type",
			"read_only": 1,
		},
		{
			"fieldname": "custom_number_of_boxes",
			"fieldtype": "Int",
			"label": "Number of Boxes",
			"insert_after": "custom_pack_rate",
			"read_only": 1,
		},
	],
	# Box types are Items, so the storefront and the packing floor share one
	# source. These two are `custom_`-prefixed rather than `webstore_` on
	# purpose: they are the field names ops already reads on live, where
	# upande_harvest created them. This is also what makes the feature
	# usable on a farm that has no harvest app to create them.
	# create_custom_fields *updates* fields that already exist rather than
	# skipping them, so create_webstore_custom_fields filters out everything the
	# site already has, whatever shape it is in.
	"Item": [
		{
			# Fresh installs get the box fields in their own collapsible
			# section rather than floating loose in whatever section
			# stock_uom happens to sit in. Create-only means a site that
			# already has custom_is_box positioned the old way still gets
			# this section created, but that field is never moved into it —
			# exactly the "existing means untouched" rule below.
			"fieldname": "custom_webstore_packing_section",
			"fieldtype": "Section Break",
			"label": "Webstore Packing",
			"insert_after": "stock_uom",
			"collapsible": 1,
		},
		{
			"fieldname": "custom_is_box",
			"fieldtype": "Check",
			"label": "Is Box",
			"insert_after": "custom_webstore_packing_section",
			"default": "0",
			"search_index": 1,
		},
		{
			"fieldname": "custom_pack_rate",
			"fieldtype": "Float",
			"label": "Pack Rate",
			"insert_after": "custom_is_box",
			"description": "Stems this box holds. Leave at 0 and the storefront will not box-validate orders using it.",
		},
	],
}


def create_webstore_custom_fields():
	"""Create the fields this site is missing, and touch nothing it already has.

	`create_custom_fields` updates *every* changed property of an existing field,
	not only the ones we would think to compare. On Karen Roses that would repoint
	`Sales Order Item.custom_box_type` away from its own `Box Type` doctype and
	orphan 5,019 values, and flip `custom_number_of_boxes` and `Quotation
	Item.custom_pack_rate` to read-only under the staff who edit them today.
	None of those fields is ours, so the installer is create-only: existing means
	untouched, whatever shape it is in. Fields the site models differently are
	logged; ones matching our own definition are not, or every migrate of every
	site would file an Error Log entry nobody needs to read.

	Run twice on purpose. On a fresh site no box source resolves yet, so the
	first pass creates `Item.custom_is_box` and `Item.custom_pack_rate` and
	skips `custom_box_type` for want of anything to link to — and creating those
	two Item fields is itself what makes Items a box source. Re-resolving and
	running again lands `custom_box_type` now rather than at the next migrate.
	The second pass creates nothing on a site whose source already resolved.

	One narrow exception to create-only follows the two create passes: a
	`custom_box_type` this app created, still empty, gets repointed if the box
	source it was linked to at creation time has since changed — a farm whose
	`Box Type` table filled in later than the field did. See
	`_repoint_unused_box_type_fields` for why an empty Link is safe to rewrite
	and a populated one, Karen Roses' 5,019 values among them, is not.
	"""
	from upande_webstore.services import packing

	# Cleared before pass one too, not just between passes: if anything earlier
	# in this migrate already resolved and cached the box source, pass one would
	# otherwise create custom_box_type against a stale target — and create-only
	# then makes that permanent.
	packing.clear_box_source_cache()
	_create_missing_fields()
	packing.clear_box_source_cache()
	notable = _create_missing_fields()
	if notable:
		frappe.log_error(
			title="Webstore custom fields skipped",
			message=(
				"This site models these fields differently; left untouched:\n" + "\n".join(notable)
			),
		)
	packing.clear_box_source_cache()
	_repoint_unused_box_type_fields()


def _create_missing_fields():
	missing, notable = _only_missing(_resolved_fields())
	# update=False: create_custom_fields reads its own "already exists" set from
	# the database, not from the frappe.get_meta() our _only_missing() filter
	# consulted. Left at the default (update=True), a field that a stale meta
	# reported as missing would fall into frappe's `elif update:` branch and get
	# rewritten instead of created — exactly the regression create-only exists to
	# prevent. This makes the guarantee hold at the API boundary too, rather than
	# resting on meta freshness alone.
	create_custom_fields(missing, ignore_validate=True, update=False)
	_record_created_fields(missing)
	return notable


def _load_created_fields():
	"""doctype -> set of fieldnames this app's own installer has itself
	created, as recorded by _record_created_fields below.

	Never inferred from a field's current shape or from what merely exists in
	Custom Field — only ever populated the moment create_custom_fields() has
	just created that exact row. This is the only way _repoint_unused_box_type_fields
	can tell "ours" from a same-named field another app defined before this
	app was ever installed (see its own docstring for why that distinction
	matters)."""
	raw = frappe.db.get_single_value("Webstore Settings", "created_custom_fields")
	if not raw:
		return {}
	try:
		data = json.loads(raw)
	except (TypeError, ValueError):
		return {}
	if not isinstance(data, dict):
		return {}
	return {
		doctype: set(fieldnames)
		for doctype, fieldnames in data.items()
		if isinstance(fieldnames, list)
	}


def _record_created_fields(missing):
	"""Persist that create_custom_fields() was just given `missing` and (bar
	an error it would itself raise) created every field in it — merged with
	whatever this app has recorded creating before, so a repeat migrate never
	forgets an earlier pass's fields.

	Written with frappe.db.set_single_value rather than through a loaded doc's
	.save(): this runs from install/migrate, often before or alongside a
	Webstore Settings save of its own, and a Single's tabSingles row is
	column-level storage — the same reasoning tests/utils.py's
	reset_portal_settings and this module's own normalise_settings_docstatus
	already rely on to avoid contending with another save in flight.
	"""
	if not missing:
		return
	created = _load_created_fields()
	changed = False
	for doctype, fields in missing.items():
		bucket = created.setdefault(doctype, set())
		for df in fields:
			if df["fieldname"] not in bucket:
				bucket.add(df["fieldname"])
				changed = True
	if not changed:
		return
	frappe.db.set_single_value(
		"Webstore Settings",
		"created_custom_fields",
		json.dumps({doctype: sorted(fieldnames) for doctype, fieldnames in created.items()}, sort_keys=True),
	)


def _resolved_fields():
	"""Our definitions with `custom_box_type` pointed at this site's box source.

	The doctype box types live in is a property of the farm, so a `custom_box_type`
	we are about to create must Link to whatever `packing.get_site_box_source()`
	resolved — `Box Type` on Karen Roses, `Item` on Mona. Shipping a hardcoded
	`Item` here is how a site whose box source is `Box Type` ends up with a
	quotation field the checkout can never write to.

	With no source at all there is nothing to link to and packing is inert, so
	the field is not created. The other box fields are unconditional: they hold
	plain numbers and cost nothing on a site that never fills them.
	"""
	# deferred: services.packing pulls in the settings/doctype stack, which is
	# not importable at the point hooks load install.py during app installation
	from upande_webstore.services import packing

	source = packing.get_site_box_source()
	resolved = {}
	for doctype, fields in WEBSTORE_CUSTOM_FIELDS.items():
		keep = []
		for df in fields:
			if df["fieldname"] == "custom_box_type" and df["fieldtype"] == "Link":
				if not source:
					continue
				df = dict(df, options=source.doctype)
			keep.append(df)
		resolved[doctype] = keep
	return resolved


def _only_missing(definitions):
	"""Split our field definitions into (to create, existing and worth reporting).

	Reads the doctype's meta rather than the Custom Field table so a standard
	field of the same name counts as present too.

	Every existing field is skipped, but only the ones shaped differently from
	ours are returned for the log. A steady-state site skips all fifteen on every
	migrate; reporting those would put an Error Log entry on every migrate of
	every site and teach operators to ignore the one that matters.

	Consequence of being create-only: changing one of our *own* shipped field
	definitions no longer rides along on `migrate`. A site that already has the
	old shape keeps it until an explicit patch alters it.
	"""
	missing = {}
	notable = []
	for doctype, fields in definitions.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		keep = []
		for df in fields:
			existing = meta.get_field(df["fieldname"])
			if existing:
				if _differs(existing, df):
					notable.append(
						"{0}.{1}: site has {2}/{3}, we ship {4}/{5}".format(
							doctype,
							df["fieldname"],
							existing.fieldtype,
							existing.options or "-",
							df["fieldtype"],
							df.get("options") or "-",
						)
					)
				continue
			keep.append(df)
		if keep:
			missing[doctype] = keep
	return missing, notable


def _differs(existing, ours):
	"""A different fieldtype, or a Link/Table pointing somewhere else.

	No longer decides anything — the installer skips every existing field — but
	it is what makes the skip log worth reading: a field that matches our shape
	is uninteresting, one that does not is a farm modelling boxes its own way.
	"""
	if existing.fieldtype != ours["fieldtype"]:
		return True
	if ours["fieldtype"] in ("Link", "Table", "Table MultiSelect"):
		return (existing.options or "") != (ours.get("options") or "")
	return False


def _box_type_field_doctypes():
	"""Doctypes whose shipped definition wants a `custom_box_type` Link."""
	return [
		doctype
		for doctype, fields in WEBSTORE_CUSTOM_FIELDS.items()
		if any(df["fieldname"] == "custom_box_type" and df["fieldtype"] == "Link" for df in fields)
	]


def box_type_field_mismatches():
	"""Every `custom_box_type` currently pointed away from this site's resolved
	box source: which doctype, what it targets now, what it should target, and
	how many rows already hold a value.

	Shared by `_repoint_unused_box_type_fields` below, which can act only on an
	empty Custom Field, and by `api.boxes.describe_source`, which must also
	surface a mismatch that pass cannot touch at all — a standard DocField, or
	a Link that already carries data — so an operator sees the problem even
	when nothing here can fix it.
	"""
	from upande_webstore.services import packing

	source = packing.get_site_box_source()
	if not source:
		return []
	out = []
	for doctype in _box_type_field_doctypes():
		if not frappe.db.exists("DocType", doctype):
			continue
		field = frappe.get_meta(doctype).get_field("custom_box_type")
		if not field or field.fieldtype != "Link":
			continue
		target = field.options or ""
		if target == source.doctype:
			continue
		rows = frappe.db.count(doctype, filters=[["custom_box_type", "!=", ""]])
		out.append(
			frappe._dict(
				doctype=doctype,
				targets=target,
				source=source.doctype,
				rows=rows,
				is_custom_field=bool(getattr(field, "is_custom_field", False)),
			)
		)
	return out


def _repoint_unused_box_type_fields():
	"""Rewrite a `custom_box_type` Link this app created, if it is still empty.

	Create-only never edits a field that already exists — including one this
	app created itself. That is exactly the hazard: a farm whose `Box Type`
	table is empty at install time gets `custom_box_type` linked to `Item`,
	and if they later populate `Box Type` the resolved source flips but
	nothing ever re-points the field. `api/checkout.py::_writable` then
	refuses to write box detail to it, because its `options` no longer match
	the resolved source — silently, with only an Error Log line to notice by.

	An empty Link has nothing to orphan *of ours* — but "empty" alone used to
	be treated as proof of that, and on a real site it is not. kaitet.local's
	`Quotation Item.custom_box_type` holds zero rows for the mundane reason
	that quotations have not used it yet, not because nobody owns it: another
	app models boxes through its own `Box Type` doctype and created that field
	long before this app was ever installed. Repointing it to `Item` would
	silently rewrite that app's schema. So this only ever acts on a field
	`_create_missing_fields` recorded creating itself (`created_custom_fields`
	on Webstore Settings) — never on one merely shaped like ours, and never on
	one this installer has only ever found already there. `Sales Order Item`
	on that same site is protected only by the accident of holding 31,878 rows;
	the fields that matter are the empty ones, which the row-count guard alone
	cannot tell apart from a field this app has every right to fix.

	Also restricted to a field currently pointed at `Item` or `Box Type` — the
	only two doctypes this app itself ever resolves as a box source. A field
	some other app pointed at, say, `Item Group` is that farm's own way of
	modelling something else, not a stale resolution of ours, and an empty
	Custom Field is not licence to relabel someone else's schema; describe_source
	still surfaces it so a human can decide.
	"""
	from upande_webstore.services import packing

	known_sources = ("Item", packing.BOX_TYPE_DOCTYPE)
	created = _load_created_fields()
	for mismatch in box_type_field_mismatches():
		if not mismatch.is_custom_field or mismatch.rows:
			continue
		if mismatch.targets not in known_sources:
			continue
		if "custom_box_type" not in created.get(mismatch.doctype, ()):
			continue
		name = frappe.db.get_value(
			"Custom Field", {"dt": mismatch.doctype, "fieldname": "custom_box_type"}, "name"
		)
		if not name:
			continue
		frappe.db.set_value("Custom Field", name, "options", mismatch.source)
		frappe.clear_cache(doctype=mismatch.doctype)
		frappe.log_error(
			title="Webstore custom_box_type repointed",
			message=(
				"{0}.custom_box_type held no data, so the installer repointed it "
				"from {1} to {2} to match this site's resolved box source."
			).format(mismatch.doctype, mismatch.targets or "-", mismatch.source),
		)


def _navigation_block_sources():
	import upande_webstore

	app_root = os.path.dirname(upande_webstore.__file__)
	base = os.path.join(app_root, _BLOCK_DIR, _BLOCK_SLUG)
	out = {}
	for field, ext in (("html", "html"), ("style", "css"), ("script", "js")):
		with open(f"{base}.{ext}", encoding="utf-8") as f:
			out[field] = f.read()
	return out


def ensure_navigation_block():
	"""Create or refresh the workspace's Custom HTML Block from the app's files.

	Safe to run on a site that has never heard of `Custom HTML Block` — some
	install profiles strip doctypes down — and safe to run twice: an existing
	block is updated in place rather than duplicated, matching the create-only
	discipline the rest of this module uses for fields, but here there is no
	"someone else's data" to protect, so every migrate simply overwrites the
	block from the shipped files. Anyone editing the block through the desk UI
	should expect the next migrate to reset it — edit the files instead.
	"""
	if not frappe.db.exists("DocType", "Custom HTML Block"):
		return
	src = _navigation_block_sources()
	if frappe.db.exists("Custom HTML Block", NAVIGATION_BLOCK):
		doc = frappe.get_doc("Custom HTML Block", NAVIGATION_BLOCK)
	else:
		doc = frappe.new_doc("Custom HTML Block")
		doc.name = NAVIGATION_BLOCK
	doc.update(src)
	# Public, and readable by anyone who can reach the workspace — matching
	# how upande_scp and upande_crm ship theirs. The Box Type tile hides
	# itself client-side when that doctype is absent or unreadable; roles
	# here would hide the whole grid instead of the one tile that needs it.
	doc.private = 0
	doc.set("roles", [])
	doc.save(ignore_permissions=True)


#: The desk tile, named after its label (Desktop Icon autonames from it) and the app's app_title: one word
DESKTOP_ICON = "Webstore"
#: What the tile was called before: renamed, not duplicated
OLD_DESKTOP_ICONS = ("Upande Webstore",)
DESKTOP_LABEL = DESKTOP_ICON
#: The workspace behind the tile. Frappe's grid seeder gives every public workspace a Link icon
#: under its app's tile, and an App tile with a visible child opens as a folder
WORKSPACE_ICON = "Upande Webstore"
# Animated SVG in the Upande CRM tile's style: a cart rolls in, a rose blooms in
# it, and the Upande arrow rises out, once, then rests as the plain Upande badge
# so the Upande tiles sit level. The desk draws it through <img>, where its CSS
# animation plays. The /apps launcher keeps the PNG from add_to_apps_screen.
DESKTOP_LOGO = "/assets/upande_webstore/images/upande-webstore-logo.svg"


def ensure_desktop_icon():
	"""Create the app's tile on the desk's Apps screen.

	The tile is a `Desktop Icon` row — not the Workspace, not the Workspace
	Sidebar, and not the `add_to_apps_screen` hook. All three of those can be
	perfectly well formed and the Apps screen still shows nothing, because it
	renders from this doctype alone. Without a row here an installed app is
	reachable only by typing its route.

	Modelled on how the sibling apps ship theirs: an App-type icon linking to
	the same `/desk/...` route as the apps-screen hook, so the tile and the
	hook cannot disagree about where the app lives.

	Idempotent, and tolerant of a site whose install profile has no
	`Desktop Icon` doctype. An existing row is refreshed rather than
	duplicated; `hidden` is deliberately not reset, so a user who hid the tile
	keeps it hidden through the next migrate.
	"""
	if not frappe.db.exists("DocType", "Desktop Icon"):
		return
	route = next(
		(entry.get("route") for entry in (frappe.get_hooks("add_to_apps_screen", app_name="upande_webstore") or [])),
		"/desk/upande-webstore",
	)
	for old in OLD_DESKTOP_ICONS:
		# only the old tile: a Link of that name is the workspace's icon, see hide_workspace_icon
		if frappe.db.get_value("Desktop Icon", old, "icon_type") == "App" and not frappe.db.exists(
			"Desktop Icon", DESKTOP_ICON
		):
			frappe.rename_doc("Desktop Icon", old, DESKTOP_ICON, force=True)
	if frappe.db.exists("Desktop Icon", DESKTOP_ICON):
		doc = frappe.get_doc("Desktop Icon", DESKTOP_ICON)
	else:
		doc = frappe.new_doc("Desktop Icon")
		doc.name = DESKTOP_ICON
		doc.hidden = 0
	doc.update({
		"label": DESKTOP_LABEL,
		"standard": 1,
		"app": "upande_webstore",
		"icon_type": "App",
		"link_type": "External",
		"link": route,
		"logo_url": DESKTOP_LOGO,
		"bg_color": "gray",
	})
	doc.save(ignore_permissions=True)
	hide_workspace_icon()


def hide_workspace_icon():
	"""Keep the Webstore tile a single icon that opens the workspace, not a folder.

	Frappe's `create_desktop_icons_from_workspace` hides a workspace's icon only when
	the workspace is named after the app's title. Ours is "Upande Webstore" and the
	app is "Webstore", so it was put inside the tile, which turned it into a folder of
	one. Deleting the icon does not last: the next app install seeds it again. The
	seeder skips an icon that exists, so it is kept, hidden and outside the tile.

	Not `standard`: Frappe removes standard icons no app ships a file for.
	"""
	if frappe.db.exists("Desktop Icon", WORKSPACE_ICON):
		doc = frappe.get_doc("Desktop Icon", WORKSPACE_ICON)
	else:
		doc = frappe.new_doc("Desktop Icon")
	doc.update({
		"label": WORKSPACE_ICON,
		"standard": 0,
		"app": "upande_webstore",
		"icon_type": "Link",
		"link_type": "Workspace Sidebar",
		"link_to": WORKSPACE_ICON,
		"parent_icon": None,
		"hidden": 1,
	})
	# link_to names a Workspace Sidebar record, which Frappe no longer keeps
	doc.flags.ignore_links = True
	doc.save(ignore_permissions=True)
	_hide_workspace_icon_in_saved_layouts()


def _hide_workspace_icon_in_saved_layouts():
	"""A user's saved grid keeps its own `hidden` and `parent_icon`, so the row alone does not reach it."""
	if not frappe.db.exists("DocType", "Desktop Layout"):
		return
	for row in frappe.get_all(
		"Desktop Layout", filters={"layout": ["like", f"%{WORKSPACE_ICON}%"]}, fields=["name", "layout"]
	):
		layout = frappe.parse_json(row.layout)
		if not isinstance(layout, list):
			continue
		changed = False
		for icon in layout:
			if icon.get("label") != WORKSPACE_ICON or icon.get("icon_type") != "Link":
				continue
			if icon.get("hidden") != 1 or icon.get("parent_icon"):
				icon.update({"hidden": 1, "parent_icon": None})
				changed = True
		if changed:
			frappe.db.set_value("Desktop Layout", row.name, "layout", json.dumps(layout))


CLAIM_TYPE_DOCTYPE = "Webstore Claim Type"


def seed_claim_types():
	"""Make sure every claim type a site already refers to exists as a record.

	`Webstore Claim.claim_type` is a Link, so a value that has no master record
	is a dangling link: the claim cannot be re-saved and the desk picker cannot
	show it. Three sources have to be covered, and the first is the one that
	matters most — miss it and every historical claim breaks:

	  1. types already used on existing `Webstore Claim` rows,
	  2. types the Portal Settings selector still lists,
	  3. the shipped five, so a fresh site has a usable list on day one.

	Idempotent, and run from both after_install and after_migrate rather than
	as a one-time patch: a site that gains claims through an import later needs
	the same guarantee.
	"""
	if not frappe.db.exists("DocType", CLAIM_TYPE_DOCTYPE):
		return
	from upande_webstore.services.portal_settings import SHIPPED_CLAIM_TYPES

	wanted = []
	for row in _existing_claim_type_values():
		if row and row not in wanted:
			wanted.append(row)
	for name in SHIPPED_CLAIM_TYPES:
		if name not in wanted:
			wanted.append(name)

	for name in wanted:
		if frappe.db.exists(CLAIM_TYPE_DOCTYPE, name):
			continue
		doc = frappe.get_doc({"doctype": CLAIM_TYPE_DOCTYPE, "claim_type": name})
		doc.flags.ignore_permissions = True
		doc.insert()


def _existing_claim_type_values():
	"""Claim type strings this site already stores, claims first.

	Read straight from the tables rather than through the ORM: this runs during
	migrate, when the selector's own doctype may have just been renamed and the
	Link it now declares does not resolve yet.
	"""
	values = []
	for doctype, column in (
		("Webstore Claim", "claim_type"),
		("Webstore Portal Claim Type", "claim_type"),
	):
		if not frappe.db.table_exists(doctype):
			continue
		try:
			rows = frappe.db.sql(
				f"select distinct `{column}` from `tab{doctype}` where ifnull(`{column}`, '') != ''"
			)
		except Exception:
			continue
		values.extend((r[0] or "").strip() for r in rows)
	return [v for v in values if v]


SHIPPED_CLAIM_ACTIONS = (
	"Credit Note",
	"Price Adjustment",
	"Replacement",
	"Discount on next order",
	"Goodwill",
	"No action",
)

#: Markers a shipped action is created with. Applied on creation only: a farm
#: that unticks one has decided otherwise, and a migrate must not undo that.
SHIPPED_CLAIM_ACTION_MARKERS = {
	"Credit Note": {"requires_credit_note": 1},
	"Price Adjustment": {"is_price_adjustment": 1, "requires_credit_note": 1},
}

CLAIM_ACTION_DOCTYPE = "Webstore Claim Action"


def seed_claim_actions():
	"""Every action a claim already names must exist as a record.

	`Webstore Claim.action` is a Link, so a value with no master record is a
	dangling link: the claim cannot be re-saved and the picker cannot show it.
	Existing claim values come first for exactly that reason, the shipped list
	second — the same ordering, and the same reasoning, as seed_claim_types().
	"""
	if not frappe.db.exists("DocType", CLAIM_ACTION_DOCTYPE):
		return

	wanted = []
	if frappe.db.table_exists("Webstore Claim"):
		try:
			rows = frappe.db.sql(
				"select distinct `action` from `tabWebstore Claim` where ifnull(`action`, '') != ''"
			)
		except Exception:
			rows = []
		wanted.extend((r[0] or "").strip() for r in rows)
	for name in SHIPPED_CLAIM_ACTIONS:
		if name not in wanted:
			wanted.append(name)

	for name in wanted:
		if not name or frappe.db.exists(CLAIM_ACTION_DOCTYPE, name):
			continue
		doc = frappe.get_doc({
			"doctype": CLAIM_ACTION_DOCTYPE,
			"action": name,
			**SHIPPED_CLAIM_ACTION_MARKERS.get(name, {}),
		})
		doc.flags.ignore_permissions = True
		doc.insert()


def after_install():
	create_webstore_custom_fields()
	seed_claim_types()
	seed_claim_actions()
	ensure_navigation_block()
	ensure_desktop_icon()


#: Every Single this app owns. None is submittable, so none may carry a
#: non-zero docstatus — see normalise_settings_docstatus.
NON_SUBMITTABLE_SINGLES = ("Webstore Settings", "Webstore Portal Settings")


def normalise_settings_docstatus():
	"""Force each of this app's Singles back to docstatus 0.

	Neither doctype is submittable, but a stray docstatus of 2 in tabSingles
	makes the desk treat the record as a cancelled document and offer Amend
	instead of a plain Save — with no way to get back, because a form that was
	never submittable offers no path out of Cancelled.

	It survives every migrate because tabSingles is column storage that simply
	persists: once the 2 is there, loading the document reads it back and the
	next save rewrites it. Nothing has to keep re-setting it, which is why this
	is a repair run on every migrate rather than a one-time patch. What first
	writes the 2 is still unknown; no code in this bench outside frappe itself
	writes docstatus to a Single.

	Looping rather than naming one doctype is the point: the earlier version
	hardcoded Webstore Settings, so Webstore Portal Settings stayed cancelled
	indefinitely on any site that had picked up a 2.
	"""
	for doctype in NON_SUBMITTABLE_SINGLES:
		if not frappe.db.exists("DocType", doctype):
			continue
		current = frappe.db.sql(
			"select value from tabSingles where doctype = %s and field = 'docstatus'",
			doctype,
		)
		if not current or str(current[0][0]) == "0":
			continue
		frappe.db.sql(
			"update tabSingles set value = '0' where doctype = %s and field = 'docstatus'",
			doctype,
		)
		frappe.clear_cache(doctype=doctype)


def after_migrate():
	create_webstore_custom_fields()
	seed_claim_types()
	seed_claim_actions()
	normalise_settings_docstatus()
	ensure_navigation_block()
	ensure_desktop_icon()
