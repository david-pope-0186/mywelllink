// Review queue: items the pipeline flagged (High impact, low confidence, saved from research...).
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type ResourceCard as RC } from "../../api";
import { ResourceCard } from "../../components/ResourceCard";
import { Button, Empty, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { Notice } from "./Layout";

type Item = RC & { why_flagged: string[]; impact_reason: string | null; is_active: boolean };

export default function Review() {
  const { data, error, loading, reload, setData } = useApi<{ total: number; items: Item[] }>("/api/admin/review");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const act = async (ids: string[], action: "approve" | "reject") => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      if (ids.length === 1) await api.post(`/api/admin/resources/${ids[0]}/review`, { action });
      else await api.post("/api/admin/review/bulk", { ids, action });
      setData((d) => (d ? { total: d.total - ids.length, items: d.items.filter((x) => !ids.includes(x.id)) } : d));
      setPicked((p) => p.filter((x) => !ids.includes(x)));
      if (ids.length > 1) setMsg(`${ids.length} items ${action === "approve" ? "approved" : "hidden"}.`);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const all = data?.items.map((x) => x.id) ?? [];

  return (
    <div>
      <PageTitle
        title="Review queue"
        subtitle={data ? `${data.total} item(s) waiting. Members already see them; reviewing confirms the summary, impact and tags.` : undefined}
      >
        <Button variant="secondary" onClick={reload} disabled={loading}>Refresh</Button>
      </PageTitle>
      {data && data.items.length > 0 && (
        <div className="sticky top-0 z-10 mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface p-3">
          <label className="flex items-center gap-2 font-semibold">
            <input type="checkbox" className="h-5 w-5" checked={picked.length === all.length && all.length > 0}
              onChange={(e) => setPicked(e.target.checked ? all : [])} />
            Select all shown
          </label>
          <Button onClick={() => act(picked, "approve")} disabled={busy || !picked.length}>Approve {picked.length || ""} selected</Button>
          <Button variant="secondary" onClick={() => act(picked, "reject")} disabled={busy || !picked.length}>Hide selected</Button>
          {busy && <span className="text-sm text-ink-soft">Saving…</span>}
        </div>
      )}
      {msg && <div className="mb-4"><Notice>{msg}</Notice></div>}
      {err ? <div className="mb-4"><ErrorNote error={err} /></div> : null}
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data && <Spinner />}
      {data && data.items.length === 0 && <Empty>Nothing waiting for review.</Empty>}
      <ul className="space-y-4">
        {data?.items.map((it) => (
          <li key={it.id} className="rounded-xl border border-line bg-panel p-2">
            <label className="flex items-center gap-2 px-3 py-2 text-sm font-semibold text-medium-ink">
              <input type="checkbox" className="h-5 w-5" checked={picked.includes(it.id)}
                onChange={() => setPicked((p) => (p.includes(it.id) ? p.filter((x) => x !== it.id) : [...p, it.id]))}
                aria-label={`Select ${it.title}`} />
              Why it's here: {it.why_flagged.join(" · ")}
            </label>
            <ResourceCard item={it} compact />
            {it.impact_reason && <p className="px-3 pt-2 text-sm text-ink-soft"><b>Impact reason:</b> {it.impact_reason}</p>}
            <div className="flex flex-wrap gap-2 p-3">
              <Button onClick={() => act([it.id], "approve")} disabled={busy}>Looks right</Button>
              <Link to={`/admin/item/${it.id}`} className="inline-flex min-h-11 items-center rounded-lg border border-line bg-surface px-4 font-semibold hover:bg-panel">
                Edit
              </Link>
              <Button variant="secondary" onClick={() => act([it.id], "reject")} disabled={busy} className="text-high-ink">
                Hide from members
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
