// Policy Watch (PLAN 7.3): every tracked rule and guidance item in one sortable table.
import type { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type PolicyFields, type ResourceCard as RC } from "../api";
import { DataTable } from "../components/DataTable";
import { Explained } from "../components/Glossary";
import { Button, ErrorNote, FilterChips, ImpactBadge, PageTitle, SidePanel, Spinner, StatusBadge } from "../components/ui";
import { dueLabel, fmtDate, stateLabel } from "../format";

type Row = PolicyFields & { resource: RC | null };
interface PolicyResponse {
  total: number;
  items: Row[];
  facets: Record<string, { id: string; count: number }[]>;
}

async function loadAll(openOnly: boolean): Promise<PolicyResponse> {
  const first = await api.get<PolicyResponse>("/api/policy", { page_size: 100, open_for_comment: openOnly });
  const pages = Math.ceil(first.total / 100);
  const rest = await Promise.all(
    Array.from({ length: Math.max(0, pages - 1) }, (_, i) =>
      api.get<PolicyResponse>("/api/policy", { page_size: 100, page: i + 2, open_for_comment: openOnly }),
    ),
  );
  return { ...first, items: [first, ...rest].flatMap((r) => r.items) };
}

const IMPACT_ORDER: Record<string, number> = { High: 3, Medium: 2, Low: 1 };

