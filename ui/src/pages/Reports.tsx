// Reports & Benchmarks (PLAN 7.3): report library, how cohorts are built, custom analysis
// requests and their status.
import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState, type FormEvent } from "react";
import { api } from "../api";
import { Benchmarks } from "../components/Benchmarks";
import { DataTable } from "../components/DataTable";
import { SelectField } from "../components/Field";
import { Badge, Button, ErrorNote, PageTitle, Section, SidePanel, Spinner } from "../components/ui";
import { useApi, useTaxonomy } from "../data";
import { fmtDate } from "../format";

interface Report {
  report_id: string;
  title: string;
  category: string | null;
  description: string | null;
  cohort_size: number | null;
  small_cohort: boolean;
  data_source: string | null;
  period: string | null;
  generated_at: string | null;
  premium: boolean;
  downloadable: boolean;
}
interface Request {
  request_id: string;
  question: string;
  category: string | null;
  status: string;
  created_at: string;
  delivered_at: string | null;
  deliverable_url: string | null;
}
const cap = (s: string | null) => (s ? s[0].toUpperCase() + s.slice(1) : "");

export default function Reports() {
  const reports = useApi<{ items: Report[] }>("/api/reports");
  const requests = useApi<Request[]>("/api/me/analysis-requests");
  const tax = useTaxonomy();
  const [question, setQuestion] = useState("");
  const [category, setCategory] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const columns = useMemo<ColumnDef<Report, unknown>[]>(
    () => [
      {
        id: "title",
        header: "Report",
        accessorFn: (r) => r.title,
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <p className="font-semibold">{row.original.title}</p>
            {row.original.description && <p className="text-sm text-ink-soft">{row.original.description}</p>}
          </div>
        ),
      },
      { id: "category", header: "Category", accessorFn: (r) => cap(r.category) },
      {
        id: "cohort",
        header: "Cohort size",
        accessorFn: (r) => r.cohort_size ?? 0,
        cell: ({ row }) => (
          <span>
            {row.original.cohort_size ?? "—"}
            {row.original.small_cohort && <span className="block text-sm text-medium-ink">Small cohort: read with care</span>}
          </span>
        ),
      },
      { id: "period", header: "Period", accessorFn: (r) => r.period ?? "" },
      { id: "generated", header: "Produced", accessorFn: (r) => r.generated_at ?? "", cell: ({ row }) => fmtDate(row.original.generated_at) },
      { id: "premium", header: "Access", accessorFn: (r) => (r.premium ? "Premium" : "Included"), cell: ({ row }) => (row.original.premium ? <Badge tone="accent">Premium</Badge> : <Badge>Included</Badge>) },
      { id: "download", header: "File", enableSorting: false, accessorFn: (r) => r.report_id, cell: ({ row }) =>
        row.original.downloadable ? (
          <a href={`/api/reports/${row.original.report_id}/download`} className="whitespace-nowrap font-semibold text-accent hover:underline">Excel ↓</a>
        ) : "—" },
    ],
    [],
  );

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const r = await api.post<{ request_id: string }>("/api/me/analysis-requests", { question, category: category || null });
      setSent(`Request ${r.request_id} received. An analyst will be in touch; its status shows below.`);
      setQuestion("");
      requests.reload();
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div>
      <PageTitle title="Reports & Benchmarks" subtitle="How organizations like yours compare, from public data such as CMS cost reports and quality measures." />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0">
          <section aria-labelledby="cmp-h" className="mb-10">
            <h2 id="cmp-h" className="mb-4 text-xl font-bold">How do we compare?</h2>
            <Benchmarks />
          </section>
          <h2 className="mb-4 text-xl font-bold">Report library</h2>
          {reports.error ? <ErrorNote error={reports.error} /> : null}
          {!reports.data && !reports.error ? (
            <Spinner />
          ) : reports.data ? (
            <DataTable
              data={reports.data.items}
              columns={columns}
              caption="Report library"
              initialSort={[{ id: "generated", desc: true }]}
              empty="No reports yet. Ask for a custom analysis meanwhile."
            />
          ) : null}

          <Section title="My analysis requests" id="requests">
            {requests.data?.length ? (
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
                {requests.data.map((r) => (
                  <li key={r.request_id} className="flex flex-wrap items-start justify-between gap-3 p-4">
                    <div className="min-w-0 flex-1">
                      <p className="font-semibold">{r.question}</p>
                      <p className="text-sm text-ink-soft">
                        {r.request_id} · {cap(r.category) || "General"} · sent {fmtDate(r.created_at)}
                      </p>
                    </div>
                    <Badge tone={r.status === "Delivered" ? "good" : "accent"}>{r.status}</Badge>
                    {r.deliverable_url && (
                      <a href={r.deliverable_url} className="font-semibold text-accent hover:underline">Open the answer</a>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-soft">You haven't asked for a custom analysis yet.</p>
            )}
          </Section>
        </div>

        <div className="space-y-6">
          <SidePanel title="Request a custom analysis">
            <form onSubmit={submit} className="space-y-4">
              {error ? <ErrorNote error={error} /> : null}
              <div>
                <label htmlFor="q" className="font-semibold">What do you want to know?</label>
                <textarea
                  id="q"
                  required
                  minLength={10}
                  maxLength={3000}
                  rows={5}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  className="mt-1 block w-full rounded-lg border border-line bg-surface p-3"
                  placeholder="e.g. How do our denial rates compare with 200-400 bed nonprofits in the Midwest?"
                  aria-describedby="q-hint"
                />
                <p id="q-hint" className="mt-1 text-sm text-ink-soft">No patient information, please.</p>
              </div>
              <SelectField
                label="Category"
                options={(tax?.report_category ?? []).map((c) => ({ id: c, name: cap(c) }))}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="General"
              />
              <Button type="submit" className="w-full" disabled={question.trim().length < 10}>Send request</Button>
              {sent && <p role="status" className="text-sm">{sent}</p>}
            </form>
          </SidePanel>
          <SidePanel title="How the cohorts are built">
            <ul className="list-disc space-y-2 pl-5 text-sm text-ink-soft">
              <li>Peers are grouped by bed size, ownership (nonprofit, for-profit, public) and region.</li>
              <li>Numbers come from public sources such as CMS Hospital Cost Reports and Care Compare.</li>
              <li>Cohorts with fewer than 10 organizations are flagged, because one hospital can swing the result.</li>
            </ul>
          </SidePanel>
        </div>
      </div>
    </div>
  );
}
