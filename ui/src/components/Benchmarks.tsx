// "How do we compare?": a hospital's metrics against the peer quartiles (CMS cost reports, Care Compare).
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useApi } from "../data";
import { fmtDate } from "../format";
import { useSession } from "../session";
import { SelectField } from "./Field";
import { Badge, Button, ErrorNote, Spinner, cx } from "./ui";

interface Metric {
  id: string;
  name: string;
  unit: string;
  category: string;
  higher_is_better: boolean | null;
  description: string;
}
interface Options {
  groups: { id: string; name: string }[];
  bed_bands: string[];
  ownership: { id: string; name: string }[];
  regions: string[];
  metrics: Metric[];
  hospitals: number;
  built_at: string | null;
  period_financial: string | null;
  period_quality: string | null;
  min_cohort: number;
}
interface Row {
  metric: Metric;
  cohort: string;
  cohort_size: number;
  small_cohort: boolean;
  widened: boolean;
  p25: number;
  median: number;
  p75: number;
  period: string;
  source: string;
  value: number | null;
  percentile: number | null;
  verdict: string | null;
}
interface Compare {
  hospital: { ccn: string; name: string; city: string | null; state: string | null; beds: number | null; fiscal_year_end: string | null } | null;
  linked_from_organization: boolean;
  peer_group: { label: string; group: string; bed_band: string | null; ownership: string | null; region: string | null };
  metrics: Row[];
}
interface Found {
  ccn: string;
  name: string;
  city: string | null;
  state: string | null;
  beds: number | null;
  group: string;
}

export function fmtMetric(v: number | null | undefined, unit: string): string {
  if (v === null || v === undefined) return "—";
  if (unit === "%") return `${(v * 100).toFixed(1)}%`;
  if (unit === "$") return `$${Math.round(v).toLocaleString()}`;
  if (unit === "days") return `${Math.round(v)} days`;
  if (unit === "stars") return `${v.toFixed(v % 1 ? 1 : 0)} ★`;
  return v.toFixed(1);
}

const CATEGORY: Record<string, string> = { financial: "Finances", operations: "Operations and payer mix", workforce: "Workforce", quality: "Quality" };

export function Benchmarks() {
  const { me } = useSession();
  const opts = useApi<Options>("/api/benchmarks/options");
  const [peer, setPeer] = useState({ group: "acute", bed_band: "", ownership: "", region: "" });
  const [ccn, setCcn] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const params = ccn ? { ccn } : manual ? { ...peer, bed_band: peer.bed_band || undefined, ownership: peer.ownership || undefined, region: peer.region || undefined } : {};
  const cmp = useApi<Compare>(opts.data?.hospitals ? "/api/benchmarks/compare" : null, params);

  useEffect(() => {
    // first visit with no linked hospital: show a sensible peer group from the member's profile
    if (cmp.data && !cmp.data.hospital && !manual) setManual(true);
  }, [cmp.data, manual]);

  if (opts.error) return <ErrorNote error={opts.error} />;
  if (!opts.data) return <Spinner />;
  if (!opts.data.hospitals) return <p className="text-ink-soft">Peer benchmarks haven't been built yet. An administrator can build them with <code>python -m scripts.build_benchmarks</code>.</p>;
  const o = opts.data;
  const h = cmp.data?.hospital;
  const grouped = new Map<string, Row[]>();
  for (const r of cmp.data?.metrics ?? []) {
    const c = CATEGORY[r.metric.category] ?? r.metric.category;
    grouped.set(c, [...(grouped.get(c) ?? []), r]);
  }

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-line bg-surface p-5">
        {h ? (
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-ink-soft">{cmp.data?.linked_from_organization ? "Your hospital" : "Hospital shown"}</p>
              <p className="text-xl font-bold">{h.name}</p>
              <p className="text-sm text-ink-soft">
                {[h.city, h.state].filter(Boolean).join(", ")} · {h.beds ?? "?"} beds · CMS number {h.ccn} · cost report year ending {fmtDate(h.fiscal_year_end)}
              </p>
              <p className="mt-1 text-sm">Compared with: <b>{cmp.data?.peer_group.label}</b></p>
            </div>
            <Button variant="secondary" onClick={() => { setCcn(null); setManual(true); }}>Look at a peer group instead</Button>
          </div>
        ) : (
          <PeerPicker o={o} peer={peer} setPeer={(p) => { setPeer(p); setManual(true); }} />
        )}
        {!h && (
          <FindHospital onPick={(c) => { setCcn(c); setManual(false); }}
            note={me?.user.is_admin ? "To show your own hospital every time, link your organization to its CMS number in Admin console > Members." : "Ask an administrator to link your organization to its CMS record so your own figures appear here."} />
        )}
      </div>

      {cmp.error ? <ErrorNote error={cmp.error} onRetry={cmp.reload} /> : null}
      {cmp.loading && !cmp.data ? <Spinner label="Comparing" /> : null}
      {[...grouped.entries()].map(([cat, rows]) => (
        <section key={cat} aria-label={cat}>
          <h3 className="mb-2 text-lg font-bold">{cat}</h3>
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {rows.map((r) => <MetricRow key={r.metric.id} r={r} hasHospital={!!h} />)}
          </ul>
        </section>
      ))}
      <p className="text-sm text-ink-soft">
        {o.hospitals.toLocaleString()} hospitals with a full-year cost report. Finances: CMS Hospital Provider Cost Reports, {o.period_financial}. Quality: CMS Care Compare and HCAHPS, {o.period_quality}.
        Peer groups with fewer than {o.min_cohort} hospitals are widened automatically. Built {fmtDate(o.built_at)}.
      </p>
    </div>
  );
}

