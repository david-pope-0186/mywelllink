// Source Manager: health of every source, switch on/off, frequency, authority, check now, add.
import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { DataTable } from "../../components/DataTable";
import { SelectField, TextField } from "../../components/Field";
import { Badge, Button, ErrorNote, FilterChips, PageTitle, SidePanel, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDate, relative } from "../../format";
import { Notice } from "./Layout";

interface Src {
  source_id: string;
  name: string;
  homepage_url: string | null;
  feed_url: string | null;
  method: string | null;
  frequency: string | null;
  publisher_type: string | null;
  authority_score: number | null;
  active: boolean;
  check_status: string | null;
  check_detail: string | null;
  health: "ok" | "failing" | "stale" | "off";
  last_success_at: string | null;
  last_item_at: string | null;
  consecutive_failures: number;
  items_in_library: number;
  reads: number;
  topics_hint: string | null;
  notes: string | null;
}
const FREQ = ["hourly", "every_2_hours", "daily", "weekly", "monthly", "manual"];
const TYPES = ["gov", "accreditor", "association", "research", "trade", "vendor", "other"];
const HEALTH: Record<Src["health"], { label: string; tone: "good" | "accent" | "neutral" | "new" }> = {
  ok: { label: "Working", tone: "good" },
  failing: { label: "Failing", tone: "new" },
  stale: { label: "Quiet 30+ days", tone: "accent" },
  off: { label: "Off", tone: "neutral" },
};

export default function Sources() {
  const [sp] = useSearchParams();
  const { data, error, reload } = useApi<Src[]>("/api/admin/sources");
  const [health, setHealth] = useState<string[]>(sp.get("health") ? [sp.get("health")!] : []);
  const rows = useMemo(() => (data ?? []).filter((s) => !health.length || health.includes(s.health)), [data, health]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const s of data ?? []) c[s.health] = (c[s.health] ?? 0) + 1;
    return c;
  }, [data]);

  const columns = useMemo<ColumnDef<Src, unknown>[]>(
    () => [
      { id: "name", header: "Source", accessorFn: (s) => s.name, enableHiding: false, cell: ({ row }) => <span className="font-semibold">{row.original.name}</span> },
      { id: "health", header: "Health", accessorFn: (s) => s.health, cell: ({ row }) => <Badge tone={HEALTH[row.original.health].tone}>{HEALTH[row.original.health].label}</Badge> },
      { id: "method", header: "How", accessorFn: (s) => s.method ?? "" },
      { id: "frequency", header: "How often", accessorFn: (s) => s.frequency ?? "" },
      { id: "last_item", header: "Newest item", accessorFn: (s) => s.last_item_at ?? "", cell: ({ row }) => fmtDate(row.original.last_item_at) },
      { id: "items", header: "In library", accessorFn: (s) => s.items_in_library },
      { id: "reads", header: "Reads", accessorFn: (s) => s.reads },
      { id: "authority", header: "Authority", accessorFn: (s) => s.authority_score ?? 0 },
      { id: "failures", header: "Failed days", accessorFn: (s) => s.consecutive_failures },
    ],
    [],
  );

  return (
    <div>
      <PageTitle title="Sources" subtitle="Every website, feed and API the daily update reads." />
      <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-4">
          <FilterChips
            label="Health"
            chips={(["ok", "failing", "stale", "off"] as const).map((h) => ({ id: h, label: HEALTH[h].label, count: counts[h] ?? 0 }))}
            selected={health}
            onToggle={(id) => setHealth((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
          />
          {error ? <ErrorNote error={error} onRetry={reload} /> : null}
          {!data && !error ? <Spinner /> : null}
          {data && (
            <DataTable
              data={rows}
              columns={columns}
              caption="Sources"
              initialSort={[{ id: "name", desc: false }]}
              initialHidden={["authority", "failures"]}
              pageSizes={[25, 50, 200]}
              renderExpanded={(s) => <SourceDetail s={s} onSaved={reload} />}
            />
          )}
        </div>
        <AddSource onAdded={reload} />
      </div>
    </div>
  );
}

function SourceDetail({ s, onSaved }: { s: Src; onSaved: () => void }) {
  const [freq, setFreq] = useState(s.frequency ?? "daily");
  const [auth, setAuth] = useState(String(s.authority_score ?? 3));
  const [feed, setFeed] = useState(s.feed_url ?? "");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<string>) => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      setMsg(await fn());
      onSaved();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="max-w-3xl space-y-4">
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        <div><dt className="inline font-semibold">Home page: </dt><dd className="inline break-all">{s.homepage_url ? <a href={s.homepage_url} target="_blank" rel="noopener noreferrer" className="text-accent underline">{s.homepage_url}</a> : "—"}</dd></div>
        <div><dt className="inline font-semibold">Last success: </dt><dd className="inline">{s.last_success_at ? relative(s.last_success_at) : "never"}</dd></div>
        <div className="sm:col-span-2"><dt className="inline font-semibold">Last check: </dt><dd className="inline">{s.check_status} — {s.check_detail}</dd></div>
        {s.notes && <div className="sm:col-span-2"><dt className="inline font-semibold">Notes: </dt><dd className="inline">{s.notes}</dd></div>}
      </dl>
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField label="How often" options={FREQ.map((x) => ({ id: x, name: x.replace(/_/g, " ") }))} value={freq} onChange={(e) => setFreq(e.target.value)} />
        <SelectField label="Authority (1-5)" options={["1", "2", "3", "4", "5"].map((x) => ({ id: x, name: x }))} value={auth} onChange={(e) => setAuth(e.target.value)} />
        <TextField label="Feed URL" value={feed} onChange={(e) => setFeed(e.target.value)} />
      </div>
      {err ? <ErrorNote error={err} /> : null}
      {msg && <Notice>{msg}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => run(async () => {
          await api.put(`/api/admin/sources/${s.source_id}`, { frequency: freq, authority_score: Number(auth), feed_url: feed || null });
          return "Saved.";
        })}>Save</Button>
        <Button variant="secondary" disabled={busy} onClick={() => run(async () => {
          const r = await api.post<{ status: string; method: string; detail: string }>(`/api/admin/sources/${s.source_id}/check`);
          return `Check: ${r.status} (${r.method}). ${r.detail}`;
        })}>{busy ? "Working…" : "Check now"}</Button>
        <Button variant="secondary" disabled={busy} onClick={() => run(async () => {
          await api.put(`/api/admin/sources/${s.source_id}`, { active: s.health === "off" });
          return s.health === "off" ? "Switched on. It will be collected in the next daily update." : "Switched off. It stays in the list for provenance.";
        })}>{s.health === "off" ? "Switch on" : "Switch off"}</Button>
      </div>
    </div>
  );
}

