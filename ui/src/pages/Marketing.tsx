// Marketing: healthcare marketing news, success stories, growth ideas, rules and events in one place.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type EventRow, type ResourceCard as RC } from "../api";
import { ResourceCard } from "../components/ResourceCard";
import { Button, DateChip, Empty, ErrorNote, FilterChips, PageTitle, SidePanel, Spinner, cx } from "../components/ui";
import { fmtDate } from "../format";

interface Counted {
  id: string;
  name: string;
  count: number;
}
interface MarketingResponse {
  topic: { id: string; name: string; description: string | null };
  subtopics: Counted[];
  types: Counted[];
  total_all: number;
  total: number;
  page: number;
  page_size: number;
  items: RC[];
  events: EventRow[];
}

/** Quick ways in: the questions marketing leaders bring to this page. */
const START_HERE = [
  { id: "T12-08", label: "What's new", hint: "New approaches and trends" },
  { id: "T12-09", label: "Who's doing it well", hint: "Success stories from other systems" },
  { id: "T12-10", label: "Growing profitably", hint: "ROI, budgets and growth" },
  { id: "T12-11", label: "AI & martech", hint: "Tools and how teams use them" },
  { id: "T12-06", label: "Staying compliant", hint: "Pixels, privacy and ad rules" },
  { id: "T12-14", label: "Where to find ideas", hint: "Podcasts, awards, communities" },
];

const PAGE_SIZE = 24;

