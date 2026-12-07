// Deadline Calendar (PLAN 7.3): month and list views of comment, effective, compliance
// and reporting dates, with a calendar file for Outlook.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { track, type DeadlineRow } from "../api";
import { Button, DateChip, Empty, ErrorNote, FilterChips, ImpactBadge, PageTitle, Spinner, cx } from "../components/ui";
import { useApi } from "../data";
import { dueLabel, stateLabel, toDate } from "../format";

interface Resp {
  items: DeadlineRow[];
}
const TYPES = [
  { id: "comment", label: "Comment" },
  { id: "effective", label: "Effective" },
  { id: "compliance", label: "Compliance" },
  { id: "reporting", label: "Reporting" },
  { id: "registration", label: "Registration" },
  { id: "other", label: "Other" },
];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function iso(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function Calendar() {
  const today = new Date();
  const start = new Date(today.getFullYear(), today.getMonth(), 1);
  const end = new Date(today.getFullYear() + 1, today.getMonth() + 1, 0);
  const { data, error, loading, reload } = useApi<Resp>("/api/deadlines", { start: iso(start), end: iso(end) });
  const [view, setView] = useState<"list" | "month">("list");
  const [types, setTypes] = useState<string[]>([]);
  const [month, setMonth] = useState(new Date(today.getFullYear(), today.getMonth(), 1));

  const rows = useMemo(() => (data?.items ?? []).filter((d) => !types.length || types.includes(d.type ?? "other")), [data, types]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const d of data?.items ?? []) c[d.type ?? "other"] = (c[d.type ?? "other"] ?? 0) + 1;
    return c;
  }, [data]);

  return (
    <div>
      <PageTitle title="Deadline Calendar" subtitle="Comment periods, effective dates and compliance dates for the next 12 months.">
        <a
          href="/api/deadlines.ics"
          onClick={() => track({ event_type: "calendar_download", object_type: "deadline" })}
          className="inline-flex min-h-11 items-center rounded-lg bg-accent px-4 py-2 font-semibold text-accent-ink hover:brightness-110"
        >
          Add all to Outlook (.ics)
        </a>
      </PageTitle>

      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <FilterChips
          label="Deadline type"
          chips={TYPES.filter((t) => counts[t.id]).map((t) => ({ ...t, count: counts[t.id] }))}
          selected={types}
          onToggle={(id) => setTypes((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
        />
        <div role="group" aria-label="View" className="flex rounded-lg border border-line p-1">
          {(["list", "month"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={cx("min-h-9 rounded-md px-4 font-semibold capitalize", view === v ? "bg-accent text-accent-ink" : "")}>
              {v}
            </button>
          ))}
        </div>
      </div>

      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {loading && !data && <Spinner />}
      {data && rows.length === 0 && <Empty>No deadlines in the next 12 months{types.length ? " of these types" : ""}.</Empty>}
      {data && rows.length > 0 && (view === "list" ? <ListView rows={rows} /> : <MonthView rows={rows} month={month} setMonth={setMonth} />)}
    </div>
  );
}

function ListView({ rows }: { rows: DeadlineRow[] }) {
  const byMonth = new Map<string, DeadlineRow[]>();
  for (const d of rows) {
    const k = toDate(d.due_date)!.toLocaleDateString("en-US", { month: "long", year: "numeric" });
    byMonth.set(k, [...(byMonth.get(k) ?? []), d]);
  }
  return (
    <div className="space-y-8">
      {[...byMonth.entries()].map(([m, items]) => (
        <section key={m} aria-label={m}>
          <h2 className="mb-3 text-xl font-bold">{m}</h2>
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {items.map((d) => (
              <li key={d.deadline_id} className="flex gap-4 p-4">
                <DateChip date={d.due_date} />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-semibold capitalize text-ink-soft">
                    {d.type ?? "Deadline"} · {dueLabel(d.due_date)}
                    {d.jurisdiction && <span className="normal-case">· {stateLabel(d.jurisdiction)}</span>}
                    {d.resource?.impact && <ImpactBadge impact={d.resource.impact} />}
                  </p>
                  {d.resource ? (
                    <Link to={`/item/${d.resource.id}?ref=calendar`} className="font-semibold leading-snug hover:text-accent hover:underline">
                      {d.resource.title}
                    </Link>
                  ) : null}
                  {d.description && <p className="text-sm text-ink-soft">{d.description}</p>}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function MonthView({ rows, month, setMonth }: { rows: DeadlineRow[]; month: Date; setMonth: (d: Date) => void }) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells: (number | null)[] = [...Array(first.getDay()).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
  while (cells.length % 7) cells.push(null);
  const byDay = new Map<number, DeadlineRow[]>();
  for (const d of rows) {
    const t = toDate(d.due_date)!;
    if (t.getFullYear() === month.getFullYear() && t.getMonth() === month.getMonth()) byDay.set(t.getDate(), [...(byDay.get(t.getDate()) ?? []), d]);
  }
  const todayIso = iso(new Date());
  const label = month.toLocaleDateString("en-US", { month: "long", year: "numeric" });
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <Button variant="secondary" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>
          <span aria-hidden="true">←</span> Previous<span className="sr-only"> month</span>
        </Button>
        <h2 className="text-xl font-bold" aria-live="polite">{label}</h2>
        <Button variant="secondary" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>
          Next<span className="sr-only"> month</span> <span aria-hidden="true">→</span>
        </Button>
      </div>
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[40rem] table-fixed border-collapse rounded-xl bg-surface">
          <caption className="sr-only">Deadlines in {label}</caption>
          <thead>
            <tr>
              {WEEKDAYS.map((w) => (
                <th key={w} scope="col" className="border border-line bg-panel py-2 text-sm font-semibold">{w}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: cells.length / 7 }, (_, r) => (
              <tr key={r}>
                {cells.slice(r * 7, r * 7 + 7).map((day, i) => {
                  const items = day ? byDay.get(day) ?? [] : [];
                  const isToday = !!day && iso(new Date(month.getFullYear(), month.getMonth(), day)) === todayIso;
                  return (
                    <td key={i} className={cx("h-28 border border-line p-1.5 align-top", !day && "bg-page")}>
                      {day && (
                        <>
                          <span className={cx("inline-flex h-7 w-7 items-center justify-center rounded-full text-sm font-semibold", isToday && "bg-accent text-accent-ink")}>{day}</span>
                          <ul className="mt-1 space-y-1">
                            {items.slice(0, 3).map((d) => (
                              <li key={d.deadline_id}>
                                <Link
                                  to={d.resource ? `/item/${d.resource.id}?ref=calendar` : "#"}
                                  title={d.resource?.title ?? d.description ?? ""}
                                  className={cx(
                                    "block truncate rounded px-1.5 py-0.5 text-xs font-medium",
                                    d.resource?.impact === "High" ? "bg-high text-high-ink" : d.resource?.impact === "Medium" ? "bg-medium text-medium-ink" : "bg-low text-low-ink",
                                  )}
                                >
                                  <span className="capitalize">{d.type}</span>: {d.resource?.title ?? d.description}
                                </Link>
                              </li>
                            ))}
                            {items.length > 3 && <li className="text-xs text-ink-soft">+{items.length - 3} more</li>}
                          </ul>
                        </>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