function MetricRow({ r, hasHospital }: { r: Row; hasHospital: boolean }) {
  const m = r.metric;
  const tone = r.verdict === "better than most peers" ? "good" : r.verdict === "worse than most peers" ? "new" : "neutral";
  return (
    <li className="grid gap-3 p-4 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_minmax(0,12rem)] md:items-center">
      <div>
        <p className="font-semibold" title={m.description}>{m.name}</p>
        <p className="text-xs text-ink-faint">{m.description}</p>
      </div>
      <QuartileBar r={r} />
      <div className="text-sm md:text-right">
        {hasHospital ? (
          <>
            <p className="text-lg font-bold">{fmtMetric(r.value, m.unit)}</p>
            {r.percentile !== null && <p className="text-ink-soft">{Math.round(r.percentile)}th percentile</p>}
            {r.verdict && <Badge tone={tone as "good" | "new" | "neutral"}>{r.verdict}</Badge>}
            {r.value === null && <p className="text-ink-soft">Not reported</p>}
          </>
        ) : (
          <p className="text-ink-soft">Median <b className="text-ink">{fmtMetric(r.median, m.unit)}</b></p>
        )}
        <p className="mt-1 text-xs text-ink-faint">
          {r.cohort_size} peers{r.widened ? ` (widened: ${r.cohort})` : ""}{r.small_cohort ? " · small group, read with care" : ""}
        </p>
      </div>
    </li>
  );
}

