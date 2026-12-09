import { NavLink, Outlet, useParams } from 'react-router-dom'
import { useApp } from './Shell'

/** One tab of a menu item. `admin` tabs are shown to administrators only. */
export interface HubTab { to: string; label: string; admin?: boolean }

/** A menu item whose parts are tabs: one row of tabs at the top, each with its own address, then the part. */
export default function Hub({ tabs }: { tabs: HubTab[] }) {
  const { me } = useApp()
  const admin = me.user?.role === 'admin'
  return (
    <>
      <nav className="page-tabs" aria-label="Parts of this page" data-tour="page-tabs">
        {tabs.filter((t) => admin || !t.admin).map((t, i) => (
          <NavLink key={t.to} to={t.to} end={i === 0} className={({ isActive }) => `page-tab ${isActive ? 'active' : ''}`}>{t.label}</NavLink>
        ))}
      </nav>
      <Outlet />
    </>
  )
}

/** The part of a page the address names (the `:view` in `/feedback/:view`), or the first part when it names none. */
export function useView<T extends string>(first: T, allowed: readonly T[]): T {
  const { view } = useParams()
  return (allowed as readonly string[]).includes(view ?? '') ? (view as T) : first
}
