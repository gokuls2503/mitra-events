import clsx from 'clsx'
import { NavLink, Outlet } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'

/**
 * Quotations and invoices first, then the day-to-day accounting tabs. Ledgers and vouchers
 * (account statements and manual entries) aren't listed; their routes stay for the accountant.
 */
export default function AccountsLayout() {
  const { hasRole } = useAuth()
  const tabs = [
    { to: '/admin/accounts/quotations', label: 'Quotations' },
    { to: '/admin/accounts/invoices', label: 'Invoices' },
    { to: '/admin/accounts/receipts', label: 'Receipts' },
    { to: '/admin/accounts/expenses', label: 'Expenses' },
    // P&L, balance sheet and GST figures: Owner and Accountant only, as before.
    ...(hasRole('OWNER', 'ACCOUNTANT') ? [{ to: '/admin/accounts/reports', label: 'Reports' }] : []),
    { to: '/admin/accounts/settings', label: 'Settings' },
  ]
  return (
    <div>
      <h1 className="mb-4 text-3xl font-semibold text-brand-800">Quotations &amp; invoices</h1>
      <nav aria-label="Quotations, invoices and accounts" className="-mx-4 mb-6 overflow-x-auto border-b border-stone-200 px-4 lg:mx-0 lg:px-0">
        <ul className="flex gap-1">
          {tabs.map((tab) => (
            <li key={tab.to}>
              <NavLink
                to={tab.to}
                className={({ isActive }) =>
                  clsx(
                    '-mb-px block border-b-2 px-4 py-2 text-sm font-medium whitespace-nowrap',
                    isActive ? 'border-brand-700 text-brand-800' : 'border-transparent text-stone-500 hover:text-stone-800',
                  )
                }
              >
                {tab.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Outlet />
    </div>
  )
}
