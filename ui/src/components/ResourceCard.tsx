import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Explained } from "./Glossary";
import { track, type ResourceCard as RC } from "../api";
import { dueLabel, fmtDate, stateLabel } from "../format";
import { Badge, cx, ImpactBadge, StatusBadge, WhyButton } from "./ui";

/** One library item: title, badges, synopsis, What to do, source, why. */
export function ResourceCard({ item, position, compact = false, headingLevel = 3, queryId, actions }: { item: RC; position?: number; compact?: boolean; headingLevel?: 2 | 3 | 4; queryId?: string | null; actions?: ReactNode }) {
  const H = `h${headingLevel}` as "h3";
  const params = new URLSearchParams();
  if (item.ref) params.set("ref", item.ref);
  if (position !== undefined) params.set("pos", String(position));
  if (queryId) params.set("query_id", queryId);
  const href = `/item/${item.id}${params.toString() ? `?${params}` : ""}`;
  const deadline = item.next_deadline ?? item.policy?.comment_deadline;

  return (
    <article className={cx("rounded-xl border border-line bg-surface", compact ? "p-4" : "p-5")}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <ImpactBadge impact={item.impact} />
        {item.new_for_you && <Badge tone="new">New</Badge>}
        {item.featured && <Badge tone="accent">Featured</Badge>}
        {item.type && <Badge>{item.type.name}</Badge>}
        <StatusBadge status={item.status} />
        {item.jurisdiction && item.jurisdiction !== "US-Federal" && <Badge>{stateLabel(item.jurisdiction)}</Badge>}
      </div>
      <H className={cx("font-bold leading-snug", compact ? "text-base" : "text-lg")}>
        <Link to={href} className="hover:text-accent hover:underline">
          {item.title}
        </Link>
      </H>
      {!compact && item.synopsis && (
        <p className="mt-2 text-ink-soft">
          <Explained text={item.synopsis} />
        </p>
      )}
      {item.what_to_do && (
        <p className={cx("mt-3 rounded-lg bg-panel px-3 py-2", compact && "text-sm")}>
          <span className="font-semibold">What to do: </span>
          <Explained text={item.what_to_do} />
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-faint">
        {item.publisher && <span>{item.publisher}</span>}
        {item.published_at && <span>{fmtDate(item.published_at)}</span>}
        {deadline && (
          <span className="font-semibold text-ink">
            Deadline {fmtDate(deadline)} ({dueLabel(deadline)})
          </span>
        )}
        {item.also_reported_by > 0 && <span>Also reported by {item.also_reported_by} other source{item.also_reported_by > 1 ? "s" : ""}</span>}
        {item.url && (
          <a
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent hover:underline"
            onClick={() => track({ event_type: "resource_outbound_click", object_type: "resource", object_id: item.id, referrer_component: item.ref })}
          >
            Read the original<span className="sr-only"> (opens in a new tab)</span> ↗
          </a>
        )}
        <WhyButton why={item.why} />
        {actions}
      </div>
    </article>
  );
}
