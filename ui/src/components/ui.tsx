// Small building blocks used on every page (PLAN 7.2).
import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Impact, Why } from "../api";
import { toDate } from "../format";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

// ---- buttons -------------------------------------------------------------------------------
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" };
export function Button({ variant = "primary", className, ...rest }: BtnProps) {
  return (
    <button
      className={cx(
        "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2 text-base font-semibold",
        "disabled:cursor-not-allowed disabled:opacity-60",
        variant === "primary" && "bg-accent text-accent-ink hover:brightness-110",
        variant === "secondary" && "border border-line bg-surface text-ink hover:bg-panel",
        variant === "ghost" && "text-accent hover:bg-accent-soft",
        className,
      )}
      {...rest}
    />
  );
}

export function ButtonLink({ to, children, variant = "primary" }: { to: string; children: ReactNode; variant?: "primary" | "secondary" }) {
  return (
    <Link
      to={to}
      className={cx(
        "inline-flex min-h-11 items-center justify-center rounded-lg px-5 py-2 text-base font-semibold",
        variant === "primary" ? "bg-accent text-accent-ink hover:brightness-110" : "border border-line bg-surface text-ink hover:bg-panel",
      )}
    >
      {children}
    </Link>
  );
}

// ---- badges ---------------------------------------------------------------------------------
const IMPACT: Record<Impact, string> = {
  High: "bg-high text-high-ink",
  Medium: "bg-medium text-medium-ink",
  Low: "bg-low text-low-ink",
};

/** Colour is never the only signal: the word is always there (PLAN 7.1). */
export function ImpactBadge({ impact }: { impact: Impact | null }) {
  if (!impact) return null;
  return (
    <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-sm font-semibold", IMPACT[impact])}>
      <span aria-hidden="true">{impact === "High" ? "▲" : impact === "Medium" ? "■" : "▼"}</span>
      {impact} impact
    </span>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "accent" | "good" | "new" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-sm font-medium",
        tone === "neutral" && "bg-panel text-ink-soft",
        tone === "accent" && "bg-accent-soft text-accent",
        tone === "good" && "bg-panel text-good",
        tone === "new" && "bg-accent text-accent-ink",
      )}
    >
      {tone === "good" && <span aria-hidden="true" className="h-2 w-2 rounded-full bg-good" />}
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string | null }) {
  if (!status) return null;
  const final = status === "Final" || status === "Effective";
  return <Badge tone={final ? "good" : "neutral"}>{status}</Badge>;
}

// ---- calendar chip: month over day ----------------------------------------------------------
export function DateChip({ date, label }: { date: string | null | undefined; label?: string }) {
  const d = toDate(date);
  if (!d) return null;
  const month = d.toLocaleDateString("en-US", { month: "short" }).toUpperCase();
  return (
    <div
      className="flex w-14 shrink-0 flex-col overflow-hidden rounded-lg border border-line bg-surface text-center"
      aria-label={label ?? d.toLocaleDateString("en-US", { dateStyle: "long" })}
      role="img"
    >
      <span className="bg-accent py-0.5 text-xs font-bold tracking-wide text-accent-ink">{month}</span>
      <span className="py-1 text-xl font-bold leading-tight">{d.getDate()}</span>
    </div>
  );
}

// ---- stat strip -----------------------------------------------------------------------------
export function StatTile({ value, label, to }: { value: number | string; label: string; to?: string }) {
  const body = (
    <>
      <span className="block text-3xl font-bold tabular-nums">{value}</span>
      <span className="mt-1 block text-sm text-ink-soft">{label}</span>
    </>
  );
  const cls = "block rounded-xl border border-line bg-surface p-4 hover:border-accent";
  return to ? (
    <Link to={to} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

export function StatStrip({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">{children}</div>;
}

// ---- panels and sections --------------------------------------------------------------------
export function Section({ title, action, children, id }: { title: string; action?: ReactNode; children: ReactNode; id?: string }) {
  const hid = useId();
  return (
    <section aria-labelledby={hid} id={id} className="mt-10">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={hid} className="text-xl font-bold">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

export function SidePanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <aside className="rounded-xl bg-panel p-5">
      <h2 className="mb-3 text-lg font-bold">{title}</h2>
      {children}
    </aside>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("rounded-xl border border-line bg-surface p-5", className)}>{children}</div>;
}

// ---- filter chips ---------------------------------------------------------------------------
export interface Chip {
  id: string;
  label: string;
  count?: number;
}
export function FilterChips({ chips, selected, onToggle, label }: { chips: Chip[]; selected: string[]; onToggle: (id: string) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {chips.map((c) => {
        const on = selected.includes(c.id);
        return (
          <button
            key={c.id}
            type="button"
            aria-pressed={on}
            onClick={() => onToggle(c.id)}
            className={cx(
              "min-h-9 rounded-full border px-3 py-1 text-sm font-medium",
              on ? "border-accent bg-accent text-accent-ink" : "border-line bg-surface text-ink hover:border-accent",
            )}
          >
            {c.label}
            {c.count !== undefined && <span className={cx("ml-1.5", on ? "" : "text-ink-faint")}>{c.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

// ---- "Why am I seeing this?" ----------------------------------------------------------------
export function WhyButton({ why }: { why?: Why }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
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
  if (!why || why.reasons.length === 0) return null;
  return (
    <div ref={ref} className="relative inline-block">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="text-sm text-ink-soft underline decoration-dotted underline-offset-4 hover:text-accent"
      >
        Why am I seeing this?
      </button>
      {open && (
        <div id={id} role="dialog" aria-label="Why you are seeing this" className="absolute left-0 z-20 mt-2 w-72 max-w-[85vw] rounded-xl border border-line bg-surface p-4 shadow-lg">
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {why.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ---- states -----------------------------------------------------------------------------------
export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-ink-soft">
      <span aria-hidden="true" className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-accent" />
      {label}…
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="rounded-xl border border-high bg-high p-4 text-high-ink">
      <p>{msg}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 font-semibold underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-dashed border-line p-6 text-ink-soft">{children}</p>;
}

export function PageTitle({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-ink-soft">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}
