// Find any library item (hidden ones too) to edit it.
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ResourceCard as RC } from "../../api";
import { Badge, Empty, ErrorNote, ImpactBadge, PageTitle, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDate } from "../../format";

type Row = RC & { is_active: boolean; review_status: string | null };

export default function FindItems() {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const { data, error, loading } = useApi<Row[]>("/api/admin/resources", { q: term, limit: 100 });
  return (
    <div>
      <PageTitle title="Edit items" subtitle="Find any item, hidden ones included, to fix its summary, impact or tags." />
      <form onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }} className="mb-6 flex max-w-xl gap-2" role="search">
        <label htmlFor="find" className="sr-only">Title words or item ID</label>
        <input id="find" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title words or RES-000123" className="min-h-11 min-w-0 flex-1 rounded-lg border border-line bg-surface px-3" />
        <button type="submit" className="min-h-11 rounded-lg bg-accent px-4 font-semibold text-accent-ink">Find</button>
      </form>
      {error ? <ErrorNote error={error} /> : null}
      {loading && !data && <Spinner />}
      {data && data.length === 0 && <Empty>No items match.</Empty>}
      <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
        {data?.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 p-3">
            <span className="w-28 shrink-0 font-mono text-sm text-ink-faint">{r.id}</span>
            <Link to={`/admin/item/${r.id}`} className="min-w-0 flex-1 font-semibold hover:text-accent hover:underline">{r.title}</Link>
            <ImpactBadge impact={r.impact} />
            {!r.is_active && <Badge>Hidden</Badge>}
            {r.review_status === "pending" && <Badge tone="accent">To review</Badge>}
            <span className="text-sm text-ink-faint">{fmtDate(r.published_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
