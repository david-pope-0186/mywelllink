// App frame: skip link, top navigation (with the search box on every page), footer.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { track } from "../api";
import { relative } from "../format";
import { brandName, useSession } from "../session";
import { cx } from "./ui";

const NAV = [
  { to: "/briefing", label: "Briefing" },
  { to: "/policy", label: "Policy Watch" },
  { to: "/calendar", label: "Deadlines" },
  { to: "/library", label: "Library" },
  { to: "/marketing", label: "Marketing" },
  { to: "/events", label: "Events" },
  { to: "/reports", label: "Reports" },
  { to: "/ask", label: "Ask" },
];

/** WellLink logo plus the stylized MyWellLink wordmark. Phones show just the mark to save room. */
function Logo() {
  return (
    <Link to="/" aria-label="myWellLink, home" className="flex shrink-0 items-center gap-2.5 sm:gap-3">
      {/* the logo has a white background, so it sits on a white tile (invisible in the light theme) */}
      <span className="flex items-center rounded-md bg-white px-1 py-0.5">
        <img src="/welllink-logo.png" alt="" width={139} height={43} className="hidden h-9 w-auto sm:block" />
        <img src="/welllink-icon.png" alt="" width={48} height={48} className="h-8 w-8 sm:hidden" />
      </span>
      <span aria-hidden="true" className="hidden h-8 w-px bg-line sm:block" />
      <span aria-hidden="true" className="whitespace-nowrap text-lg font-extrabold leading-none tracking-tight sm:text-xl">
        <span className="font-semibold italic text-brand-1">my</span>
        <span className="text-brand-2">Well</span>
        <span className="text-brand-1">Link</span>
      </span>
    </Link>
  );
}

function SearchBox({ onDone }: { onDone?: () => void }) {
  const nav = useNavigate();
  const loc = useLocation();
  const id = useId();
  const initial = new URLSearchParams(loc.search).get("q") ?? "";
  const [q, setQ] = useState(loc.pathname === "/search" ? initial : "");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    nav(`/search?q=${encodeURIComponent(q.trim())}`);
    onDone?.();
  };
  return (
    <form role="search" onSubmit={submit} className="w-full">
      <label htmlFor={id} className="sr-only">
        Search everything
      </label>
      <input
        id={id}
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Search rules, news, reports…"
        className="min-h-10 w-full rounded-lg border border-line bg-page px-3"
      />
    </form>
  );
}