/** Middle half of the peers (25th-75th percentile) as a band, the median as a line, the hospital as a dot. */
function QuartileBar({ r }: { r: Row }) {
  const lo = Math.min(r.p25, r.value ?? r.p25);
  const hi = Math.max(r.p75, r.value ?? r.p75);
  const span = hi - lo || Math.abs(hi) || 1;
  const pad = span * 0.35;
  const min = lo - pad;
  const max = hi + pad;
  const x = (v: number) => `${((v - min) / (max - min)) * 100}%`;
  const u = r.metric.unit;
  return (
    <div>
      <div className="relative h-8" role="img"
        aria-label={`Peers: 25th percentile ${fmtMetric(r.p25, u)}, median ${fmtMetric(r.median, u)}, 75th percentile ${fmtMetric(r.p75, u)}${r.value !== null ? `; this hospital ${fmtMetric(r.value, u)}` : ""}`}>
        <div className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 bg-line" />
        <div className="absolute top-1/2 h-3 -translate-y-1/2 rounded bg-accent-soft ring-1 ring-accent/40" style={{ left: x(r.p25), width: `calc(${x(r.p75)} - ${x(r.p25)})` }} />
        <div className="absolute top-1/2 h-5 w-0.5 -translate-y-1/2 bg-accent" style={{ left: x(r.median) }} />
        {r.value !== null && (
          <div className="absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-ink shadow" style={{ left: x(r.value) }} />
        )}
      </div>
      <div className="flex justify-between text-xs text-ink-faint">
        <span>25th: {fmtMetric(r.p25, u)}</span>
        <span>median: {fmtMetric(r.median, u)}</span>
        <span>75th: {fmtMetric(r.p75, u)}</span>
      </div>
    </div>
  );
}

function PeerPicker({ o, peer, setPeer }: { o: Options; peer: { group: string; bed_band: string; ownership: string; region: string }; setPeer: (p: typeof peer) => void }) {
  const set = (k: keyof typeof peer) => (e: { target: { value: string } }) => setPeer({ ...peer, [k]: e.target.value });
  return (
    <div>
      <p className="mb-3 font-semibold">Choose a peer group</p>
      <div className="grid gap-3 sm:grid-cols-4">
        <SelectField label="Hospital type" options={o.groups} value={peer.group} onChange={set("group")} placeholder="Acute care" />
        <SelectField label="Beds" options={o.bed_bands.map((b) => ({ id: b, name: b }))} value={peer.bed_band} onChange={set("bed_band")} placeholder="Any size" />
        <SelectField label="Ownership" options={o.ownership} value={peer.ownership} onChange={set("ownership")} placeholder="Any ownership" />
        <SelectField label="Region" options={o.regions.map((r) => ({ id: r, name: r }))} value={peer.region} onChange={set("region")} placeholder="Nationwide" />
      </div>
    </div>
  );
}

function FindHospital({ onPick, note }: { onPick: (ccn: string) => void; note: string }) {
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const search = async () => {
    if (q.trim().length < 3) return;
    setFound(await api.get<Found[]>("/api/benchmarks/hospitals", { q, state: state || undefined }));
  };
  const empty = useMemo(() => found !== null && found.length === 0, [found]);
  return (
    <div className="mt-4 border-t border-line pt-4">
      <p className="font-semibold">Or look up a hospital</p>
      <form onSubmit={(e) => { e.preventDefault(); search(); }} className="mt-2 flex flex-wrap gap-2">
        <label htmlFor="hq" className="sr-only">Hospital name or CMS number</label>
        <input id="hq" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Hospital name or CMS number" className="min-h-11 min-w-0 flex-1 rounded-lg border border-line bg-surface px-3" />
        <label htmlFor="hs" className="sr-only">State</label>
        <input id="hs" value={state} onChange={(e) => setState(e.target.value.toUpperCase().slice(0, 2))} placeholder="State" className="min-h-11 w-20 rounded-lg border border-line bg-surface px-3" />
        <Button type="submit" variant="secondary">Find</Button>
      </form>
      {empty && <p className="mt-2 text-sm text-ink-soft">No hospital with a full-year cost report matches.</p>}
      {found && found.length > 0 && (
        <ul className="mt-2 max-h-60 overflow-auto rounded-lg border border-line">
          {found.map((f) => (
            <li key={f.ccn}>
              <button type="button" onClick={() => onPick(f.ccn)} className={cx("block w-full px-3 py-2 text-left hover:bg-panel")}>
                <b>{f.name}</b> <span className="text-sm text-ink-soft">{f.city}, {f.state} · {f.beds ?? "?"} beds · {f.group} · {f.ccn}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-sm text-ink-soft">{note}</p>
    </div>
  );
}
