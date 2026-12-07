import { Link } from "react-router-dom";
import { ErrorNote, PageTitle, Section, Spinner, StatStrip, StatTile } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDateTime } from "../../format";

interface Overview {
  members: number;
  active_last_7_days: number;
  library_items: number;
  review_queue: number;
  pending_candidates: number;
  failing_sources: number;
  stale_sources: number;
  open_analysis_requests: number;
  last_run: { run_id: string; type: string; status: string; finished_at: string | null; items_new: number | null } | null;
  llm_cost_this_month: { library: number; research: number };
  rows_to_fix: { workbook: string; sheet: string; row: number; error: string }[];
}

export default function AdminOverview() {
  const { data, error, reload } = useApi<Overview>("/api/admin/overview");
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data) return <Spinner />;
  const run = data.last_run;
  return (
    <div>
      <PageTitle title="Overview" subtitle="What needs attention today." />
      <StatStrip>
        <StatTile value={data.review_queue} label="Items to review" to="/admin/review" />
        <StatTile value={data.pending_candidates} label="New sites to approve" to="/admin/candidates" />
        <StatTile value={data.failing_sources} label="Sources failing 3+ days" to="/admin/sources?health=failing" />
        <StatTile value={data.open_analysis_requests} label="Open analysis requests" to="/admin/requests" />
        <StatTile value={data.stale_sources} label="Sources quiet 30+ days" to="/admin/sources?health=stale" />
      </StatStrip>
      <div className="mt-3">
        <StatStrip>
          <StatTile value={data.members} label="Members" to="/admin/people" />
          <StatTile value={data.active_last_7_days} label="Active in the last 7 days" to="/admin/analytics" />
          <StatTile value={data.library_items.toLocaleString()} label="Items in the library" to="/admin/library" />
          <StatTile value={`$${data.llm_cost_this_month.library.toFixed(2)}`} label="Claude cost this month (library)" />
          <StatTile value={`$${data.llm_cost_this_month.research.toFixed(2)}`} label="Claude cost this month (research)" />
        </StatStrip>
      </div>

      <Section title="Last library update">
        {run ? (
          <p>
            <Link to="/admin/runs" className="font-semibold text-accent hover:underline">{run.run_id}</Link> ({run.type}){" "}
            finished {fmtDateTime(run.finished_at)}: <b className={run.status === "success" ? "text-good" : "text-medium-ink"}>{run.status}</b>
            {run.items_new !== null ? `, ${run.items_new} new items` : ""}.
          </p>
        ) : (
          <p className="text-ink-soft">No runs yet.</p>
        )}
      </Section>

      <Section title="Rows to fix in Excel">
        {data.rows_to_fix.length ? (
          <>
            <p className="mb-3 text-ink-soft">These rows were typed in Excel but don't fit the expected format. They're kept as typed and ignored by the app until fixed.</p>
            <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
              {data.rows_to_fix.map((r) => (
                <li key={`${r.workbook}${r.sheet}${r.row}`} className="p-3 text-sm">
                  <b>{r.workbook}.xlsx · {r.sheet} · row {r.row}</b>
                  <span className="block text-ink-soft">{r.error}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-ink-soft">None. Every row in both workbooks is valid.</p>
        )}
      </Section>
    </div>
  );
}