function AccountMenu() {
  const { me, signOut, theme, setTheme } = useSession();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  if (!me) return null;
  const u = me.user;
  const initials = `${u.first_name?.[0] ?? ""}${u.last_name?.[0] ?? ""}`.toUpperCase() || "?";
  const item = "block w-full rounded-lg px-3 py-2 text-left hover:bg-panel";
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="flex h-10 w-10 items-center justify-center rounded-full bg-accent font-bold text-accent-ink"
      >
        <span aria-hidden="true">{initials}</span>
        <span className="sr-only">Account menu for {u.first_name}</span>
      </button>
      {open && (
        <div id={id} className="absolute right-0 z-30 mt-2 w-64 rounded-xl border border-line bg-surface p-2 shadow-lg">
          <p className="px-3 py-2 text-sm text-ink-soft">
            {u.first_name} {u.last_name}
            {u.role && <span className="block">{u.role.name}{u.organization ? `, ${u.organization.name}` : ""}</span>}
          </p>
          <Link to="/account" className={item} onClick={() => setOpen(false)}>Account & preferences</Link>
          <Link to="/saved" className={item} onClick={() => setOpen(false)}>Saved items</Link>
          {u.is_admin && <Link to="/admin" className={item} onClick={() => setOpen(false)}>Admin console</Link>}
          <fieldset className="px-3 py-2">
            <legend className="mb-1 text-sm text-ink-soft">Appearance</legend>
            <div className="flex gap-1">
              {(["light", "dark", "system"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  aria-pressed={theme === t}
                  onClick={() => setTheme(t)}
                  className={cx("rounded-lg border px-2 py-1 text-sm capitalize", theme === t ? "border-accent bg-accent-soft text-accent" : "border-line")}
                >
                  {t}
                </button>
              ))}
            </div>
          </fieldset>
          <button
            type="button"
            className={item}
            onClick={async () => {
              await signOut();
              nav("/");
            }}
          >
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

function TopNav() {
  const { me } = useSession();
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useEffect(() => setMenu(false), [loc.pathname]);
  const link = ({ isActive }: { isActive: boolean }) =>
    cx("flex min-h-11 items-center border-b-[3px] px-1 font-semibold", isActive ? "border-accent text-ink" : "border-transparent text-ink-soft hover:text-ink");

  return (
    <header className="border-b border-line bg-surface print:hidden">
      <div className="mx-auto flex max-w-7xl items-center gap-4 px-4 py-3 sm:px-6">
        <Logo />
        {me && (
          <div className="ml-4 hidden flex-1 lg:block lg:max-w-sm">
            <SearchBox />
          </div>
        )}
        <div className="ml-auto flex items-center gap-3">
          {me ? (
            <>
              <Link to="/notifications" className="relative flex h-10 w-10 items-center justify-center rounded-full hover:bg-panel" aria-label={`Notifications, ${me.unread_notifications} unread`}>
                <svg aria-hidden="true" viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
                  <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
                </svg>
                {me.unread_notifications > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 min-w-5 rounded-full bg-accent px-1 text-center text-xs font-bold text-accent-ink">
                    {me.unread_notifications}
                  </span>
                )}
              </Link>
              <AccountMenu />
              <button
                type="button"
                className="flex h-10 items-center rounded-lg border border-line px-3 font-semibold lg:hidden"
                aria-expanded={menu}
                aria-controls="mobile-nav"
                onClick={() => setMenu((m) => !m)}
              >
                Menu
              </button>
            </>
          ) : (
            <>
              <Link to="/sign-in" className="font-semibold text-accent hover:underline">
                Sign in
              </Link>
              <Link to="/join" className="rounded-lg bg-accent px-4 py-2 font-semibold text-accent-ink hover:brightness-110">
                Join
              </Link>
            </>
          )}
        </div>
      </div>
      {me && (
        <>
          <nav aria-label="Main" className="mx-auto hidden max-w-7xl gap-6 px-6 lg:flex">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} className={link}>
                {n.label}
              </NavLink>
            ))}
          </nav>
          {menu && (
            <nav id="mobile-nav" aria-label="Main" className="border-t border-line px-4 pb-4 lg:hidden">
              <div className="py-3">
                <SearchBox onDone={() => setMenu(false)} />
              </div>
              <ul>
                {NAV.map((n) => (
                  <li key={n.to}>
                    <NavLink to={n.to} className={({ isActive }) => cx("block rounded-lg px-3 py-3 font-semibold", isActive ? "bg-accent-soft text-accent" : "")}>
                      {n.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </>
      )}
    </header>
  );
}

function Footer() {
  const { meta, me } = useSession();
  const links = meta?.brand.footer_links ?? [];
  const updated = me?.library.updated_at ?? meta?.library.updated_at;
  return (
    <footer className="mt-16 border-t border-line bg-surface print:hidden">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-8 text-sm text-ink-soft sm:px-6 md:flex-row md:items-center md:justify-between">
        <div>
          <p className="font-semibold text-ink">{brandName(meta)}</p>
          <p>{meta?.brand.tagline}</p>
          {updated && <p className="mt-1">Library updated {relative(updated)}.</p>}
        </div>
        <nav aria-label="Legal">
          <ul className="flex flex-wrap gap-x-5 gap-y-2">
            {links.map((l) => (
              <li key={l.href}>
                <Link to={l.href} className="hover:text-accent hover:underline">
                  {l.label}
                </Link>
              </li>
            ))}
            {meta?.brand.support_email && (
              <li>
                <a href={`mailto:${meta.brand.support_email}`} className="hover:text-accent hover:underline">
                  Contact support
                </a>
              </li>
            )}
          </ul>
          <p className="mt-2">No patient information belongs here. We use only the cookies needed to keep you signed in.</p>
        </nav>
      </div>
    </footer>
  );
}

/** Records a page view (for users who agreed to tracking) and moves focus to the page. */
function usePageViews() {
  const { me } = useSession();
  const loc = useLocation();
  useEffect(() => {
    if (me) track({ event_type: "page_view", page: loc.pathname });
    document.getElementById("main")?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loc.pathname]);
}

export function Shell({ children }: { children: ReactNode }) {
  usePageViews();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <TopNav />
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 outline-none sm:px-6 print:max-w-none print:p-0">
        {children}
      </main>
      <Footer />
    </div>
  );
}
