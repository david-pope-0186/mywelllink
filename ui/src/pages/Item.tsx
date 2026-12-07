// One library item: synopsis, key points, what to do, dates, provenance, related items.
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, track, type DeadlineRow, type PolicyFields, type Ref, type ResourceCard as RC, type Why } from "../api";
import { Explained } from "../components/Glossary";
import { ResourceCard } from "../components/ResourceCard";
import { Badge, Button, ErrorNote, ImpactBadge, SidePanel, Spinner, StatusBadge, WhyButton } from "../components/ui";
import { dueLabel, fmtDate, fmtDateTime, stateLabel } from "../format";

interface Detail extends RC {
  key_points: string[];
  impact_reason: string | null;
  roles: Ref[];
  facility_types: Ref[];
  policy: PolicyFields | null;
  deadlines: DeadlineRow[];
  provenance: {
    collected_at: string | null;
    collection_method: string | null;
    summary_by: string | null;
    summary_from: string | null;
    appeared_in_library_at: string | null;
    last_changed_at: string | null;
  };
  related: RC[];
  saved: boolean;
  why: Why;
}

export default function Item() {
  const { id = "" } = useParams();
  const [sp] = useSearchParams();
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [rated, setRated] = useState<"up" | "down" | null>(null);

  useEffect(() => {
    setD(null);
    setError(null);
    api
      .get<Detail>(`/api/resources/${encodeURIComponent(id)}`, {
        ref: sp.get("ref") ?? undefined,
        pos: sp.get("pos") ?? undefined,
        query_id: sp.get("query_id") ?? undefined,
      })
      .then((x) => {
        setD(x);
        setSaved(x.saved);
      })
      .catch(setError);
    // only refetch when the item changes, not when the tracking params do
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  if (error) return <ErrorNote error={error} />;
  if (!d) return <Spinner />;

  const toggleSave = async () => {
    if (saved) await api.del(`/api/me/saved/resource/${d.id}`);
    else await api.post("/api/me/saved", { object_type: "resource", object_id: d.id });
    setSaved(!saved);
  };
  const rate = async (rating: "up" | "down") => {
    await api.post("/api/me/feedback", { object_type: "resource", object_id: d.id, rating });
    setRated(rating);
  };
  const p = d.policy;
  const summaryBy = d.provenance.summary_by?.startsWith("claude")
    ? "AI-written summary (check the original before acting)"
    : d.provenance.summary_by?.startsWith("rules")
      ? "Publisher's own summary"
      : d.provenance.summary_by;

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <article>
        <nav aria-label="Breadcrumb" className="mb-4 text-sm">
          <Link to="/library" className="text-accent underline underline-offset-2">
            Library
          </Link>
          {d.type && <span className="text-ink-faint"> / {d.type.name}</span>}
        </nav>
        <div className="flex flex-wrap items-center gap-2">
          <ImpactBadge impact={d.impact} />
          {d.new_for_you && <Badge tone="new">New</Badge>}
          {d.type && <Badge>{d.type.name}</Badge>}
          <StatusBadge status={d.status} />
          {d.jurisdiction && <Badge>{stateLabel(d.jurisdiction)}</Badge>}
        </div>
        <h1 className="mt-3 text-3xl font-bold leading-tight tracking-tight">{d.title}</h1>
        <p className="mt-2 text-ink-soft">
          {[d.publisher, d.published_at && fmtDate(d.published_at), d.reading_time_min && `${d.reading_time_min} min read`].filter(Boolean).join(" · ")}
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          {d.url && (
            <a
              href={d.url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => track({ event_type: "resource_outbound_click", object_type: "resource", object_id: d.id, referrer_component: "related" })}
              className="inline-flex min-h-11 items-center rounded-lg bg-accent px-4 py-2 font-semibold text-accent-ink hover:brightness-110"
            >
              Read the original<span className="sr-only"> (opens in a new tab)</span>&nbsp;↗
            </a>
          )}
          <Button variant="secondary" onClick={toggleSave} aria-pressed={saved}>
            {saved ? "Saved ✓" : "Save"}
          </Button>
          <Link to={`/brief?ids=${d.id}`} className="inline-flex min-h-11 items-center rounded-lg border border-line bg-surface px-4 font-semibold hover:bg-panel">
            One-page brief
          </Link>
        </div>

        {d.synopsis && (
          <section className="mt-8">
            <h2 className="text-lg font-bold">Summary</h2>
            <p className="mt-2 text-lg leading-relaxed">
              <Explained text={d.synopsis} />
            </p>
            {summaryBy && <p className="mt-1 text-sm text-ink-faint">{summaryBy}</p>}
          </section>
        )}
        {d.key_points.length > 0 && (
          <section className="mt-6">
            <h2 className="text-lg font-bold">Key points</h2>
            <ul className="mt-2 list-disc space-y-1 pl-6">
              {d.key_points.map((k) => (
                <li key={k}>{k}</li>
              ))}
            </ul>
          </section>
        )}
        {d.what_to_do && (
          <section className="mt-6 rounded-xl bg-panel p-5">
            <h2 className="text-lg font-bold">What to do</h2>
            <p className="mt-1">
              <Explained text={d.what_to_do} />
            </p>
          </section>
        )}
        {d.impact_reason && (
          <p className="mt-4 text-ink-soft">
            <span className="font-semibold text-ink">Why {d.impact?.toLowerCase()} impact: </span>
            {d.impact_reason}
          </p>
        )}

        <div className="mt-6 flex flex-wrap items-center gap-4">
          <WhyButton why={d.why} />
          <span className="text-sm text-ink-soft">Was this useful?</span>
          {rated ? (
            <span className="text-sm">Thanks for the feedback.</span>
          ) : (
            <>
              <button type="button" onClick={() => rate("up")} className="rounded-lg border border-line px-3 py-1 text-sm hover:bg-panel">
                👍 <span className="sr-only">Useful</span>
              </button>
              <button type="button" onClick={() => rate("down")} className="rounded-lg border border-line px-3 py-1 text-sm hover:bg-panel">
                👎 <span className="sr-only">Not useful</span>
              </button>
            </>
          )}
        </div>

        {d.related.length > 0 && (
          <section className="mt-10">
            <h2 className="mb-4 text-xl font-bold">Related</h2>
            <div className="space-y-4">
              {d.related.map((r, i) => (
                <ResourceCard key={r.id} item={{ ...r, ref: "related" }} position={i + 1} compact />
              ))}
            </div>
          </section>
        )}
      </article>

      <div className="space-y-6">
        {(p?.comment_deadline || p?.effective_date || p?.compliance_date || d.deadlines.length > 0) && (
          <SidePanel title="Key dates">
            <dl className="space-y-3">
              {p?.comment_deadline && <DateRow label="Comments due" date={p.comment_deadline} />}
              {p?.effective_date && <DateRow label="Takes effect" date={p.effective_date} />}
              {p?.compliance_date && <DateRow label="Compliance by" date={p.compliance_date} />}
              {d.deadlines
                .filter((x) => !p || ![p.comment_deadline, p.effective_date, p.compliance_date].includes(x.due_date))
                .map((x) => (
                  <DateRow key={x.deadline_id} label={x.type ?? "Deadline"} date={x.due_date} />
                ))}
            </dl>
            {p && (
              <dl className="mt-4 space-y-1 border-t border-line pt-4 text-sm">
                {p.agency && <Meta label="Agency" value={p.agency} />}
                {p.docket_id && <Meta label="Docket" value={p.docket_id} />}
                {p.rule_stage && <Meta label="Stage" value={p.rule_stage.replace("_", " ")} />}
              </dl>
            )}
          </SidePanel>
        )}
        {p && !(p.comment_deadline || p.effective_date || p.compliance_date || d.deadlines.length) && (p.agency || p.docket_id) && (
          <SidePanel title="Rule details">
            <dl className="space-y-1 text-sm">
              {p.agency && <Meta label="Agency" value={p.agency} />}
              {p.docket_id && <Meta label="Docket" value={p.docket_id} />}
              {p.rule_stage && <Meta label="Stage" value={p.rule_stage.replace("_", " ")} />}
            </dl>
            <p className="mt-3 text-sm text-ink-soft">No dates announced yet.</p>
          </SidePanel>
        )}
        <SidePanel title="Who it's for">
          <dl className="space-y-2 text-sm">
            {d.topics.length > 0 && <Meta label="Topics" value={d.topics.map((t) => t.name).join(", ")} />}
            {d.roles.length > 0 && <Meta label="Roles" value={d.roles.map((t) => t.name).join(", ")} />}
            {d.facility_types.length > 0 && <Meta label="Facilities" value={d.facility_types.map((t) => t.name).join(", ")} />}
          </dl>
        </SidePanel>
        <SidePanel title="Where this came from">
          <dl className="space-y-1 text-sm">
            <Meta label="Source" value={d.source?.name ?? d.publisher ?? "—"} />
            {d.provenance.collected_at && <Meta label="Collected" value={fmtDateTime(d.provenance.collected_at)} />}
            {d.provenance.collection_method && <Meta label="How" value={d.provenance.collection_method.toUpperCase()} />}
            {d.provenance.last_changed_at && <Meta label="Source updated" value={fmtDateTime(d.provenance.last_changed_at)} />}
          </dl>
        </SidePanel>
      </div>
    </div>
  );
}

function DateRow({ label, date }: { label: string; date: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="capitalize text-ink-soft">{label}</dt>
      <dd className="text-right font-semibold">
        {fmtDate(date)} <span className="block text-sm font-normal text-ink-soft">{dueLabel(date)}</span>
      </dd>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-24 shrink-0 text-ink-soft">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
