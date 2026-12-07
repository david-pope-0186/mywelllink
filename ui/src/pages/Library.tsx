// Resource Library and Search results (PLAN 7.3): one page, two modes.
// Everything lives in the URL (?q=&topic=&impact=&page=...), so views can be bookmarked.
import { useEffect, useId, useState, type FormEvent } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { api, track, type EventRow, type ResourceCard as RC } from "../api";
import { ResourceCard } from "../components/ResourceCard";
import { Button, DateChip, Empty, ErrorNote, PageTitle, Spinner, cx } from "../components/ui";
import { useApi } from "../data";
import { plural } from "../format";
import { useSession } from "../session";

type Facet = { id: string; name: string; count: number };
interface ListResponse {
  total: number;
  page: number;
  page_size: number;
  sort: string;
  items: RC[];
  facets: Record<string, Facet[]>;
  query_id: string | null;
  events?: EventRow[];
  ask_research_assistant?: boolean;
}

const FACETS: { key: string; label: string }[] = [
  { key: "topic", label: "Topic" },
  { key: "type", label: "Type" },
  { key: "impact", label: "Impact" },
  { key: "role", label: "Role" },
  { key: "facility", label: "Facility type" },
  { key: "jurisdiction", label: "Where it applies" },
  { key: "source", label: "Source" },
];
const SORTS = [
  { id: "for_you", label: "Best for you" },
  { id: "newest", label: "Newest" },
  { id: "impact", label: "Impact" },
  { id: "relevance", label: "Best match" },
];
const PAGE_SIZE = 20;

