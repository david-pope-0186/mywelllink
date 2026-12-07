// Analytics from the activity database (PLAN 10).
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, PageTitle, Section, Spinner, StatStrip, StatTile } from "../../components/ui";
import { useApi } from "../../data";
import { toDate } from "../../format";

interface Analytics {
  days: number;
  activity: {
    daily: { date: string; active_users: number }[];
    weekly_active_users: number;
    logins: number;
    failed_logins: number;
    visits: number;
    avg_visit_minutes: number;
    returning_user_rate: number;
    members_with_tracking: number;
  };
  reading: {
    opens: number;
    read_completion_rate: number;
    top_items: { id: string; title: string; opens: number }[];
    topics_by_role: Record<string, [string, number][]>;
    topics_by_facility: Record<string, [string, number][]>;
    entry_points: [string, number][];
    briefing_click_through: number;
  };
  searching: {
    searches: number;
    top_queries: [string, number][];
    zero_result_queries: [string, number][];
    zero_result_rate: number;
    escalation_rate: number;
    research_questions: number;
    research_cost: number;
    research_cost_per_user: number;
  };
  sources: { reads_by_source: { name: string; reads: number }[] };
}
const pct = (x: number) => `${Math.round(x * 100)}%`;

export default function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const { data, error, reload } = useApi<Analytics>("/api/admin/analytics", { days });
  return (
    <div>
      <PageTitle title="Analytics" subtitle="Who uses the hub, what they read and search for. Clicks and reads count only for members who agreed to tracking.">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 font-semibold">
            Period
            <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="min-h-11 rounded-lg border border-line bg-surface px-2">
              {[7, 30, 90, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
            </select>
          </label>
          <a href={`/api/admin/analytics.xlsx?days=${days}`} className="inline-flex min-h-11 items-center rounded-lg border border-line bg-surface px-4 font-semibold hover:bg-panel">Download Excel</a>
        </div>
      </PageTitle>
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data ? <Spinner /> : (
        <>
          <StatStrip>
            <StatTile value={data.activity.weekly_active_users} label="Active members, last 7 days" />
            <StatTile value={data.activity.visits} label={`Visits (avg ${data.activity.avg_visit_minutes} min)`} />
            <StatTile value={pct(data.activity.returning_user_rate)} label="Came back more than once" />
            <StatTile value={pct(data.reading.briefing_click_through)} label="Briefing click-through" />
            <StatTile value={pct(data.searching.zero_result_rate)} label="Searches with no results" />
          </StatStrip>
          <p className="mt-2 text-sm text-ink-soft">{data.activity.members_with_tracking} member(s) have activity tracking on. {data.activity.failed_logins} failed sign-in(s) in the period.</p>

          <Section title="Active members per day">
            <DailyBars daily={data.activity.daily} />
          </Section>

          <div className="grid gap-x-8 lg:grid-cols-2">
            <Section title="Most read items">
              <Ranked rows={data.reading.top_items.map((x) => [<Link key={x.id} to={`/item/${x.id}`} className="hover:text-accent hover:underline">{x.title}</Link>, x.opens])} empty="No reads yet." />
            </Section>
            <Section title="Content gaps: searches with no results">
              <Ranked rows={data.searching.zero_result_queries.map(([q, n]) => [q, n])} empty="None. Every search found something." />
              <p className="mt-2 text-sm text-ink-soft">Add sources that cover these, or approve suggested sites.</p>
            </Section>
            <Section title="Top searches">
              <Ranked rows={data.searching.top_queries.map(([q, n]) => [q, n])} empty="No searches yet." />
              <p className="mt-2 text-sm text-ink-soft">
                {data.searching.searches} searches; {pct(data.searching.escalation_rate)} went on to the research assistant ({data.searching.research_questions} questions, ${data.searching.research_cost.toFixed(2)}, ${data.searching.research_cost_per_user.toFixed(2)} per asking member).
              </p>
            </Section>
            <Section title="Where reads start">
              <Ranked rows={data.reading.entry_points.map(([k, n]) => [k.replace("_", " "), n])} empty="No reads yet." />
              <p className="mt-2 text-sm text-ink-soft">{data.reading.opens} items opened; {pct(data.reading.read_completion_rate)} read to the end.</p>
            </Section>
            <Section title="Topics read, by role">
              <Grouped groups={data.reading.topics_by_role} />
            </Section>
            <Section title="Topics read, by facility type">
              <Grouped groups={data.reading.topics_by_facility} />
            </Section>
            <Section title="Reads by source">
              <Ranked rows={data.sources.reads_by_source.map((x) => [x.name, x.reads])} empty="No reads yet." />
              <p className="mt-2 text-sm text-ink-soft">Use with <Link to="/admin/sources" className="text-accent underline">Sources</Link> to decide what to keep.</p>
            </Section>
          </div>
        </>
      )}
    </div>
  );
}

function DailyBars({ daily }: { daily: { date: string; active_users: number }[] }) {
  const max = Math.max(1, ...daily.map((d) => d.active_users));
  if (!daily.some((d) => d.active_users)) return <Empty>No visits in this period yet.</Empty>;
  return (
    <figure>
      <div className="flex h-40 items-end gap-px rounded-xl border border-line bg-surface p-3" role="img" aria-label={`Daily active members, highest ${max}`}>
        {daily.map((d) => (
          <div key={d.date} className="flex-1 rounded-t bg-accent" style={{ height: `${(d.active_users / max) * 100}%`, minHeight: d.active_users ? 2 : 0 }}
            title={`${toDate(d.date)?.toLocaleDateString("en-US", { month: "short", day: "numeric" })}: ${d.active_users}`} />
        ))}
      </div>
      <figcaption className="mt-1 flex justify-between text-sm text-ink-faint">
        <span>{toDate(daily[0]?.date)?.toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span>
        <span>highest: {max}</span>
        <span>{toDate(daily[daily.length - 1]?.date)?.toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span>
      </figcaption>
    </figure>
  );
}

function Ranked({ rows, empty }: { rows: [ReactNode, number][]; empty: string }) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  const max = Math.max(...rows.map((r) => r[1]));
  return (
    <ol className="space-y-2">
      {rows.map(([label, n], i) => (
        <li key={i} className="text-sm">
          <div className="flex justify-between gap-3"><span className="min-w-0">{label}</span><span className="font-semibold tabular-nums">{n}</span></div>
          <div className="mt-1 h-1.5 rounded bg-panel"><div className="h-1.5 rounded bg-accent" style={{ width: `${(n / max) * 100}%` }} /></div>
        </li>
      ))}
    </ol>
  );
}

function Grouped({ groups }: { groups: Record<string, [string, number][]> }) {
  const entries = Object.entries(groups);
  if (!entries.length) return <Empty>No reads yet.</Empty>;
  return (
    <div className="space-y-4">
      {entries.map(([g, rows]) => (
        <div key={g}>
          <p className="font-semibold">{g}</p>
          <p className="text-sm text-ink-soft">{rows.map(([t, n]) => `${t} (${n})`).join(" · ")}</p>
        </div>
      ))}
    </div>
  );
}
