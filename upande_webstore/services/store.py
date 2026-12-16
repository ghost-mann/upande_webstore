"""Store resolution.

`current_store()` resolves from an explicit override (`frappe.local.webstore_slug`)
plus the shapes a real site can be in today: exactly one storefront (the common
case, and every migrated site), or the migrated default itself. Every other
consumer — `services.settings` included — reads `current_store()` rather than
working any of this out again. None of that logic changes here.

Cached on `frappe.local` exactly as `services/packing.py::get_box_source` is:
a property of the request, resolved once, with `clear_store_cache()` for
tests that need to re-resolve within one process.

What Task 2 adds alongside it: `resolve_webstore_prefix()`, the before_request
hook that sets `frappe.local.webstore_slug` from the inbound path (or, for an
API call the storefront's own JS makes, from the page that called it), and
`current_store_or_404()`, which enforces the one rule `current_store()`
deliberately does not - a slug that was explicitly given in a URL and does not
resolve, or resolves to a store nobody but a System Manager may preview, is a
404, never a silent fall-through to the default store.
"""

import re
from urllib.parse import urlparse

import frappe

_UNSET = object()

#: The slug a migrated single-store site keeps, so `/store` requires no
#: redirect — see patches.create_default_webstore.
DEFAULT_SLUG = "store"

#: A storefront path always starts <slug>/(store|cart|wishlist) - matches the
#: listing/cart/wishlist pages themselves and any deeper path under `store`
#: (a product's own detail route). The bare, unprefixed /store, /cart and
#: /wishlist have only one segment and never match, so the default store's
#: existing URLs are untouched by this pattern.
_PREFIXED_PAGE = re.compile(r"^([a-z0-9][a-z0-9-]*)/(?:store|cart|wishlist)(?:/.*)?$")


def current_store():
	if getattr(frappe.local, "webstore_current_store", _UNSET) is _UNSET:
		frappe.local.webstore_current_store = _resolve_store()
	return frappe.local.webstore_current_store


def clear_store_cache():
	"""Tests resolve a different store within one request; production never does."""
	frappe.local.webstore_current_store = _UNSET


def _resolve_store():
	slug = getattr(frappe.local, "webstore_slug", None)
	if slug:
		return _get_by_slug(slug)

	published = frappe.get_all("Webstore", filters={"published": 1}, pluck="name")
	if len(published) == 1:
		return _get_by_slug(published[0])

	return _get_by_slug(DEFAULT_SLUG)


def _get_by_slug(slug):
	if frappe.db.exists("Webstore", slug):
		return frappe.get_cached_doc("Webstore", slug)
	return None


#: Webstore Settings > Serve Under /webstore: every store page lives under this first segment
PREFIX = "webstore"

#: A page as it was addressed before the prefix: /store, /store/<product>, /<slug>/store, /cart, /wishlist,
#: /portal..., /signup -- sent on to the same page under the prefix
_UNPREFIXED_PAGE = re.compile(
	r"^(?:[a-z0-9][a-z0-9-]*/)?(?:store|cart|wishlist)(?:/.*)?$|^portal(?:/.*)?$|^signup/?$"
)


def served_under_prefix():
	"""Webstore Settings > Serve Under /webstore."""
	try:
		return bool(frappe.utils.cint(frappe.get_cached_doc("Webstore Settings").get("serve_under_webstore")))
	except Exception:
		return False


def url_prefix():
	"""'/webstore' when the store is served under it, else ''."""
	return "/" + PREFIX if served_under_prefix() else ""


def site_path(path):
	"""A store path (`/portal/orders`, `/store`) as the site serves it: under /webstore when that is on."""
	path = path or "/"
	if not path.startswith("/"):
		path = "/" + path
	prefix = url_prefix()
	if not prefix or path == prefix or path.startswith(prefix + "/"):
		return path
	return prefix + path


