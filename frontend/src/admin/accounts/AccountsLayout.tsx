import { Outlet } from 'react-router-dom'

/**
 * Only Quotations is offered in the menu now. The other accounting pages (invoices, receipts,
 * ledgers, …) are no longer listed here; their routes stay so existing links keep working.
 */
export default function AccountsLayout() {
  return (
    <div>
      <h1 className="mb-6 text-3xl font-semibold text-brand-800">Quotations</h1>
      <Outlet />
    </div>
  )
}
