import frappe
from frappe.utils import flt

from upande_webstore.services.portal import get_current_customer

# Journals ERPNext posts on its own to revalue a foreign-currency receivable.
# They move only the company-currency value of what the customer owes, never
# the amount in the customer's own currency, so on the customer's statement
# they are noise: a line the customer cannot match to anything they did.
EXCHANGE_JOURNAL_TYPES = ("Exchange Gain Or Loss", "Exchange Rate Revaluation")


def get_statement(from_date, to_date):
	"""The logged-in customer's ledger in their own currency.

	Amounts are the receivable's account-currency amounts, so a EUR customer
	of a KES company sees EUR, and exchange gain/loss journals (zero in that
	currency) drop out on their own. Where a customer's entries span more than
	one currency there is no single currency to show them in, so the statement
	falls back to company currency for all of them.
	"""
	customer = get_current_customer()
	base_filters = {
		"party_type": "Customer",
		"party": customer,
		"is_cancelled": 0,
	}
	fields = [
		"posting_date",
		"voucher_type",
		"voucher_no",
		"debit",
		"credit",
		"debit_in_account_currency",
		"credit_in_account_currency",
		"account_currency",
	]
	opening_rows = frappe.get_all(
		"GL Entry",
		filters={**base_filters, "posting_date": ["<", from_date]},
		fields=fields,
		limit_page_length=0,
	)
	entries = frappe.get_all(
		"GL Entry",
		filters={**base_filters, "posting_date": ["between", [from_date, to_date]]},
		fields=fields,
		order_by="posting_date asc, creation asc",
		limit_page_length=0,
	)

	currencies = {row.account_currency for row in opening_rows + entries if row.account_currency}
	currency = currencies.pop() if len(currencies) == 1 else None
	exchange_journals = _exchange_journals(entries)

	def amounts(row):
		if currency:
			return flt(row.debit_in_account_currency), flt(row.credit_in_account_currency)
		return flt(row.debit), flt(row.credit)

	opening = float(sum(d - c for d, c in map(amounts, opening_rows)))
	balance = opening
	rows = []
	for entry in entries:
		if entry.voucher_type == "Journal Entry" and entry.voucher_no in exchange_journals:
			if not currency:
				# in company currency the revaluation is real money on the
				# balance, so it still counts; it just is not listed
				debit, credit = amounts(entry)
				balance += debit - credit
			continue
		debit, credit = amounts(entry)
		if not debit and not credit:
			continue
		balance += debit - credit
		rows.append({
			"posting_date": entry.posting_date,
			"voucher_type": entry.voucher_type,
			"voucher_no": entry.voucher_no,
			"debit": debit,
			"credit": credit,
			"balance": balance,
		})
	return {"opening": opening, "closing": balance, "rows": rows, "currency": currency}


def _exchange_journals(entries):
	names = {e.voucher_no for e in entries if e.voucher_type == "Journal Entry"}
	if not names:
		return set()
	return set(
		frappe.get_all(
			"Journal Entry",
			filters={"name": ["in", list(names)], "voucher_type": ["in", EXCHANGE_JOURNAL_TYPES]},
			pluck="name",
		)
	)