def _unprefixed(path):
	"""`path` (no leading slash) with the /webstore segment taken off."""
	path = (path or "").strip("/")
	if path == PREFIX:
		return ""
	return path[len(PREFIX) + 1 :] if path.startswith(PREFIX + "/") else path


def _slug_from_path(path):
	match = _PREFIXED_PAGE.match(_unprefixed(path))
	return match.group(1) if match else None


def resolve_webstore_prefix():
	"""before_request hook: read the store slug off the inbound path before
	any routing or page rendering happens, so it is already on
	`frappe.local` by the time anything calls `current_store()`.

	A storefront page carries its slug in its own path (`/flowers/cart`).
	The storefront's own JS, though, calls its API from that page
	(`/api/method/...`), which carries no slug of its own - the one place
	that path still is is the Referer, so an API request falls back to it.
	Anything else (the desk, `/portal`, a request with neither) leaves
	`webstore_slug` unset, and `current_store()` falls back to its own
	single-store/default-slug logic exactly as before this hook existed.
	"""
	path = (frappe.request.path or "").strip("/") if frappe.request else ""
	_redirect_to_prefix(path)
	slug = _slug_from_path(path)
	if not slug and path.startswith("api/"):
		referer = frappe.request.headers.get("Referer") or ""
		slug = _slug_from_path(urlparse(referer).path)
	if slug:
		frappe.local.webstore_slug = slug


def _redirect_to_prefix(path):
	"""Served under /webstore: an old address (/store, /portal/orders, /flowers/cart...) goes to the same page under
	it, its query kept."""
	if not path or path.startswith(PREFIX + "/") or path == PREFIX or path.startswith("api/"):
		return
	if frappe.request.method not in ("GET", "HEAD") or not _UNPREFIXED_PAGE.match(path):
		return
	if not served_under_prefix():
		return
	from werkzeug.exceptions import HTTPException
	from werkzeug.wrappers import Response

	query = frappe.request.query_string.decode() if frappe.request.query_string else ""
	location = f"/{PREFIX}/{path}" + (f"?{query}" if query else "")
	response = Response(status=301, headers={"Location": location})
	raise HTTPException(response=response)


def reroute_products():
	"""Every Webstore Product's page route under /webstore, or back out of it, as Serve Under /webstore says."""
	on = served_under_prefix()
	for name, route in frappe.get_all("Webstore Product", fields=["name", "route"], as_list=True):
		route = (route or "").strip("/")
		if not route:
			continue
		bare = _unprefixed(route)
		new = f"{PREFIX}/{bare}" if on else bare
		if new != route:
			frappe.db.set_value("Webstore Product", name, "route", new, update_modified=False)
	frappe.clear_cache()


def current_store_or_404():
	"""`current_store()`, but for a request whose path carried an explicit
	slug: unknown or unpublished must 404 rather than quietly fall back to
	the default store - published is also waived for a System Manager, who
	may preview a store before it goes live.

	A request with no slug (today's bare /store, /cart, /wishlist) never
	reaches the check below; `current_store()`'s own ambiguous-fallback
	logic (Task 1, unchanged) decides those exactly as it always has.
	"""
	slug = getattr(frappe.local, "webstore_slug", None)
	store = current_store()
	if not slug:
		return store
	if not store or (not store.published and "System Manager" not in frappe.get_roles()):
		raise frappe.PageDoesNotExistError
	return store


def storefront_path(page):
	"""The current store's URL for one of its own pages (`cart`, `wishlist`,
	`store`).

	The default store keeps the bare `/cart`; any other store's page lives
	under its slug. Used for the guest login redirect, which would otherwise
	send a shopper on /flowers/cart back to the default store's cart after
	they log in.
	"""
	slug = getattr(frappe.local, "webstore_slug", None)
	if not slug or slug == DEFAULT_SLUG:
		return site_path(f"/{page}")
	return site_path(f"/{slug}/{page}")
