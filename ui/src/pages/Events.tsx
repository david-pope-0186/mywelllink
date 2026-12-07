// Events (PLAN 7.3): list with type chips, my registrations, dates by month, .ics files.
import { useMemo, useState } from "react";
import { api, track, type EventRow } from "../api";
import { Badge, Button, DateChip, Empty, ErrorNote, FilterChips, PageTitle, SidePanel, Spinner } from "../components/ui";
import { useApi } from "../data";
import { fmtDateTime, toDate } from "../format";

type Row = EventRow & { my_registration: string | null; topics: { id: string; name: string }[] };
const KINDS = ["conference", "webinar", "workshop", "forum", "podcast", "other"];
const FORMATS = [
  { id: "online", label: "Online" },
  { id: "in_person", label: "In person" },
  { id: "hybrid", label: "Hybrid" },
];

export default function Events() {
  const [past, setPast] = useState(false);
  const { data, error, loading, reload, setData } = useApi<{ items: Row[] }>("/api/events", { include_past: past });
  const [kinds, setKinds] = useState<string[]>([]);
  const [formats, setFormats] = useState<string[]>([]);

  const rows = useMemo(
    () => (data?.items ?? []).filter((e) => (!kinds.length || kinds.includes(e.kind ?? "other")) && (!formats.length || formats.includes(e.format ?? ""))),
    [data, kinds, formats],
  );
  const mine = (data?.items ?? []).filter((e) => e.my_registration === "registered");
  const byMonth = useMemo(() => {
    const m = new Map<string, number>();
    for (const e of data?.items ?? []) {
      const d = toDate(e.start_at);
      if (d) {
        const k = d.toLocaleDateString("en-US", { month: "long", year: "numeric" });
        m.set(k, (m.get(k) ?? 0) + 1);
      }
    }
    return [...m.entries()];
  }, [data]);

  const setMine = (id: string, status: string | null) =>
    setData((d) => (d ? { items: d.items.map((e) => (e.event_id === id ? { ...e, my_registration: status } : e)) } : d));

  const register = async (e: Row) => {
    const r = await api.post<{ registration_url: string | null }>(`/api/events/${e.event_id}/register`);
    setMine(e.event_id, "registered");
    if (r.registration_url) window.open(r.registration_url, "_blank", "noopener,noreferrer");
  };
  const cancel = async (e: Row) => {
    await api.del(`/api/events/${e.event_id}/register`);
    setMine(e.event_id, "cancelled");
  };
  const toggle = (set: (f: (s: string[]) => string[]) => void) => (id: string) => set((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <div>
      <PageTitle title="Events" subtitle="Conferences, webinars and workshops for healthcare leaders, gathered from organizers' announcements." />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0">
          <div className="mb-6 flex flex-wrap items-center gap-4">
            <FilterChips label="Event type" chips={KINDS.map((k) => ({ id: k, label: k[0].toUpperCase() + k.slice(1) }))} selected={kinds} onToggle={toggle(setKinds)} />
            <FilterChips label="Format" chips={FORMATS} selected={formats} onToggle={toggle(setFormats)} />
            <label className="flex min-h-9 items-center gap-2 font-medium">
              <input type="checkbox" className="h-5 w-5" checked={past} onChange={(e) => setPast(e.target.checked)} />
              Include past events
            </label>
          </div>
          {error ? <ErrorNote error={error} onRetry={reload} /> : null}
          {loading && !data && <Spinner />}
          {data && rows.length === 0 && (
            <Empty>
              No {past ? "" : "upcoming "}events{kinds.length || formats.length ? " match these filters" : " yet"}. New conference and webinar announcements are added by the
              daily collection.
            </Empty>
          )}
          <ul className="space-y-4">
            {rows.map((e) => (
              <li key={e.event_id} className="flex gap-4 rounded-xl border border-line bg-surface p-5">
                <DateChip date={e.start_at} />
                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex flex-wrap gap-2">
                    {e.kind && <Badge tone="accent">{e.kind[0].toUpperCase() + e.kind.slice(1)}</Badge>}
                    {e.format && <Badge>{FORMATS.find((f) => f.id === e.format)?.label ?? e.format}</Badge>}
                    {e.cost && <Badge>{e.cost.replace("_", " ")}</Badge>}
                    {e.my_registration === "registered" && <Badge tone="good">Registered</Badge>}
                  </div>
                  <h2 className="text-lg font-bold leading-snug">{e.title}</h2>
                  <p className="text-sm text-ink-soft">
                    {[fmtDateTime(e.start_at), e.location, e.organizer].filter(Boolean).join(" · ")}
                  </p>
                  {e.description && <p className="mt-2">{e.description}</p>}
                  <div className="mt-3 flex flex-wrap gap-3">
                    {e.my_registration === "registered" ? (
                      <Button variant="secondary" onClick={() => cancel(e)}>Cancel my registration</Button>
                    ) : (
                      <Button onClick={() => register(e)}>
                        Register{e.registration_url ? <span className="sr-only"> (opens the organizer's site)</span> : null}
                      </Button>
                    )}
                    {e.start_at && (
                      <a
                        href={`/api/events/${e.event_id}.ics`}
                        onClick={() => track({ event_type: "calendar_download", object_type: "event", object_id: e.event_id })}
                        className="inline-flex min-h-11 items-center rounded-lg border border-line px-4 font-semibold hover:bg-panel"
                      >
                        Add to calendar
                      </a>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-6">
          <SidePanel title="My registrations">
            {mine.length ? (
              <ul className="space-y-3">
                {mine.map((e) => (
                  <li key={e.event_id} className="flex gap-3">
                    <DateChip date={e.start_at} />
                    <p className="font-medium leading-snug">{e.title}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-soft">Events you register for appear here.</p>
            )}
          </SidePanel>
          {byMonth.length > 0 && (
            <SidePanel title="Dates by month">
              <ul className="space-y-1">
                {byMonth.map(([m, n]) => (
                  <li key={m} className="flex justify-between">
                    <span>{m}</span>
                    <span className="font-semibold tabular-nums">{n}</span>
                  </li>
                ))}
              </ul>
            </SidePanel>
          )}
          <SidePanel title="How registering works">
            <p className="text-sm text-ink-soft">
              Register opens the organizer's own sign-up page and adds the event to My registrations here, so it shows on your briefing.
            </p>
          </SidePanel>
        </div>
      </div>
    </div>
  );
}
