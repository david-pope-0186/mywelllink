// Daily update history and each run's report.
import type { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { DataTable } from "../../components/DataTable";
import { Badge, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { useApi } from "../../data";
import { fmtDateTime } from "../../format";

interface Run {
  run_id: string;
  type: string | null;
  status: string | null;
  started_at: string | null;
  finished_at: string | null;
  steps: string | null;
  sources_run: number | null;
  sources_failed: number | null;
  items_found: number | null;
  items_new: number | null;
  items_updated: number | null;
  llm_cost_usd: number | null;
  errors: string | null;
  report_path: string | null;
}

export default function Runs() {
  const { data, error, reload } = useApi<Run[]>("/api/admin/runs");
  const columns = useMemo<ColumnDef<Run, unknown>[]>(
    () => [
      { id: "run", header: "Run", accessorFn: (r) => r.run_id, enableHiding: false, cell: ({ row }) => <span className="font-mono">{row.original.run_id}</span> },
      { id: "type", header: "Kind", accessorFn: (r) => r.type ?? "" },
      { id: "started", header: "Started", accessorFn: (r) => r.started_at ?? "", cell: ({ row }) => fmtDateTime(row.original.started_at) },
      { id: "status", header: "Result", accessorFn: (r) => r.status ?? "", cell: ({ row }) => (
        <Badge tone={row.original.status === "success" ? "good" : row.original.status === "partial" ? "accent" : "neutral"}>{row.original.status ?? "?"}</Badge>
      ) },
      { id: "new", header: "New items", accessorFn: (r) => r.items_new ?? 0 },
      { id: "failed", header: "Sources failed", accessorFn: (r) => r.sources_failed ?? 0 },
      { id: "cost", header: "Claude cost", accessorFn: (r) => r.llm_cost_usd ?? 0, cell: ({ row }) => `$${(row.original.llm_cost_usd ?? 0).toFixed(2)}` },
    ],
    [],
  );
  return (
    <div>
      <PageTitle title="Daily runs" subtitle="Every collection and processing run, newest first. Open one to read its report." />
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data ? <Spinner /> : (
        <DataTable data={data} columns={columns} caption="Runs" initialSort={[{ id: "run", desc: true }]} pageSizes={[25, 90]}
          renderExpanded={(r) => <RunReport run={r} />} />
      )}
    </div>
  );
}

function RunReport({ run }: { run: Run }) {
  const [text, setText] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (run.report_path) api.get<{ markdown: string }>(`/api/admin/runs/${run.run_id}/report`).then((r) => setText(r.markdown)).catch(setErr);
  }, [run.run_id, run.report_path]);
  return (
    <div className="max-w-4xl space-y-2 text-sm">
      <p><b>Steps:</b> {run.steps ?? "—"} · <b>Sources:</b> {run.sources_run ?? 0} run, {run.sources_failed ?? 0} failed · <b>Items:</b> {run.items_found ?? 0} seen, {run.items_new ?? 0} new, {run.items_updated ?? 0} changed</p>
      {run.errors && <p className="text-high-ink"><b>Problems:</b> {run.errors}</p>}
      {err ? <ErrorNote error={err} /> : null}
      {run.report_path ? (text === null && !err ? <Spinner label="Loading the report" /> : text && (
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-page p-3 font-sans">{text}</pre>
      )) : <p className="text-ink-soft">No report file for this run (runs before step 5a, or manual runs).</p>}
    </div>
  );
}
