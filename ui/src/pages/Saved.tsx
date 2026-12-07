// Saved items in named reading lists, and saved searches with their alerts (PLAN 7.3).
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, qs, type ResourceCard as RC } from "../api";
import { ResourceCard } from "../components/ResourceCard";
import { Button, Empty, ErrorNote, PageTitle, Spinner, cx } from "../components/ui";
import { useApi } from "../data";
import { fmtDate } from "../format";

interface SavedRow {
  object_type: string;
  object_id: string;
  collection_id: string | null;
  saved_at: string;
  note: string | null;
  item: (RC & { title?: string; event_id?: string; report_id?: string }) | null;
  available: boolean;
}
interface Collection {
  collection_id: string;
  name: string;
  items: number;
}
interface SavedSearch {
  saved_search_id: string;
  name: string | null;
  query_text: string | null;
  filters: Record<string, unknown>;
  alert_frequency: string;
  last_sent_at: string | null;
}

export default function Saved() {
  const [tab, setTab] = useState<"items" | "searches">("items");
  return (
    <div>
      <PageTitle title="Saved" subtitle="Your reading lists and the searches you asked us to watch." />
      <div role="tablist" aria-label="Saved" className="mb-6 flex gap-6 border-b border-line">
        {(
          [
            ["items", "Saved items"],
            ["searches", "Saved searches & alerts"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            role="tab"
            id={`tab-${id}`}
            aria-selected={tab === id}
            aria-controls={`panel-${id}`}
            onClick={() => setTab(id)}
            className={cx("-mb-px min-h-11 border-b-[3px] px-1 font-semibold", tab === id ? "border-accent" : "border-transparent text-ink-soft")}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "items" ? <Items /> : <Searches />}
      </div>
    </div>
  );
}

function Items() {
  const [list, setList] = useState<string | null>(null);
  const cols = useApi<Collection[]>("/api/me/collections");
  const saved = useApi<{ items: SavedRow[] }>("/api/me/saved", { collection_id: list ?? undefined });
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      cols.reload();
      saved.reload();
    } catch (e) {
      setError(e);
    }
  };
  const create = (e: FormEvent) => {
    e.preventDefault();
    if (newName.trim()) run(async () => {
      await api.post("/api/me/collections", { name: newName.trim() });
      setNewName("");
    });
  };
  const current = cols.data?.find((c) => c.collection_id === list);

  return (
    <div className="grid gap-8 lg:grid-cols-[16rem_minmax(0,1fr)]">
      <nav aria-label="Reading lists" className="space-y-2">
        <ListButton active={list === null} onClick={() => setList(null)} label="All saved items" />
        {cols.data?.map((c) => (
          <ListButton key={c.collection_id} active={list === c.collection_id} onClick={() => setList(c.collection_id)} label={c.name} count={c.items} />
        ))}
        <form onSubmit={create} className="pt-3">
          <label htmlFor="newlist" className="text-sm font-semibold">New reading list</label>
          <div className="mt-1 flex gap-2">
            <input id="newlist" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Board packet" maxLength={120} className="min-h-10 min-w-0 flex-1 rounded-lg border border-line bg-surface px-3" />
            <Button type="submit" variant="secondary" disabled={!newName.trim()}>Add</Button>
          </div>
        </form>
      </nav>

      <div className="min-w-0">
        {error ? <ErrorNote error={error} /> : null}
        {current && (
          <div className="mb-4 flex flex-wrap items-center gap-3">
            {renaming !== null ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  run(async () => {
                    await api.put(`/api/me/collections/${current.collection_id}`, { name: renaming });
                    setRenaming(null);
                  });
                }}
                className="flex gap-2"
              >
                <label htmlFor="rename" className="sr-only">List name</label>
                <input id="rename" value={renaming} onChange={(e) => setRenaming(e.target.value)} className="min-h-10 rounded-lg border border-line bg-surface px-3" />
                <Button type="submit" variant="secondary">Save name</Button>
              </form>
            ) : (
              <>
                <h2 className="text-xl font-bold">{current.name}</h2>
                <button type="button" className="text-sm font-semibold text-accent underline" onClick={() => setRenaming(current.name)}>Rename</button>
              </>
            )}
            <button
              type="button"
              className="text-sm font-semibold text-high-ink underline"
              onClick={() => {
                if (confirm(`Delete the list “${current.name}”? Its items stay saved.`))
                  run(async () => {
                    await api.del(`/api/me/collections/${current.collection_id}`);
                    setList(null);
                  });
              }}
            >
              Delete list
            </button>
          </div>
        )}
        {saved.data && saved.data.items.some((x) => x.object_type === "resource" && x.available) && (
          <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl bg-panel p-3">
            <span className="font-semibold">For your board or leadership team:</span>
            <Link to={`/brief${current ? `?collection=${current.collection_id}` : ""}`} className="inline-flex min-h-10 items-center rounded-lg bg-accent px-4 font-semibold text-accent-ink hover:brightness-110">
              Make a one-page brief
            </Link>
            <a href={`/api/me/brief.docx${current ? `?collection_id=${current.collection_id}` : ""}`} className="font-semibold text-accent hover:underline">
              Download as Word
            </a>
          </div>
        )}
        {saved.loading && !saved.data && <Spinner />}
        {saved.data && saved.data.items.length === 0 && (
          <Empty>
            Nothing saved{current ? " in this list" : ""} yet. Use <b>Save</b> on any item page to keep it here.
          </Empty>
        )}
        <ul className="space-y-4">
          {saved.data?.items.map((s) => (
            <li key={s.object_type + s.object_id}>
              {s.object_type === "resource" && s.item ? (
                <ResourceCard
                  item={{ ...s.item, ref: "collection" }}
                  compact
                  actions={
                    <span className="flex flex-wrap items-center gap-3">
                      <MoveTo row={s} lists={cols.data ?? []} onMove={(cid) => run(() => api.post("/api/me/saved", { object_type: s.object_type, object_id: s.object_id, collection_id: cid, note: s.note }))} />
                      <button type="button" className="font-semibold text-high-ink underline" onClick={() => run(() => api.del(`/api/me/saved/${s.object_type}/${s.object_id}`))}>
                        Remove
                      </button>
                    </span>
                  }
                />
              ) : (
                <div className="flex justify-between rounded-xl border border-line bg-surface p-4">
                  <span>{s.item?.title ?? `${s.object_type} ${s.object_id}`}{!s.available && " (no longer available)"}</span>
                  <button type="button" className="font-semibold text-high-ink underline" onClick={() => run(() => api.del(`/api/me/saved/${s.object_type}/${s.object_id}`))}>
                    Remove
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function ListButton({ active, onClick, label, count }: { active: boolean; onClick: () => void; label: string; count?: number }) {
  return (
    <button
      type="button"
      aria-current={active ? "true" : undefined}
      onClick={onClick}
      className={cx("flex min-h-11 w-full items-center justify-between rounded-lg px-3 text-left font-semibold", active ? "bg-accent-soft text-accent" : "hover:bg-panel")}
    >
      <span>{label}</span>
      {count !== undefined && <span className="tabular-nums text-ink-faint">{count}</span>}
    </button>
  );
}

function MoveTo({ row, lists, onMove }: { row: SavedRow; lists: Collection[]; onMove: (cid: string | null) => void }) {
  if (!lists.length) return null;
  const id = `move-${row.object_id}`;
  return (
    <span className="flex items-center gap-1">
      <label htmlFor={id} className="text-ink-soft">List:</label>
      <select id={id} value={row.collection_id ?? ""} onChange={(e) => onMove(e.target.value || null)} className="rounded-lg border border-line bg-surface px-2 py-1">
        <option value="">None</option>
        {lists.map((l) => (
          <option key={l.collection_id} value={l.collection_id}>{l.name}</option>
        ))}
      </select>
    </span>
  );
}

function searchLink(s: SavedSearch): string {
  const f = s.filters as Record<string, string[] | boolean>;
  if (f.policy_only) return "/policy";
  const params: Record<string, string | string[] | boolean | undefined> = { q: s.query_text ?? undefined };
  for (const [k, v] of Object.entries(f)) if (k !== "new_only" && Array.isArray(v)) params[k] = v;
  if (f.new_only) params.new = "1";
  return `${s.query_text ? "/search" : "/library"}${qs(params as never)}`;
}

function Searches() {
  const { data, error, loading, reload } = useApi<SavedSearch[]>("/api/me/saved-searches");
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (loading && !data) return <Spinner />;
  if (!data?.length)
    return <Empty>No saved searches yet. Search or filter the library, then choose “Save this search and alert me”.</Empty>;
  return (
    <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
      {data.map((s) => (
        <li key={s.saved_search_id} className="flex flex-wrap items-center gap-4 p-4">
          <div className="min-w-0 flex-1">
            <Link to={searchLink(s)} className="font-semibold hover:text-accent hover:underline">{s.name || s.query_text || "Saved filter"}</Link>
            <p className="text-sm text-ink-soft">
              {s.query_text ? `“${s.query_text}”` : "Filters only"}
              {s.last_sent_at ? ` · last alert ${fmtDate(s.last_sent_at)}` : ""}
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            Email me
            <select
              value={s.alert_frequency}
              onChange={async (e) => {
                await api.put(`/api/me/saved-searches/${s.saved_search_id}`, { alert_frequency: e.target.value });
                reload();
              }}
              className="min-h-9 rounded-lg border border-line bg-surface px-2"
            >
              <option value="instant">as soon as there's something new</option>
              <option value="daily">daily</option>
              <option value="weekly">weekly</option>
              <option value="off">never (just keep the search)</option>
            </select>
          </label>
          <button
            type="button"
            className="text-sm font-semibold text-high-ink underline"
            onClick={async () => {
              await api.del(`/api/me/saved-searches/${s.saved_search_id}`);
              reload();
            }}
          >
            Delete
          </button>
        </li>
      ))}
    </ul>
  );
}
