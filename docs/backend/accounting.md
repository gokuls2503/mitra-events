# `apps/accounting` — the books (Tally-style, double-entry, GST)

The biggest and most careful app. Mitra's own accounting — **no Tally integration** (project rule).

## The one idea to understand

**Every money document posts one balanced `JournalEntry`** (debits = credits). Reports are
computed **only** from journal lines + ledger opening balances. So invoices, receipts,
expenses and reports can never disagree.

**Nothing is deleted.** Cancelling a document marks its journal entry `is_cancelled`; issued
invoice numbers are never reused (GST requirement). Only *draft* invoices can be deleted.

## Files

| File | What's in it |
|---|---|
| `models.py` | All tables (below) |
| `services.py` | **Posting engine** (`post()`) and every document workflow |
| `calc.py` | GST arithmetic (per line + document totals), amount in words (lakh/crore) |
| `reports.py` | Trial balance, P&L, balance sheet, GST summary, receivables/payables ageing, day book, ledger statement |
| `exports.py` | Excel (`xlsx_response`) and PDF (`pdf_response`, WeasyPrint) helpers + letterpad layout context |
| `states.py` | GST state codes (`33` = Tamil Nadu, the default) |
| `templatetags/money.py` | Indian money formatting in PDF templates |
| `migrations/0002_chart_of_accounts.py` | **Seeds the standard chart of accounts**, tax rates and company profile |

PDF templates are in `backend/templates/pdf/` (`document.html` for quotation/invoice,
`receipt.html`). WeasyPrint needs Pango installed on the machine.

## Models

**Settings**
- `CompanyProfile` — single row (pk=1): legal name, **GSTIN (required before issuing invoices)**,
  PAN, state, address, bank & UPI, document prefixes, default SAC/tax rate, due/validity days,
  default terms, signatory.
- `TaxRate` — "GST 18%" etc.

**Chart of accounts**
- `AccountGroup` — tree of groups, each with a nature: ASSET / LIABILITY / INCOME / EXPENSE
  (Sundry Debtors, Bank Accounts, Cash-in-Hand, Duties & Taxes, Sales Accounts, Direct/Indirect Expenses…).
- `Ledger` — an account. `opening_balance` is **signed: + = Dr, − = Cr**. Ledgers with a
  `system_code` (CASH, SALES, OUTPUT/INPUT CGST/SGST/IGST, ROUND_OFF, CAPITAL) are the ones
  the engine relies on — rename them freely, never change their code. Client and vendor
  ledgers are created automatically the first time they're needed.

**Journal**
- `JournalEntry` — number, date, voucher type (SALES, RECEIPT, PAYMENT, PURCHASE, CONTRA, JOURNAL), narration, `is_manual`, `is_cancelled`.
- `JournalLine` — ledger + debit **or** credit (DB constraint: exactly one side > 0).

**Documents**
- `Quotation` (+ `QuotationItem`, `QuotationImage` up to 5 photos) — DRAFT → SENT → ACCEPTED/REJECTED → INVOICED. Linked to a lead and/or booking.
- `Invoice` (+ `InvoiceItem`) — DRAFT → ISSUED → PARTIALLY_PAID → PAID, or CANCELLED. Billing details are **frozen at issue**.
- `Receipt` + `ReceiptAllocation` — money received; can be split across invoices, or kept as an **advance** (`unapplied`) and applied later.
- `Expense` — purchase/expense voucher, optional GST input credit, vendor, booking and bill attachment. `paid_from` empty = on credit (owed to vendor → shows in Payables).

Totals on quotations/invoices are **always recomputed from items** — never trust totals sent by the client.

## Workflows (`services.py`)

| Function | Does |
|---|---|
| `post(...)` | Creates/rewrites a journal entry. Cleans zero/negative lines, **refuses unbalanced entries** and inactive ledgers |
| `save_quotation()` | Numbers it, defaults validity & terms from settings; if made from a lead, finds/creates the client and attaches the lead's booking. Tells CRM (`quotation_created`) |
| `set_quotation_status()` | Marking SENT tells CRM → lead moves to *Quotation sent* |
| `quotation_to_invoice()` | Copies items into a **draft** invoice; quotation → INVOICED |
| `save_invoice()` | Drafts only — issued invoices can't be edited |
| `issue_invoice()` | Needs GSTIN + items. Assigns next number, freezes billing details, posts: **Dr Client / Cr Sales, Output GST, Round off** |
| `cancel_invoice()` | Needs a reason; blocked if receipts are applied. Cancels the entry; quotation goes back to ACCEPTED |
| `create_receipt()` / `allocate_receipt()` / `cancel_receipt()` | Dr Cash/Bank / Cr Client; allocations update invoice paid status |
| `save_expense()` / `cancel_expense()` | Dr Expense + Input GST / Cr Cash/Bank or Vendor |
| `create_voucher()` | Manual Payment / Receipt / Contra / Journal vouchers |

### GST (`calc.py`)

- Place of supply == company state → **CGST + SGST** (half each); otherwise **IGST**.
- Money is `Decimal`, rounded half-up to paise per line; the invoice total rounds to the
  rupee, difference goes to the Round Off ledger.
- `amount_in_words(Decimal("120450.50"))` → "Rupees One Lakh Twenty Thousand Four Hundred Fifty and Fifty Paise Only".

## Permissions

Defined at the top of `views.py`: `ACCOUNTS` = Owner/Accountant, `VIEWERS` and `QUOTERS` = Owner/Accountant/Manager.

| | Owner / Accountant | Manager | Staff |
|---|---|---|---|
| Quotations | full | full | — |
| Invoices, receipts, expenses, ledgers, vouchers | full | view | — |
| Reports, margins | yes | — | — |
| Settings | edit | view | — |

## Endpoints (`/api/v1/accounts/...`)

```
settings/                                   GET / PATCH company profile
tax-rates/  groups/  ledgers/ (+ /<id>/statement/)
quotations/  + /<id>/set-status/ /<id>/convert/ /<id>/pdf/ /<id>/images/ (POST, DELETE /images/<image_id>/)
invoices/    + /<id>/issue/ /<id>/cancel/ /<id>/pdf/
receipts/    + /<id>/allocate/ /<id>/cancel/ /<id>/pdf/
expenses/    + /<id>/cancel/
vouchers/    + /<id>/cancel/
reports/<name>/       profit-loss, balance-sheet, trial-balance, gst, receivables, payables, day-book
                      (?from= &to= / ?as_of=, YYYY-MM-DD; defaults: FY start → today;
                       add ?export=xlsx for Excel — ledger statements too)
bookings/<id>/summary/   quoted / invoiced / received / spent / margin for one event
```

Note the URL prefix is `accounts/` even though the app is `accounting` — don't confuse it with
`auth/` and `users/` from `apps/accounts`.

## Working safely in this app

- Never write `JournalLine`s directly — always go through `post()`.
- Never edit or delete an issued invoice; cancel and re-issue.
- When adding a new document type: number it with `next_number`, post it in the same
  transaction, and add a cancel path that calls `cancel_entry()`.
- Run `test_accounting.py` after any change — it checks the books balance.
