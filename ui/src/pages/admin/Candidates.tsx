// New sites found by the daily web search and by members' research, waiting for approval.
import { useState } from "react";
import { api } from "../../api";
import { SelectField, TextField } from "../../components/Field";
import { Badge, Button, Empty, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDate } from "../../format";
import { Notice } from "./Layout";

interface Cand {
  candidate_id: string;
  url: string;
  name: string | null;
  times_seen: number;
  authority_guess: number | null;
  found_by: string | null;
  suggested_topics: { id: string; name: string }[];
  first_seen: string | null;
}
const TYPES = ["gov", "accreditor", "association", "research", "trade", "vendor", "other"];

export default function Candidates() {
  const { data, error, reload, setData } = useApi<Cand[]>("/api/admin/candidates");
  return (
    <div>
      <PageTitle title="New sites" subtitle="Sites that keep turning up in web searches and research answers. Approve the trustworthy ones to collect them every day." />
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data && !error && <Spinner />}
      {data && data.length === 0 && <Empty>No new sites waiting.</Empty>}
      <ul className="space-y-3">
        {data?.map((c) => (
          <CandidateRow key={c.candidate_id} c={c} onDone={() => setData((d) => (d ? d.filter((x) => x.candidate_id !== c.candidate_id) : d))} />
        ))}
      </ul>
    </div>
  );
}

function CandidateRow({ c, onDone }: { c: Cand; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(c.name ?? "");
  const [type, setType] = useState(c.url.includes(".gov") ? "gov" : "association");
  const [auth, setAuth] = useState(String(c.authority_guess ?? 3));
  const [err, setErr] = useState<unknown>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const decide = async (action: "approve" | "reject") => {
    setErr(null);
    try {
      await api.post(`/api/admin/candidates/${c.candidate_id}`, { action, name, publisher_type: type, authority_score: Number(auth), frequency: "daily" });
      setMsg(action === "approve" ? "Added to Sources." : "Rejected; it won't be suggested again.");
      setTimeout(onDone, 1200);
    } catch (e) {
      setErr(e);
    }
  };
  return (
    <li className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-3">
        <a href={c.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent hover:underline">{c.name || c.url}</a>
        <span className="text-sm text-ink-faint">{c.url}</span>
        <Badge tone="accent">Seen {c.times_seen}×</Badge>
        {c.suggested_topics.map((t) => <Badge key={t.id}>{t.name}</Badge>)}
        <span className="text-sm text-ink-faint">first seen {fmtDate(c.first_seen)}</span>
      </div>
      {msg ? <div className="mt-3"><Notice>{msg}</Notice></div> : (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? "Cancel" : "Approve…"}</Button>
          <Button variant="secondary" onClick={() => decide("reject")}>Reject</Button>
        </div>
      )}
      {open && !msg && (
        <div className="mt-4 grid gap-3 sm:grid-cols-4 sm:items-end">
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <SelectField label="Kind" options={TYPES.map((x) => ({ id: x, name: x }))} value={type} onChange={(e) => setType(e.target.value)} />
          <SelectField label="Authority (1-5)" options={["1", "2", "3", "4", "5"].map((x) => ({ id: x, name: x }))} value={auth} onChange={(e) => setAuth(e.target.value)} />
          <Button onClick={() => decide("approve")} disabled={!name.trim()}>Add to sources</Button>
        </div>
      )}
      {err ? <div className="mt-3"><ErrorNote error={err} /></div> : null}
    </li>
  );
}
