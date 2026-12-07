import { Navigate } from "react-router-dom";
import { ButtonLink, DateChip } from "../components/ui";
import { relative } from "../format";
import { brandName, useSession } from "../session";

const PROMISES = [
  ["A 2-minute weekly briefing", "The 3-5 things that matter to your role, your facility and your state, with what to do about each."],
  ["Never miss a deadline", "Comment periods, effective dates and compliance dates on one calendar you can add to Outlook."],
  ["Find anything fast", "One search across rules, guidance, news, reports and events, with acronyms explained."],
  ["Ask what the library can't answer yet", "A research assistant searches trusted sources on the web and cites every claim."],
  ["Board-ready in one click", "Turn any set of items into a one-page brief for your board or leadership team."],
  ["See how peers are doing", "Benchmarks from public data, grouped by size, ownership and region."],
];

export default function Landing() {
  const { me, meta } = useSession();
  if (me) return <Navigate to="/briefing" replace />;
  const lib = meta?.library;
  return (
    <div>
      <section className="grid gap-10 py-6 lg:grid-cols-[3fr_2fr] lg:items-center">
        <div>
          <p className="font-semibold text-accent">For hospital and health-system leaders</p>
          <h1 className="mt-2 text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
            {meta?.brand.tagline ?? "What changed in healthcare, and what to do about it"}
          </h1>
          <p className="mt-4 max-w-2xl text-lg text-ink-soft">
            {brandName(meta)} reads federal and state regulators, accreditors, associations and the trade press every day,
            and tells CEOs, CFOs, CNOs and their teams what matters this week, in plain language.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <ButtonLink to="/join">Join as a member</ButtonLink>
            <ButtonLink to="/sign-in" variant="secondary">
              Sign in
            </ButtonLink>
          </div>
          {lib && lib.items > 0 && (
            <p className="mt-6 text-sm text-ink-soft">
              {lib.items.toLocaleString()} items from {lib.sources} sources
              {lib.updated_at ? `, updated ${relative(lib.updated_at)}` : ""}.
            </p>
          )}
        </div>
        <div className="rounded-2xl bg-panel p-6">
          <h2 className="text-lg font-bold">Upcoming events</h2>
          {meta?.upcoming_events.length ? (
            <ul className="mt-4 space-y-4">
              {meta.upcoming_events.map((e) => (
                <li key={e.title + e.start_at} className="flex gap-3">
                  <DateChip date={e.start_at} />
                  <div>
                    <p className="font-semibold leading-snug">{e.title}</p>
                    <p className="text-sm text-ink-soft">{[e.organizer, e.format?.replace("_", " ")].filter(Boolean).join(" · ")}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-ink-soft">Conferences and webinars appear here as organizers announce them.</p>
          )}
        </div>
      </section>

      <section aria-labelledby="get" className="mt-12">
        <h2 id="get" className="text-2xl font-bold">
          What members get
        </h2>
        <ul className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {PROMISES.map(([t, d]) => (
            <li key={t} className="rounded-xl border border-line bg-surface p-5">
              <h3 className="font-bold">{t}</h3>
              <p className="mt-2 text-ink-soft">{d}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