function AddSource({ onAdded }: { onAdded: () => void }) {
  const [f, setF] = useState({ name: "", homepage_url: "", feed_url: "", publisher_type: "association", authority_score: "3", frequency: "daily", topics_hint: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      const r = await api.post<{ source_id: string }>("/api/admin/sources", { ...f, feed_url: f.feed_url || null, authority_score: Number(f.authority_score), topics_hint: f.topics_hint || null });
      setMsg(`Added as ${r.source_id}. Open it in the table and use Check now to confirm how it can be read.`);
      setF({ ...f, name: "", homepage_url: "", feed_url: "" });
      onAdded();
    } catch (e2) {
      setErr(e2);
    }
  };
  return (
    <SidePanel title="Add a source">
      <form onSubmit={submit} className="space-y-3">
        <TextField label="Name" value={f.name} onChange={set("name")} required />
        <TextField label="Home page" type="url" placeholder="https://" value={f.homepage_url} onChange={set("homepage_url")} required />
        <TextField label="Feed URL (if known)" type="url" value={f.feed_url} onChange={set("feed_url")} />
        <SelectField label="Kind" options={TYPES.map((x) => ({ id: x, name: x }))} value={f.publisher_type} onChange={set("publisher_type")} />
        <SelectField label="Authority (1-5)" options={["1", "2", "3", "4", "5"].map((x) => ({ id: x, name: x }))} value={f.authority_score} onChange={set("authority_score")} />
        <SelectField label="How often" options={FREQ.map((x) => ({ id: x, name: x.replace(/_/g, " ") }))} value={f.frequency} onChange={set("frequency")} />
        <TextField label="Topic IDs (e.g. T01;T08)" value={f.topics_hint} onChange={set("topics_hint")} />
        {err ? <ErrorNote error={err} /> : null}
        {msg && <Notice>{msg}</Notice>}
        <Button type="submit" className="w-full">Add source</Button>
        <p className="text-sm text-ink-soft">It's also added to config/sources_seed.csv, the master list.</p>
      </form>
    </SidePanel>
  );
}