export default function Marketing() {
  const [sp, setSp] = useSearchParams();
  const sub = sp.getAll("sub");
  const sort = sp.get("sort") === "impact" ? "impact" : "newest";
  const key = sub.join(",") + "|" + sort;
  const [data, setData] = useState<MarketingResponse | null>(null);
  const [items, setItems] = useState<RC[]>([]);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [alert, setAlert] = useState<string | null>(null);

  // first page whenever the filters change
  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    api
      .get<MarketingResponse>("/api/marketing", { sub, sort, page: 1, page_size: PAGE_SIZE })
      .then((d) => {
        if (!live) return;
        setData(d);
        setItems(d.items);
        setPage(1);
      })
      .catch((e) => live && setError(e))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const more = async () => {
    setLoading(true);
    try {
      const d = await api.get<MarketingResponse>("/api/marketing", { sub, sort, page: page + 1, page_size: PAGE_SIZE });
      setItems((xs) => [...xs, ...d.items]);
      setPage(page + 1);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };

  const setSub = (next: string[]) => {
    const p = new URLSearchParams(sp);
    p.delete("sub");
    next.forEach((x) => p.append("sub", x));
    setSp(p, { replace: true });
  };
  const toggleSub = (id: string) => setSub(sub.includes(id) ? sub.filter((x) => x !== id) : [...sub, id]);
  const setSort = (s: string) => {
    const p = new URLSearchParams(sp);
    if (s === "newest") p.delete("sort");
    else p.set("sort", s);
    setSp(p, { replace: true });
  };

  const counts = Object.fromEntries((data?.subtopics ?? []).map((s) => [s.id, s.count]));
  const chips = (data?.subtopics ?? []).filter((s) => s.count > 0 || sub.includes(s.id)).map((s) => ({ id: s.id, label: s.name, count: s.count }));
  const names = Object.fromEntries((data?.subtopics ?? []).map((s) => [s.id, s.name]));

  const createAlert = async () => {
    const topic = sub.length ? sub : [data?.topic.id ?? "T12"];
    await api.post("/api/me/saved-searches", {
      name: sub.length ? `Marketing: ${sub.map((s) => names[s] ?? s).join(", ")}` : "Marketing",
      filters: { topic },
      alert_frequency: "weekly",
    });
    setAlert("Weekly marketing emails are on. Change or stop them in Saved items.");
  };

  return (
    <div>
      <PageTitle
        title="Marketing"
        subtitle="New approaches, results from other health systems, ways to grow profitably, the rules to follow, and where to find your next idea."
      />

      <nav aria-label="Start here" className="mb-8">
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {START_HERE.map((s) => {
            const on = sub.length === 1 && sub[0] === s.id;
            return (
              <li key={s.id}>
                <button
                  type="button"
                  aria-pressed={on}
                  onClick={() => setSub(on ? [] : [s.id])}
                  className={cx(
                    "block h-full w-full rounded-xl border p-4 text-left hover:border-accent",
                    on ? "border-accent bg-accent-soft" : "border-line bg-surface",
                  )}
                >
                  <span className="block font-bold leading-snug">{s.label}</span>
                  <span className="mt-1 block text-sm text-ink-soft">{s.hint}</span>
                  {data && <span className="mt-2 block text-sm font-semibold tabular-nums text-accent">{counts[s.id] ?? 0} items</span>}
                </button>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-5">
          {chips.length > 0 && (
            <FilterChips label="Marketing topics" chips={chips} selected={sub} onToggle={toggleSub} />
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p role="status" className="text-ink-soft">
              {data ? (
                <>
                  <b className="text-ink">{data.total}</b> {data.total === 1 ? "item" : "items"}
                  {sub.length ? ` in ${sub.map((s) => names[s] ?? s).join(" or ")}` : " on healthcare marketing"}
                </>
              ) : (
                " "
              )}
            </p>
            <div className="flex items-center gap-3">
              {sub.length > 0 && (
                <button type="button" className="font-semibold text-accent hover:underline" onClick={() => setSub([])}>
                  Show all
                </button>
              )}
              <label className="flex items-center gap-2">
                <span className="text-sm text-ink-soft">Sort</span>
                <select value={sort} onChange={(e) => setSort(e.target.value)} className="min-h-10 rounded-lg border border-line bg-page px-2">
                  <option value="newest">Newest</option>
                  <option value="impact">Most important</option>
                </select>
              </label>
            </div>
          </div>
          {error ? <ErrorNote error={error} /> : null}
          {loading && !data && <Spinner />}
          {data && items.length === 0 && <Empty>No marketing items here yet. The daily collection adds new ones as they are published.</Empty>}
          <ul className="space-y-4">
            {items.map((it, i) => (
              <li key={it.id}>
                <ResourceCard item={it} position={i + 1} headingLevel={2} />
              </li>
            ))}
          </ul>
          {data && items.length < data.total && (
            <div className="text-center">
              <Button variant="secondary" onClick={more} disabled={loading}>
                {loading ? "Loading…" : `Show more (${data.total - items.length} left)`}
              </Button>
            </div>
          )}
        </div>

        <div className="space-y-6">
          <SidePanel title="Marketing conferences">
            {data?.events.length ? (
              <ul className="space-y-4">
                {data.events.map((e) => (
                  <li key={e.event_id} className="flex gap-3">
                    <DateChip date={e.start_at} />
                    <div className="min-w-0">
                      {e.registration_url ? (
                        <a href={e.registration_url} target="_blank" rel="noopener noreferrer" className="font-semibold leading-snug hover:text-accent hover:underline">
                          {e.title}
                          <span className="sr-only"> (opens the organizer's site)</span>
                        </a>
                      ) : (
                        <p className="font-semibold leading-snug">{e.title}</p>
                      )}
                      <p className="text-sm text-ink-soft">{[fmtDate(e.start_at), e.location].filter(Boolean).join(" · ")}</p>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-soft">{data ? "No upcoming marketing events yet." : "Loading…"}</p>
            )}
            <Link to="/events" className="mt-4 inline-block font-semibold text-accent hover:underline">
              All events
            </Link>
          </SidePanel>
          <SidePanel title="Marketing emails">
            <p className="text-ink-soft">
              Get a weekly email with new {sub.length ? sub.map((s) => names[s] ?? s).join(" or ") : "marketing"} items.
            </p>
            <Button className="mt-4 w-full" onClick={createAlert} disabled={!!alert || !data}>
              {alert ? "Emails on ✓" : "Send me weekly marketing emails"}
            </Button>
            {alert && <p role="status" className="mt-2 text-sm">{alert}</p>}
          </SidePanel>
          {data && data.types.length > 0 && (
            <SidePanel title="What's here">
              <ul className="space-y-1">
                {data.types.map((t) => (
                  <li key={t.id} className="flex justify-between gap-3">
                    <span>{t.name}</span>
                    <span className="font-semibold tabular-nums">{t.count}</span>
                  </li>
                ))}
              </ul>
            </SidePanel>
          )}
          <SidePanel title="Ask about marketing">
            <p className="text-ink-soft">Need something specific, like what other systems spend on orthopedic campaigns? Ask the research assistant.</p>
            <Link to="/ask" className="mt-3 inline-block font-semibold text-accent hover:underline">
              Ask a question
            </Link>
          </SidePanel>
        </div>
      </div>
    </div>
  );
}