export default function Policy() {
  const [data, setData] = useState<PolicyResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [openOnly, setOpenOnly] = useState(false);
  const [impact, setImpact] = useState<string[]>([]);
  const [status, setStatus] = useState<string[]>([]);
  const [alert, setAlert] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    loadAll(openOnly).then(setData).catch(setError);
  }, [openOnly]);

  const rows = useMemo(
    () => (data?.items ?? []).filter((r) => (!impact.length || impact.includes(r.impact ?? "")) && (!status.length || status.includes(r.status ?? ""))),
    [data, impact, status],
  );

  const columns = useMemo<ColumnDef<Row, unknown>[]>(
    () => [
      {
        id: "item",
        header: "Item",
        accessorFn: (r) => r.resource?.title ?? "",
        enableHiding: false,
        cell: ({ row }) =>
          row.original.resource ? (
            <Link to={`/item/${row.original.resource.id}?ref=policy_watch`} className="block min-w-[16rem] max-w-md font-semibold leading-snug hover:text-accent hover:underline">
              {row.original.resource.title}
            </Link>
          ) : (
            "—"
          ),
      },
      {
        id: "impact",
        header: "Impact",
        accessorFn: (r) => IMPACT_ORDER[r.impact ?? ""] ?? 0,
        cell: ({ row }) => <ImpactBadge impact={row.original.impact} />,
      },
      { id: "jurisdiction", header: "Jurisdiction", accessorFn: (r) => stateLabel(r.jurisdiction), cell: (c) => <span className="whitespace-nowrap">{String(c.getValue())}</span> },
      { id: "status", header: "Status", accessorFn: (r) => r.status ?? "", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
      { id: "agency", header: "Agency", accessorFn: (r) => r.agency ?? "" },
      {
        id: "published",
        header: "Published",
        accessorFn: (r) => r.resource?.published_at ?? "",
        cell: ({ row }) => <span className="whitespace-nowrap">{fmtDate(row.original.resource?.published_at)}</span>,
      },
      { id: "comment", header: "Comment deadline", accessorFn: (r) => r.comment_deadline ?? "", cell: ({ row }) => <DateCell date={row.original.comment_deadline} /> },
      { id: "effective", header: "Effective date", accessorFn: (r) => r.effective_date ?? "", cell: ({ row }) => <DateCell date={row.original.effective_date} /> },
      { id: "source", header: "Source", accessorFn: (r) => r.resource?.publisher ?? "" },
    ],
    [],
  );

  const createAlert = async () => {
    await api.post("/api/me/saved-searches", {
      name: "Policy alerts" + (impact.length ? ` (${impact.join(", ")} impact)` : ""),
      filters: { impact, status, policy_only: true },
      alert_frequency: "daily",
    });
    setAlert("Policy alerts are on. Change or stop them in Saved items.");
  };

  return (
    <div>
      <PageTitle title="Policy Watch" subtitle="Rules, guidance and enforcement that affect providers, with what to do and when." />
      {/* the table needs the full width; side panels move below it on most screens */}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-8 2xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-4">
            <FilterChips label="Impact" chips={["High", "Medium", "Low"].map((x) => ({ id: x, label: x }))} selected={impact} onToggle={(id) => setImpact((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))} />
            <FilterChips
              label="Status"
              chips={(data?.facets.status ?? []).map((x) => ({ id: x.id, label: x.id, count: x.count }))}
              selected={status}
              onToggle={(id) => setStatus((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
            />
            <label className="flex min-h-9 items-center gap-2 font-medium">
              <input type="checkbox" className="h-5 w-5" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />
              Open for comment
            </label>
          </div>
          {error ? <ErrorNote error={error} /> : null}
          {!data && !error ? (
            <Spinner />
          ) : data ? (
            <DataTable
              data={rows}
              columns={columns}
              caption="Policy items"
              initialSort={[{ id: "impact", desc: true }]}
              initialHidden={["agency", "source", "jurisdiction"]}
              pageSizes={[25, 50, 100]}
              empty="No policy items match these filters."
              renderExpanded={(r) => <Expanded row={r} />}
            />
          ) : null}
        </div>
        <div className="grid gap-6 sm:grid-cols-2 2xl:grid-cols-1 2xl:content-start">
          <SidePanel title="Policy alerts by email">
            <p className="text-ink-soft">Get a daily email when a new rule or guidance item{impact.length ? ` with ${impact.join(" or ")} impact` : ""} is published.</p>
            <Button className="mt-4 w-full" onClick={createAlert} disabled={!!alert}>
              {alert ? "Alerts on ✓" : "Turn on policy alerts"}
            </Button>
            {alert && <p role="status" className="mt-2 text-sm">{alert}</p>}
          </SidePanel>
          <SidePanel title="How to read this page">
            <ul className="list-disc space-y-2 pl-5 text-sm text-ink-soft">
              <li><b className="text-ink">Impact</b> is our estimate of how much an item changes things for hospitals and health systems.</li>
              <li><b className="text-ink">Comment deadline</b> is the last day to send comments to the agency.</li>
              <li>Open <b className="text-ink">Details</b> for the summary and the action to take; add dates to Outlook from the Deadlines page.</li>
            </ul>
          </SidePanel>
        </div>
      </div>
    </div>
  );
}

function DateCell({ date }: { date: string | null }) {
  if (!date) return <span className="text-ink-faint">—</span>;
  return (
    <span className="whitespace-nowrap">
      {fmtDate(date)}
      <span className="block text-sm text-ink-soft">{dueLabel(date)}</span>
    </span>
  );
}

function Expanded({ row }: { row: Row }) {
  const r = row.resource;
  return (
    <div className="max-w-3xl space-y-3">
      {r?.synopsis && <p><Explained text={r.synopsis} /></p>}
      {(row.what_to_do || r?.what_to_do) && (
        <p className="rounded-lg bg-panel px-3 py-2">
          <span className="font-semibold">What to do: </span>
          <Explained text={row.what_to_do || r?.what_to_do} />
        </p>
      )}
      <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink-soft">
        {row.docket_id && <div><dt className="inline font-semibold">Docket: </dt><dd className="inline">{row.docket_id}</dd></div>}
        {row.compliance_date && <div><dt className="inline font-semibold">Compliance by: </dt><dd className="inline">{fmtDate(row.compliance_date)}</dd></div>}
        {row.agency && <div><dt className="inline font-semibold">Agency: </dt><dd className="inline">{row.agency}</dd></div>}
      </dl>
      {r && (
        <div className="flex flex-wrap gap-4">
          <Link to={`/item/${r.id}?ref=policy_watch`} className="font-semibold text-accent hover:underline">Open the full summary</Link>
          {r.url && <a href={r.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent hover:underline">Read the original<span className="sr-only"> (opens in a new tab)</span> ↗</a>}
        </div>
      )}
    </div>
  );
}
