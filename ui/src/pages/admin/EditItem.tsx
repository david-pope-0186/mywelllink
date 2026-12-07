// Content editor: fix the summary, impact, "What to do", tags; feature or hide an item.
import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api";
import { TextField } from "../../components/Field";
import { Button, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { useApi, useTaxonomy } from "../../data";
import { Notice } from "./Layout";

interface Editable {
  resource_id: string;
  url: string | null;
  title: string;
  synopsis: string | null;
  key_points: string | null;
  what_to_do: string | null;
  impact: string | null;
  impact_reason: string | null;
  status: string | null;
  jurisdiction: string | null;
  featured: boolean | null;
  is_active: boolean | null;
  topic_ids: string[];
  role_ids: string[];
  facility_type_ids: string[];
  review_status: string | null;
  why_flagged: string[];
  synopsis_model: string | null;
  source: string | null;
}

const area = "mt-1 block w-full rounded-lg border border-line bg-surface p-3";

export default function EditItem() {
  const { id = "" } = useParams();
  const tax = useTaxonomy();
  const { data, error, reload } = useApi<Editable>(`/api/admin/resources/${encodeURIComponent(id)}`);
  const [f, setF] = useState<Editable | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setF(data), [data]);

  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!f || !tax) return <Spinner />;
  const set = <K extends keyof Editable>(k: K, v: Editable[K]) => setF({ ...f, [k]: v });
  const flip = (k: "topic_ids" | "role_ids" | "facility_type_ids", v: string) =>
    set(k, f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v]);
  const words = (f.synopsis ?? "").trim().split(/\s+/).filter(Boolean).length;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const body = {
        title: f.title, synopsis: f.synopsis || null, key_points: f.key_points || null, what_to_do: f.what_to_do || null,
        impact: f.impact || null, impact_reason: f.impact_reason || null, status: f.status || null,
        jurisdiction: f.jurisdiction || null, featured: !!f.featured, is_active: f.is_active !== false,
        topic_ids: f.topic_ids, role_ids: f.role_ids, facility_type_ids: f.facility_type_ids,
      };
      const r = await api.put<{ changed: string[] }>(`/api/admin/resources/${id}`, body);
      setMsg(r.changed.length ? `Saved: ${r.changed.join(", ")}. Members see it now.` : "Nothing changed; marked as reviewed.");
      reload();
    } catch (e2) {
      setErr(e2);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageTitle title="Edit item" subtitle={<>{f.resource_id} · {f.source} · summary by {f.synopsis_model ?? "?"} · review: {f.review_status ?? "none"}</>}>
        <Link to={`/item/${f.resource_id}`} className="font-semibold text-accent hover:underline">See it as members do</Link>
      </PageTitle>
      {f.why_flagged.length > 0 && f.review_status === "pending" && <div className="mb-4"><Notice kind="warn">Flagged: {f.why_flagged.join(" · ")}</Notice></div>}
      <form onSubmit={save} className="space-y-6 rounded-xl border border-line bg-surface p-6">
        {err ? <ErrorNote error={err} /> : null}
        <TextField label="Title" value={f.title} onChange={(e) => set("title", e.target.value)} required />
        {f.url && <p className="-mt-4 text-sm"><a href={f.url} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open the original ↗</a></p>}
        <div>
          <label htmlFor="syn" className="font-semibold">Summary</label>
          <textarea id="syn" rows={4} className={area} value={f.synopsis ?? ""} onChange={(e) => set("synopsis", e.target.value)} aria-describedby="syn-h" />
          <p id="syn-h" className={words > 60 ? "text-sm font-semibold text-high-ink" : "text-sm text-ink-soft"}>{words} words (aim for 60 or fewer, in our own words)</p>
        </div>
        <div>
          <label htmlFor="kp" className="font-semibold">Key points (one per line, up to 3)</label>
          <textarea id="kp" rows={3} className={area} value={f.key_points ?? ""} onChange={(e) => set("key_points", e.target.value)} />
        </div>
        <TextField label="What to do" value={f.what_to_do ?? ""} onChange={(e) => set("what_to_do", e.target.value)} />
        <div className="grid gap-4 sm:grid-cols-3">
          <Select label="Impact" value={f.impact} options={tax.impact} onChange={(v) => set("impact", v)} />
          <Select label="Policy status" value={f.status} options={tax.policy_status} onChange={(v) => set("status", v)} />
          <Select label="Where it applies" value={f.jurisdiction} options={tax.jurisdictions} onChange={(v) => set("jurisdiction", v)} />
        </div>
        <TextField label="Why that impact" value={f.impact_reason ?? ""} onChange={(e) => set("impact_reason", e.target.value)} />
        <div className="flex flex-wrap gap-6">
          <label className="flex items-center gap-2 font-semibold"><input type="checkbox" className="h-5 w-5" checked={!!f.featured} onChange={(e) => set("featured", e.target.checked)} /> Featured</label>
          <label className="flex items-center gap-2 font-semibold"><input type="checkbox" className="h-5 w-5" checked={f.is_active !== false} onChange={(e) => set("is_active", e.target.checked)} /> Visible to members</label>
        </div>
        <fieldset>
          <legend className="font-semibold">Topics</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {tax.topics.map((t) => (
              <div key={t.id} className="rounded-lg border border-line p-2">
                <Check label={t.name} on={f.topic_ids.includes(t.id)} onChange={() => flip("topic_ids", t.id)} bold />
                <div className="pl-5">
                  {t.children.map((c) => (
                    <Check key={c.id} label={c.name} on={f.topic_ids.includes(c.id)} onChange={() => flip("topic_ids", c.id)} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="font-semibold">Roles it matters to</legend>
          <div className="mt-2 flex flex-wrap gap-x-5">
            {tax.roles.map((r) => <Check key={r.id} label={r.name} on={f.role_ids.includes(r.id)} onChange={() => flip("role_ids", r.id)} />)}
          </div>
        </fieldset>
        <fieldset>
          <legend className="font-semibold">Facility types it affects</legend>
          <div className="mt-2 flex flex-wrap gap-x-5">
            {tax.facility_types.map((r) => <Check key={r.id} label={r.name} on={f.facility_type_ids.includes(r.id)} onChange={() => flip("facility_type_ids", r.id)} />)}
          </div>
        </fieldset>
        {msg && <Notice>{msg}</Notice>}
        <Button type="submit" disabled={busy}>{busy ? "Saving…" : "Save and mark reviewed"}</Button>
      </form>
    </div>
  );
}

function Select({ label, value, options, onChange }: { label: string; value: string | null; options: string[]; onChange: (v: string | null) => void }) {
  const id = `sel-${label.replace(/\W/g, "")}`;
  return (
    <div>
      <label htmlFor={id} className="font-semibold">{label}</label>
      <select id={id} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)} className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3">
        <option value="">—</option>
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </div>
  );
}

function Check({ label, on, onChange, bold }: { label: string; on: boolean; onChange: () => void; bold?: boolean }) {
  return (
    <label className={`flex min-h-8 items-center gap-2 text-sm ${bold ? "font-semibold" : ""}`}>
      <input type="checkbox" className="h-5 w-5 shrink-0" checked={on} onChange={onChange} />
      {label}
    </label>
  );
}
