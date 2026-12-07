// Custom analysis requests from the Reports page: assign, track, deliver.
import { useState } from "react";
import { api } from "../../api";
import { SelectField, TextField } from "../../components/Field";
import { Badge, Button, Empty, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDate } from "../../format";
import { Notice } from "./Layout";

interface Req {
  request_id: string;
  question: string;
  category: string | null;
  status: string;
  assigned_to: string | null;
  deliverable_url: string | null;
  requested_by: string | null;
  email: string | null;
  organization: string | null;
  created_at: string;
  delivered_at: string | null;
}
const STATUSES = ["Received", "In review", "In progress", "Delivered", "Closed"];

export default function Requests() {
  const { data, error, reload } = useApi<Req[]>("/api/admin/analysis-requests");
  return (
    <div>
      <PageTitle title="Analysis requests" subtitle="Custom questions members sent from Reports & Benchmarks. Marking one Delivered notifies the member." />
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data && !error && <Spinner />}
      {data && data.length === 0 && <Empty>No requests yet.</Empty>}
      <ul className="space-y-3">{data?.map((r) => <RequestRow key={r.request_id} r={r} onSaved={reload} />)}</ul>
    </div>
  );
}

function RequestRow({ r, onSaved }: { r: Req; onSaved: () => void }) {
  const [status, setStatus] = useState(r.status);
  const [who, setWho] = useState(r.assigned_to ?? "");
  const [url, setUrl] = useState(r.deliverable_url ?? "");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const save = async () => {
    setErr(null);
    try {
      await api.put(`/api/admin/analysis-requests/${r.request_id}`, { status, assigned_to: who || null, deliverable_url: url || null });
      setMsg(status === "Delivered" && r.status !== "Delivered" ? "Saved; the member has been notified." : "Saved.");
      onSaved();
    } catch (e) {
      setErr(e);
    }
  };
  return (
    <li className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-semibold">{r.question}</p>
          <p className="text-sm text-ink-soft">
            {r.request_id} · {r.requested_by ?? "?"}{r.organization ? `, ${r.organization}` : ""} · {r.email} · {fmtDate(r.created_at)} · {r.category ?? "general"}
          </p>
        </div>
        <Badge tone={r.status === "Delivered" ? "good" : "accent"}>{r.status}</Badge>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-4 sm:items-end">
        <SelectField label="Status" options={STATUSES.map((s) => ({ id: s, name: s }))} value={status} onChange={(e) => setStatus(e.target.value)} />
        <TextField label="Assigned to" value={who} onChange={(e) => setWho(e.target.value)} />
        <TextField label="Link to the answer" type="url" value={url} onChange={(e) => setUrl(e.target.value)} />
        <Button onClick={save}>Save</Button>
      </div>
      {err ? <div className="mt-2"><ErrorNote error={err} /></div> : null}
      {msg && <div className="mt-2"><Notice>{msg}</Notice></div>}
    </li>
  );
}
