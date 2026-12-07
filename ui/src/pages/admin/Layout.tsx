// Admin console frame: its own menu, administrators only.
import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { PageTitle, cx } from "../../components/ui";
import { useSession } from "../../session";

const LINKS = [
  { to: "/admin", label: "Overview", end: true },
  { to: "/admin/review", label: "Review queue" },
  { to: "/admin/library", label: "Edit items" },
  { to: "/admin/sources", label: "Sources" },
  { to: "/admin/candidates", label: "New sites" },
  { to: "/admin/people", label: "Members" },
  { to: "/admin/requests", label: "Analysis requests" },
  { to: "/admin/analytics", label: "Analytics" },
  { to: "/admin/runs", label: "Daily runs" },
  { to: "/admin/emails", label: "Emails" },
];

export default function AdminLayout() {
  const { me } = useSession();
  if (!me?.user.is_admin)
    return <PageTitle title="Administrators only" subtitle="Ask an administrator if you need access to the admin console." />;
  return (
    <div className="grid gap-8 lg:grid-cols-[13rem_minmax(0,1fr)]">
      <nav aria-label="Admin console" className="lg:sticky lg:top-4 lg:self-start">
        <p className="mb-2 text-sm font-bold uppercase tracking-wide text-ink-faint">Admin console</p>
        <ul className="flex flex-wrap gap-1 lg:flex-col">
          {LINKS.map((l) => (
            <li key={l.to}>
              <NavLink
                to={l.to}
                end={l.end}
                className={({ isActive }) =>
                  cx("block min-h-10 rounded-lg px-3 py-2 font-semibold", isActive ? "bg-accent-soft text-accent" : "text-ink-soft hover:bg-panel hover:text-ink")
                }
              >
                {l.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  );
}

export function Notice({ kind = "ok", children }: { kind?: "ok" | "warn"; children: ReactNode }) {
  return (
    <p role="status" className={cx("rounded-lg px-4 py-2 text-sm font-medium", kind === "ok" ? "bg-panel text-good" : "bg-medium text-medium-ink")}>
      {children}
    </p>
  );
}
