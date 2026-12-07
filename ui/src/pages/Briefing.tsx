// Your Briefing (home): answer first, then the detail (PLAN 7.3).
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Briefing as B } from "../api";
import { ResourceCard } from "../components/ResourceCard";
import { Button, DateChip, Empty, ErrorNote, PageTitle, Section, SidePanel, Spinner, StatStrip, StatTile } from "../components/ui";
import { dueLabel, fmtDate, fmtDateTime, plural } from "../format";
import { useSession } from "../session";

export default function Briefing() {
  const { me, refresh } = useSession();
  const [data, setData] = useState<B | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    api
      .get<B>("/api/briefing")
      .then(setData)
      .catch(setError)
      .finally(() => setLoading(false));
  }, []);
  useEffect(load, [load]);

  const dismissOnboarding = async () => {
    await api.put("/api/me/preferences", { onboarding_state: "dismissed" });
    await refresh();
    load();
  };

  if (loading && !data) return <Spinner label="Preparing your briefing" />;
  if (error && !data) return <ErrorNote error={error} onRetry={load} />;
  if (!data) return null;
  const s = data.stats;
  const status = data.library_status;

  return (
    <div>
      <PageTitle
        title={`Your briefing for the week of ${fmtDate(data.week_of, { year: undefined })}`}
        subtitle={
          <>
            {me?.user.first_name ? `Good to see you, ${me.user.first_name}. ` : ""}
            {status.last_run_at
              ? `Library updated ${fmtDateTime(status.last_run_at)}${status.last_run_new_items ? `, ${plural(status.last_run_new_items, "new item")}` : ""}.`
              : null}
          </>
        }
      >
        <Button variant="secondary" onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh briefing"}
        </Button>
      </PageTitle>

      {data.onboarding && (
        <section aria-label="Getting started" className="mb-8 rounded-xl bg-onboarding p-5 text-onboarding-ink">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold">Get the most from your membership</h2>
              <p className="text-sm">
                {data.onboarding.done} of {data.onboarding.total} done
              </p>
            </div>
            <button type="button" onClick={dismissOnboarding} className="text-sm font-semibold underline">
              Dismiss
            </button>
          </div>
          <ol className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {data.onboarding.steps.map((st) => (
              <li key={st.key}>
                <Link to={st.link} className="flex min-h-11 items-center gap-2 rounded-lg bg-surface/70 px-3 py-2 font-medium text-ink hover:bg-surface">
                  <span aria-hidden="true" className={st.done ? "text-good" : "text-ink-faint"}>
                    {st.done ? "✓" : "○"}
                  </span>
                  <span className={st.done ? "line-through opacity-70" : ""}>{st.label}</span>
                  <span className="sr-only">{st.done ? "(done)" : "(to do)"}</span>
                </Link>
              </li>
            ))}
          </ol>
        </section>
      )}

      <StatStrip>
        <StatTile value={s.new_since_last_visit} label={data.first_visit ? "New in the last 14 days" : "New since your last visit"} to="/library?new=1" />
        <StatTile value={s.deadlines_next_30_days} label="Deadlines in the next 30 days" to="/calendar" />
        <StatTile value={s.upcoming_events} label="Upcoming events" to="/events" />
        <StatTile value={s.unread_notifications} label="Unread notifications" to="/notifications" />
        <StatTile value={s.open_requests} label="Open research requests" to="/ask" />
      </StatStrip>
      {data.first_visit_note && <p className="mt-3 text-sm text-ink-soft">{data.first_visit_note}</p>}

      <div className="mt-2 grid gap-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div>
          <Section title="What matters this week">
            {data.headlines.length ? (
              <ol className="space-y-4">
                {data.headlines.map((h, i) => (
                  <li key={h.id}>
                    <ResourceCard item={h} position={i + 1} />
                  </li>
                ))}
              </ol>
            ) : (
              <Empty>Nothing new in your topics yet. Follow more topics in Account to widen your briefing.</Empty>
            )}
          </Section>

          {data.policy_watch.length > 0 && (
            <Section title="Policy & Compliance Watch" action={<Link to="/policy" className="font-semibold text-accent hover:underline">All policy items</Link>}>
              <div className="space-y-4">
                {data.policy_watch.map((h, i) => (
                  <ResourceCard key={h.id} item={h} position={i + 1} compact />
                ))}
              </div>
            </Section>
          )}

          {data.hot_this_week.length > 0 && (
            <Section title="Hot this week" action={<Link to="/library" className="font-semibold text-accent hover:underline">Browse the library</Link>}>
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
                {data.hot_this_week.map((h, i) => (
                  <li key={h.id} className="p-4">
                    <HotRow item={h} position={i + 1} />
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {data.for_your_role.length > 0 && (
            <Section title={`Top resources for ${me?.user.role?.name ?? "your role"}`}>
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
                {data.for_your_role.map((h, i) => (
                  <li key={h.id} className="p-4">
                    <HotRow item={h} position={i + 1} />
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>

        <div className="space-y-6 lg:mt-10">
          <SidePanel title="Upcoming deadlines">
            {data.upcoming.deadlines.length ? (
              <ul className="space-y-4">
                {data.upcoming.deadlines.map((d) => (
                  <li key={d.deadline_id} className="flex gap-3">
                    <DateChip date={d.due_date} />
                    <div className="min-w-0">
                      <p className="text-sm font-semibold capitalize text-ink-soft">
                        {d.type ?? "Deadline"} · {dueLabel(d.due_date)}
                      </p>
                      {d.resource ? (
                        <Link to={`/item/${d.resource.id}?ref=calendar`} className="font-medium leading-snug hover:text-accent hover:underline">
                          {d.resource.title}
                        </Link>
                      ) : (
                        <p>{d.description}</p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-soft">No deadlines in the next 30 days.</p>
            )}
            <Link to="/calendar" className="mt-4 inline-block font-semibold text-accent hover:underline">
              Open the deadline calendar
            </Link>
          </SidePanel>

          <SidePanel title="Upcoming events">
            {data.upcoming.events.length ? (
              <ul className="space-y-4">
                {data.upcoming.events.map((e) => (
                  <li key={e.event_id} className="flex gap-3">
                    <DateChip date={e.start_at} />
                    <div>
                      <p className="font-medium leading-snug">{e.title}</p>
                      <p className="text-sm text-ink-soft">{[e.organizer, e.location].filter(Boolean).join(" · ")}</p>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-soft">No events in the next 60 days yet.</p>
            )}
          </SidePanel>

          {data.trending_with_peers.length > 0 && (
            <SidePanel title="Trending with peers">
              <ul className="space-y-3">
                {data.trending_with_peers.map((h) => (
                  <li key={h.id}>
                    <Link to={`/item/${h.id}?ref=briefing`} className="font-medium leading-snug hover:text-accent hover:underline">
                      {h.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </SidePanel>
          )}

          {data.new_by_topic && (
            <SidePanel title="New by topic">
              <ul className="space-y-2">
                {data.new_by_topic.slice(0, 8).map((t) => (
                  <li key={t.id}>
                    <Link to={`/library?topic=${t.id}&new=1`} className="flex justify-between gap-3 hover:text-accent">
                      <span>{t.name}</span>
                      <span className="font-semibold tabular-nums">{t.count}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </SidePanel>
          )}

          {data.sponsored && (
            <aside className="rounded-xl border border-line bg-surface p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-ink-faint">{data.sponsored.label}</p>
              <p className="mt-1 font-bold">{data.sponsored.title}</p>
              <p className="mt-1 text-sm text-ink-soft">{data.sponsored.description}</p>
              <p className="mt-2 text-sm">{data.sponsored.partner}</p>
            </aside>
          )}
        </div>
      </div>
    </div>
  );
}

function HotRow({ item, position }: { item: B["hot_this_week"][number]; position: number }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <span
        className={
          "rounded-full px-2 py-0.5 text-xs font-bold " +
          (item.impact === "High" ? "bg-high text-high-ink" : item.impact === "Medium" ? "bg-medium text-medium-ink" : "bg-low text-low-ink")
        }
      >
        {item.impact ?? "—"}
      </span>
      <Link to={`/item/${item.id}?ref=briefing&pos=${position}`} className="flex-1 font-semibold leading-snug hover:text-accent hover:underline">
        {item.title}
      </Link>
      <span className="text-sm text-ink-faint">{item.publisher}</span>
    </div>
  );
}
