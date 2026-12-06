"""The public Contact page's form.

Anyone can write, so every message lands where the sales team already works:
as a Lead (an existing one when the email is already known) with the message
on its timeline, and in the inbox of the Sales Notification Emails.
"""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import escape_html, validate_email_address

from upande_webstore.theme.features import guard

MAX_MESSAGE = 5000


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=3600)
@guard("contact")
def send_message(first_name, email, message, last_name=None, phone=None, website=None):
	# `website` is a field people never see; only a bot fills it in. It gets
	# the same thank-you so it learns nothing, and nothing is saved.
	if (website or "").strip():
		return {"message": _("Thank you. We will get back to you shortly.")}

	first_name = (first_name or "").strip()[:140]
	last_name = (last_name or "").strip()[:140]
	phone = (phone or "").strip()[:40]
	email = (email or "").strip().lower()
	message = (message or "").strip()
	if not first_name:
		frappe.throw(_("Please tell us your first name."), frappe.ValidationError)
	if not validate_email_address(email):
		frappe.throw(_("Please enter a valid email address."), frappe.ValidationError)
	if not message:
		frappe.throw(_("Please write a message."), frappe.ValidationError)
	if len(message) > MAX_MESSAGE:
		frappe.throw(
			_("Please keep your message under {0} characters.").format(MAX_MESSAGE), frappe.ValidationError
		)

	lead = _find_or_create_lead(first_name, last_name, email, phone)
	body = escape_html(message).replace("\n", "<br>")
	lead.add_comment(
		"Comment",
		_("Contact form message from {0}{1}:").format(
			escape_html(f"{first_name} {last_name}".strip()),
			f" ({escape_html(phone)})" if phone else "",
		)
		+ f"<br><br>{body}",
	)
	_notify_sales_team(lead, first_name, last_name, email, phone, body)
	return {"message": _("Thank you. We will get back to you shortly.")}


def _find_or_create_lead(first_name, last_name, email, phone):
	existing = frappe.db.get_value("Lead", {"email_id": email}, "name", order_by="creation desc")
	if existing:
		return frappe.get_doc("Lead", existing)
	fields = {
		"doctype": "Lead",
		"first_name": first_name,
		"last_name": last_name or None,
		"email_id": email,
		"mobile_no": phone or None,
	}
	source_field, source = _website_source()
	if source:
		fields[source_field] = source
	lead = frappe.get_doc(fields)
	lead.flags.ignore_permissions = True
	lead.flags.ignore_mandatory = True
	lead.insert()
	return lead


def _website_source():
	"""(fieldname, "Website") when the site has a "Website" lead source.

	ERPNext 16 keeps a Lead's source in utm_source (a Link to UTM Source);
	older sites call it source. Neither ships a "Website" record everywhere,
	and a visitor's message is no reason to add master data, so it is only
	set when the site already has one."""
	meta = frappe.get_meta("Lead")
	for fieldname in ("utm_source", "source"):
		field = meta.get_field(fieldname)
		if field and field.fieldtype == "Link" and field.options:
			if frappe.db.exists(field.options, "Website"):
				return fieldname, "Website"
			return fieldname, None
	return None, None


def _notify_sales_team(lead, first_name, last_name, email, phone, body):
	from upande_webstore.services.settings import get_settings

	settings = get_settings()
	recipients = [e.strip() for e in (settings.notification_emails or "").split(",") if e.strip()]
	if not recipients:
		return
	name = escape_html(f"{first_name} {last_name}".strip())
	# The Lead is already saved; a site with no working outgoing mail must not
	# turn that into an error the visitor sees and retries.
	try:
		_send(recipients, lead, first_name, last_name, email, phone, body, name)
	except Exception:
		frappe.log_error(title="Webstore contact form email failed", reference_doctype="Lead", reference_name=lead.name)


def _send(recipients, lead, first_name, last_name, email, phone, body, name):
	frappe.sendmail(
		recipients=recipients,
		reply_to=email,
		subject=_("Webstore contact form: {0}").format(f"{first_name} {last_name}".strip()),
		message=(
			f"<p><b>{name}</b> &lt;{escape_html(email)}&gt;"
			+ (f"<br>{escape_html(phone)}" if phone else "")
			+ f"</p><p>{body}</p>"
			+ "<p>"
			+ _("Saved on Lead {0}: {1}").format(
				lead.name, frappe.utils.get_url_to_form("Lead", lead.name)
			)
			+ "</p>"
		),
		reference_doctype="Lead",
		reference_name=lead.name,
	)
