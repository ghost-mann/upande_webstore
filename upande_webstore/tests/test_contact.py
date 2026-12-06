import frappe
from frappe.tests import IntegrationTestCase

from upande_webstore.tests.utils import setup_webstore_settings


def _set_contact(on):
	frappe.db.set_single_value("Webstore Settings", "enable_contact", 1 if on else 0)
	frappe.clear_cache()


class TestContactForm(IntegrationTestCase):
	def test_rate_limit_stops_a_flood(self):
		from upande_webstore.api.contact import send_message

		if not frappe.request:
			self.skipTest("the rate limiter only runs inside a request")
		for i in range(10):
			send_message("Flood", f"flood{i}.contact@example.com", "hi")
		self.assertRaises(
			frappe.RateLimitExceededError, send_message, "Flood", "flood.last@example.com", "hi"
		)

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_webstore_settings()

	def setUp(self):
		frappe.set_user("Administrator")
		_set_contact(True)
		frappe.db.set_single_value("Webstore Settings", "notification_emails", "sales@example.com")
		frappe.set_user("Guest")
		# a rendered page leaves a request behind; the rate limiter needs its IP
		frappe.local.request_ip = "127.0.0.1"
		frappe.cache.delete_keys("rl:")

	def tearDown(self):
		frappe.set_user("Administrator")
		_set_contact(False)

	def _send(self, **overrides):
		from upande_webstore.api.contact import send_message

		kwargs = dict(
			first_name="Ann",
			last_name="Buyer",
			phone="+254700000009",
			email="ann.contact@example.com",
			message="Do you ship to Dubai?",
		)
		kwargs.update(overrides)
		return send_message(**kwargs)

	def _comments(self, lead):
		return frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Lead", "reference_name": lead, "comment_type": "Comment"},
			pluck="content",
		)

	def test_message_becomes_a_lead_with_the_message_on_it(self):
		self._send(email="new.contact@example.com", message="Need 500 stems of Athena")
		lead = frappe.db.get_value(
			"Lead", {"email_id": "new.contact@example.com"}, ["name", "first_name", "last_name", "mobile_no"], as_dict=True
		)
		self.assertIsNotNone(lead)
		self.assertEqual((lead.first_name, lead.last_name, lead.mobile_no), ("Ann", "Buyer", "+254700000009"))
		self.assertTrue(any("Need 500 stems of Athena" in c for c in self._comments(lead.name)))

	def test_lead_source_is_website_where_the_site_has_one(self):
		frappe.set_user("Administrator")
		if not frappe.db.exists("UTM Source", "Website"):
			frappe.get_doc({"doctype": "UTM Source", "name": "Website", "source_name": "Website"}).insert(
				ignore_permissions=True
			)
		frappe.set_user("Guest")
		self._send(email="sourced.contact@example.com")
		self.assertEqual(frappe.db.get_value("Lead", {"email_id": "sourced.contact@example.com"}, "utm_source"), "Website")

	def test_second_message_from_the_same_email_reuses_the_lead(self):
		self._send(email="repeat.contact@example.com", message="first")
		self._send(email="Repeat.Contact@example.com", message="second")
		leads = frappe.get_all("Lead", filters={"email_id": "repeat.contact@example.com"}, pluck="name")
		self.assertEqual(len(leads), 1)
		self.assertEqual(len(self._comments(leads[0])), 2)

	def test_sales_team_is_emailed(self):
		from unittest.mock import patch

		with patch("frappe.sendmail") as sendmail:
			self._send(email="mailed.contact@example.com")
		kwargs = sendmail.call_args.kwargs
		self.assertEqual(kwargs["recipients"], ["sales@example.com"])
		self.assertEqual(kwargs["reply_to"], "mailed.contact@example.com")
		self.assertIn("mailed.contact@example.com", kwargs["message"])

	def test_failed_email_still_keeps_the_message(self):
		from unittest.mock import patch

		with patch("frappe.sendmail", side_effect=frappe.OutgoingEmailError("no account")):
			result = self._send(email="nomail.contact@example.com")
		self.assertIn("Thank you", result["message"])
		self.assertTrue(frappe.db.exists("Lead", {"email_id": "nomail.contact@example.com"}))

	def test_message_is_escaped(self):
		self._send(email="xss.contact@example.com", message="<script>alert(1)</script>")
		lead = frappe.db.get_value("Lead", {"email_id": "xss.contact@example.com"})
		self.assertFalse(any("<script>" in c for c in self._comments(lead)))

	def test_bot_filled_trap_saves_nothing(self):
		result = self._send(email="bot.contact@example.com", website="http://spam.example")
		self.assertIn("Thank you", result["message"])
		self.assertFalse(frappe.db.exists("Lead", {"email_id": "bot.contact@example.com"}))

	def test_bad_email_and_empty_message_are_refused(self):
		self.assertRaises(frappe.ValidationError, self._send, email="not-an-email")
		self.assertRaises(frappe.ValidationError, self._send, message="   ")
		self.assertRaises(frappe.ValidationError, self._send, first_name="")

	def test_switched_off_refuses_the_api_and_404s_the_page(self):
		frappe.set_user("Administrator")
		_set_contact(False)
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, self._send)
		from upande_webstore.www.portal.contact import get_context

		self.assertRaises(frappe.DoesNotExistError, get_context, frappe._dict())

	def test_page_opens_for_a_logged_in_customer_too(self):
		from frappe.utils import get_html_for_route

		from upande_webstore.tests.utils import make_portal_user

		frappe.set_user("Administrator")
		make_portal_user("contact.customer@example.com", "Contact Customer")
		frappe.set_user("contact.customer@example.com")
		self.assertIn("webstore-contact-form", get_html_for_route("portal/contact"))

	def test_page_renders_and_nav_links_to_it(self):
		from frappe.utils import get_html_for_route

		html = get_html_for_route("portal/contact")
		self.assertIn("webstore-contact-form", html)
		self.assertIn('href="/portal/contact"', html)
