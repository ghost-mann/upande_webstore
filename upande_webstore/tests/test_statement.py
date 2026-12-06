import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from upande_webstore.tests.test_portal_orders import make_sales_invoice_for
from upande_webstore.tests.utils import (
	make_item_price,
	make_portal_user,
	make_test_product,
	setup_webstore_settings,
)


class TestStatement(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_webstore_settings()
		make_test_product("WS-ORD-ITEM", is_stock_item=0)
		make_item_price("WS-ORD-ITEM", "Standard Selling", 10)
		make_portal_user("stmt.a@example.com", "Stmt Customer A")
		make_portal_user("stmt.b@example.com", "Stmt Customer B")
		cls.invoice = make_sales_invoice_for("Stmt Customer A")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_statement_includes_own_invoice(self):
		from upande_webstore.services.statement import get_statement

		frappe.set_user("stmt.a@example.com")
		result = get_statement(add_days(nowdate(), -30), nowdate())
		vouchers = [r["voucher_no"] for r in result["rows"]]
		self.assertIn(self.invoice.name, vouchers)
		self.assertEqual(
			result["closing"],
			result["opening"] + sum(r["debit"] - r["credit"] for r in result["rows"]),
		)

	def test_statement_excludes_other_customer(self):
		from upande_webstore.services.statement import get_statement

		frappe.set_user("stmt.b@example.com")
		result = get_statement(add_days(nowdate(), -30), nowdate())
		vouchers = [r["voucher_no"] for r in result["rows"]]
		self.assertNotIn(self.invoice.name, vouchers)


def make_journal_for(customer, amount, voucher_type="Journal Entry"):
	company = frappe.defaults.get_global_default("company")
	receivable = frappe.get_cached_value("Company", company, "default_receivable_account")
	other = frappe.get_cached_value("Company", company, "exchange_gain_loss_account") or frappe.get_cached_value(
		"Company", company, "default_income_account"
	)
	journal = frappe.get_doc({
		"doctype": "Journal Entry",
		"voucher_type": voucher_type,
		"company": company,
		"posting_date": nowdate(),
		"accounts": [
			{"account": receivable, "party_type": "Customer", "party": customer,
			 "debit_in_account_currency": amount},
			{"account": other, "credit_in_account_currency": amount},
		],
	})
	journal.flags.ignore_permissions = True
	journal.insert()
	journal.submit()
	return journal


class TestStatementJournals(IntegrationTestCase):
	"""ERPNext's own exchange gain/loss journals are not something the customer
	did; listing them on the customer's statement only confused them."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_webstore_settings()
		make_portal_user("stmt.j@example.com", "Stmt Customer J")
		cls.exchange = make_journal_for("Stmt Customer J", 5, "Exchange Gain Or Loss")
		cls.manual = make_journal_for("Stmt Customer J", 7)

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_exchange_journal_is_not_listed(self):
		from upande_webstore.services.statement import get_statement

		frappe.set_user("stmt.j@example.com")
		result = get_statement(add_days(nowdate(), -30), nowdate())
		vouchers = [r["voucher_no"] for r in result["rows"]]
		self.assertNotIn(self.exchange.name, vouchers)

	def test_other_journals_still_count(self):
		from upande_webstore.services.statement import get_statement

		frappe.set_user("stmt.j@example.com")
		result = get_statement(add_days(nowdate(), -30), nowdate())
		vouchers = [r["voucher_no"] for r in result["rows"]]
		self.assertIn(self.manual.name, vouchers)
		self.assertEqual(
			result["closing"],
			result["opening"] + sum(r["debit"] - r["credit"] for r in result["rows"]),
		)

	def test_statement_names_the_customer_currency(self):
		from upande_webstore.services.statement import get_statement

		frappe.set_user("stmt.j@example.com")
		result = get_statement(add_days(nowdate(), -30), nowdate())
		company = frappe.defaults.get_global_default("company")
		self.assertEqual(result["currency"], frappe.get_cached_value("Company", company, "default_currency"))