export default function Library({ mode }: { mode: "library" | "search" }) {
  const [sp, setSp] = useSearchParams();
  const loc = useLocation();
  const { meta } = useSession();
  const q = sp.get("q") ?? "";
  const page = Number(sp.get("page") ?? 1);
  const newOnly = sp.get("new") === "1";
  const sort = sp.get("sort") ?? (q ? "relevance" : mode === "library" ? "for_you" : "newest");
  const selected = Object.fromEntries(FACETS.map((f) => [f.key, sp.getAll(f.key)]));
  const [showFilters, setShowFilters] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);

  const params = { q: q || undefined, sort, page, page_size: PAGE_SIZE, new_only: newOnly, ...selected };
  const path = mode === "search" ? (q ? "/api/search" : null) : "/api/resources";
  const { data, error, loading, reload } = useApi<ListResponse>(path, params);

  useEffect(() => setSaved(null), [loc.search]);

  const update = (fn: (p: URLSearchParams) => void, resetPage = true) => {
    const next = new URLSearchParams(sp);
    fn(next);
    if (resetPage) next.delete("page");
    setSp(next);
  };
  const toggle = (key: string, id: string) => {
    update((p) => {
      const cur = p.getAll(key);
      p.delete(key);
      (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]).forEach((x) => p.append(key, x));
    });
    track({ event_type: "filter_change", page: loc.pathname, metadata: { [key]: id } });
  };
  const activeChips = FACETS.flatMap((f) =>
    selected[f.key].map((id) => ({ key: f.key, id, name: data?.facets[f.key]?.find((x) => x.id === id)?.name ?? id })),
  );
  const anyFilter = activeChips.length > 0 || newOnly;

  const saveSearch = async () => {
    const filters: Record<string, unknown> = Object.fromEntries(Object.entries(selected).filter(([, v]) => v.length));
    if (newOnly) filters.new_only = true;
    await api.post("/api/me/saved-searches", { query_text: q || null, filters, alert_frequency: "weekly", name: q || "Library filter" });
    setSaved("Saved. You'll get a weekly email when new items match (manage it in Saved items).");
  };

  const title = mode === "search" ? (q ? `Results for “${q}”` : "Search") : "Resource Library";

  return (
    <div>
      <PageTitle
        title={title}
        subtitle={data ? `${plural(data.total, "item")}${anyFilter ? " match your filters" : ""}` : undefined}
      >
        <div className="flex flex-wrap items-center gap-2">
          <SortSelect value={sort} hasQuery={!!q} onChange={(v) => update((p) => p.set("sort", v))} />
          <button
            type="button"
            className="min-h-11 rounded-lg border border-line px-3 font-semibold lg:hidden"
            aria-expanded={showFilters}
            aria-controls="filters"
            onClick={() => setShowFilters((s) => !s)}
          >
            Filters{activeChips.length ? ` (${activeChips.length})` : ""}
          </button>
        </div>
      </PageTitle>

      {mode === "library" && <LibrarySearch initial={q} onSearch={(v) => update((p) => (v ? p.set("q", v) : p.delete("q")))} />}

      <div className="mt-6 grid gap-8 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside id="filters" aria-label="Filters" className={cx("space-y-2", showFilters ? "block" : "hidden lg:block")}>
          <label className="flex min-h-11 items-center gap-3 rounded-lg bg-panel px-3 font-semibold">
            <input type="checkbox" className="h-5 w-5" checked={newOnly} onChange={() => update((p) => (newOnly ? p.delete("new") : p.set("new", "1")))} />
            New since my last visit
          </label>
          {FACETS.map((f) => (
            <FacetGroup key={f.key} label={f.label} items={data?.facets[f.key] ?? []} selected={selected[f.key]} onToggle={(id) => toggle(f.key, id)} />
          ))}
        </aside>

        <div aria-busy={loading}>
          {(activeChips.length > 0 || newOnly) && (
            <div className="mb-4 flex flex-wrap items-center gap-2">
              {newOnly && <RemoveChip label="New since my last visit" onRemove={() => update((p) => p.delete("new"))} />}
              {activeChips.map((c) => (
                <RemoveChip key={c.key + c.id} label={c.name} onRemove={() => toggle(c.key, c.id)} />
              ))}
              <button type="button" className="text-sm font-semibold text-accent underline" onClick={() => setSp(q ? { q } : {})}>
                Clear all
              </button>
            </div>
          )}

          {(q || anyFilter) && data && (
            <div className="mb-4 flex flex-wrap items-center gap-3">
              <Button variant="secondary" onClick={saveSearch} disabled={!!saved}>
                {saved ? "Saved ✓" : "Save this search and alert me"}
              </Button>
              {saved && <p role="status" className="text-sm text-ink-soft">{saved}</p>}
            </div>
          )}

          {mode === "search" && !q && <Empty>Type in the search box at the top of the page.</Empty>}
          {error ? <ErrorNote error={error} onRetry={reload} /> : null}
          {loading && !data && <Spinner />}

          {data && data.events && data.events.length > 0 && (
            <section aria-label="Matching events" className="mb-6 rounded-xl bg-panel p-4">
              <h2 className="mb-3 font-bold">Events</h2>
              <ul className="space-y-3">
                {data.events.map((e) => (
                  <li key={e.event_id} className="flex gap-3">
                    <DateChip date={e.start_at} />
                    <div>
                      <Link to="/events" className="font-semibold hover:text-accent hover:underline">{e.title}</Link>
                      <p className="text-sm text-ink-soft">{[e.organizer, e.location].filter(Boolean).join(" · ")}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {data && data.items.length === 0 && (
            <Empty>
              Nothing matches{q ? ` “${q}”` : ""}{anyFilter ? " with these filters" : ""}. Try fewer words or remove a filter.
            </Empty>
          )}

          {data && (
            <ol className={cx("space-y-4", loading && "opacity-60")} start={(page - 1) * PAGE_SIZE + 1}>
              {data.items.map((it, i) => (
                <li key={it.id}>
                  <ResourceCard item={{ ...it, ref: q ? "search" : "library" }} position={(page - 1) * PAGE_SIZE + i + 1} queryId={data.query_id} />
                </li>
              ))}
            </ol>
          )}

          {data && data.total > PAGE_SIZE && (
            <Pager page={page} pages={Math.ceil(data.total / PAGE_SIZE)} onPage={(n) => update((p) => p.set("page", String(n)), false)} />
          )}

          {data && mode === "search" && (data.ask_research_assistant || data.total < 10) && (
            <aside className="mt-8 rounded-xl border border-line bg-surface p-5">
              <h2 className="text-lg font-bold">Not finding it?</h2>
              {meta?.features.llm_research ? (
                <>
                  <p className="mt-1 text-ink-soft">
                    The research assistant searches trusted sources on the web, answers with citations, and lets you add the best ones to the library.
                  </p>
                  <Link
                    to={`/ask?q=${encodeURIComponent(q)}${data.query_id ? `&query_id=${data.query_id}` : ""}`}
                    className="mt-3 inline-flex min-h-11 items-center rounded-lg bg-accent px-4 font-semibold text-accent-ink hover:brightness-110"
                  >
                    Ask the research assistant
                  </Link>
                </>
              ) : (
                <p className="mt-1 text-ink-soft">Tell us what you were looking for and we'll add sources that cover it.</p>
              )}
            </aside>
          )}
        </div>
      </div>
    </div>
  );
}

function LibrarySearch({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [v, setV] = useState(initial);
  const id = useId();
  useEffect(() => setV(initial), [initial]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSearch(v.trim());
  };
  return (
    <form role="search" onSubmit={submit} className="flex max-w-2xl gap-2">
      <label htmlFor={id} className="sr-only">Search the library</label>
      <input id={id} type="search" value={v} onChange={(e) => setV(e.target.value)} placeholder="Search the library" className="min-h-11 min-w-0 flex-1 rounded-lg border border-line bg-surface px-3" />
      <Button type="submit">Search</Button>
    </form>
  );
}

function SortSelect({ value, hasQuery, onChange }: { value: string; hasQuery: boolean; onChange: (v: string) => void }) {
  const id = useId();
  return (
    <div className="flex items-center gap-2">
      <label htmlFor={id} className="text-sm font-semibold">Sort</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className="min-h-11 rounded-lg border border-line bg-surface px-2">
        {SORTS.filter((s) => s.id !== "relevance" || hasQuery).map((s) => (
          <option key={s.id} value={s.id}>{s.label}</option>
        ))}
      </select>
    </div>
  );
}

function FacetGroup({ label, items, selected, onToggle }: { label: string; items: Facet[]; selected: string[]; onToggle: (id: string) => void }) {
  const [all, setAll] = useState(false);
  if (!items.length && !selected.length) return null;
  const shown = all ? items : items.slice(0, 6);
  return (
    <details open={label === "Topic" || label === "Impact" || selected.length > 0} className="rounded-lg border border-line bg-surface">
      <summary className="flex min-h-11 cursor-pointer items-center px-3 font-semibold">
        {label}
        {selected.length > 0 && <span className="ml-2 rounded-full bg-accent px-2 text-xs text-accent-ink">{selected.length}</span>}
      </summary>
      <fieldset className="space-y-1 px-3 pb-3">
        <legend className="sr-only">{label}</legend>
        {shown.map((f) => (
          <label key={f.id} className="flex min-h-9 items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={selected.includes(f.id)} onChange={() => onToggle(f.id)} />
            <span className="flex-1">{f.name}</span>
            <span className="tabular-nums text-ink-faint">{f.count}</span>
          </label>
        ))}
        {items.length > 6 && (
          <button type="button" className="text-sm font-semibold text-accent" onClick={() => setAll((a) => !a)}>
            {all ? "Show fewer" : `Show all ${items.length}`}
          </button>
        )}
      </fieldset>
    </details>
  );
}

function RemoveChip({ label, onRemove }: { label: string; onRemove: () => void }) {
  return (
    <button type="button" onClick={onRemove} className="inline-flex min-h-9 items-center gap-1 rounded-full bg-accent px-3 text-sm font-medium text-accent-ink">
      {label}
      <span aria-hidden="true">×</span>
      <span className="sr-only">(remove filter)</span>
    </button>
  );
}

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (n: number) => void }) {
  return (
    <nav aria-label="Pages" className="mt-6 flex flex-wrap items-center justify-center gap-2">
      <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
      <span className="px-3 text-ink-soft">
        Page {page} of {pages}
      </span>
      <Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
    </nav>
  );
}
