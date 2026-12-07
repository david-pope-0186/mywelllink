// One-page brief: print it (or "Save as PDF") or download it as Word.
import { Link, useSearchParams } from "react-router-dom";
import { qs, track } from "../api";
import { Button, Empty, ErrorNote, Spinner } from "../components/ui";
import { useApi } from "../data";
import { fmtDate } from "../format";
import { brandName, useSession } from "../session";

interface BriefData {
  title: string;
  prepared_for: string | null;
  prepared_on: string;
  fits_one_page: boolean;
  left_out: number;
  items: {
    id: string;
    title: string;
    impact: string | null;
    synopsis: string | null;
    key_points: string[];
    what_to_do: string | null;
    dates: { label: string; date: string }[];
    publisher: string | null;
    published: string | null;
    url: string | null;
  }[];
}
const IMPACT_COLOR: Record<string, string> = { High: "text-high-ink", Medium: "text-medium-ink", Low: "text-low-ink" };

export default function Brief() {
  const [sp] = useSearchParams();
  const { meta } = useSession();
  const params = { collection_id: sp.get("collection") ?? undefined, ids: sp.getAll("ids") };
  const { data, error } = useApi<BriefData>("/api/me/brief", params);
  const wordHref = `/api/me/brief.docx${qs(params)}`;

  if (error) return <ErrorNote error={error} />;
  if (!data) return <Spinner label="Preparing the brief" />;
  if (!data.items.length) return <Empty>Nothing to put in the brief yet. Save some items first.</Empty>;
  const compact = data.items.length > 3;

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-center gap-3 print:hidden">
        <Button onClick={() => { track({ event_type: "export_brief", metadata: { format: "print", items: data.items.length } }); window.print(); }}>
          Print or save as PDF
        </Button>
        <a href={wordHref} className="inline-flex min-h-11 items-center rounded-lg border border-line bg-surface px-4 font-semibold hover:bg-panel">
          Download Word
        </a>
        <Link to="/saved" className="font-semibold text-accent hover:underline">Back to saved items</Link>
        {!data.fits_one_page && (
          <p className="w-full text-sm text-medium-ink">
            {data.items.length} items won't fit on one page; keep 6 or fewer for a one-page brief.
            {data.left_out ? ` ${data.left_out} more were left out (12 at most).` : ""}
          </p>
        )}
      </div>

      <article className="mx-auto max-w-[8.5in] rounded-xl border border-line bg-white p-10 text-[#1f2350] shadow-sm print:max-w-none print:rounded-none print:border-0 print:p-0 print:shadow-none">
        <p className="text-xs font-bold uppercase tracking-wider text-accent">{brandName(meta)}</p>
        <h1 className={compact ? "mt-1 text-2xl font-bold" : "mt-1 text-3xl font-bold"}>{data.title}</h1>
        <p className="mt-1 text-sm text-[#4a4f73]">
          Prepared {fmtDate(data.prepared_on)}{data.prepared_for ? ` for ${data.prepared_for}` : ""} · {data.items.length} item{data.items.length === 1 ? "" : "s"}
        </p>
        <ol className={compact ? "mt-5 space-y-4" : "mt-6 space-y-6"}>
          {data.items.map((b) => (
            <li key={b.id} className="break-inside-avoid">
              <h2 className={compact ? "text-base font-bold leading-snug" : "text-lg font-bold leading-snug"}>
                {b.impact && <span className={`mr-2 text-xs font-bold uppercase tracking-wide ${IMPACT_COLOR[b.impact] ?? ""}`}>{b.impact} impact</span>}
                {b.title}
              </h2>
              {b.synopsis && <p className={compact ? "mt-1 text-sm" : "mt-1"}>{b.synopsis}</p>}
              {!compact && b.key_points.length > 0 && (
                <ul className="mt-1 list-disc pl-5 text-sm">{b.key_points.map((k) => <li key={k}>{k}</li>)}</ul>
              )}
              {b.what_to_do && <p className={compact ? "mt-1 text-sm" : "mt-1"}><b>What to do:</b> {b.what_to_do}</p>}
              {b.dates.length > 0 && (
                <p className={compact ? "mt-1 text-sm" : "mt-1"}><b>Key dates:</b> {b.dates.map((d) => `${d.label} ${fmtDate(d.date)}`).join("; ")}</p>
              )}
              <p className="mt-1 text-xs text-[#6b6f8c]">
                {[b.publisher, b.published && fmtDate(b.published)].filter(Boolean).join(" · ")}
                {b.url && <> · <a href={b.url} className="text-accent underline">{b.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60)}</a></>}
              </p>
            </li>
          ))}
        </ol>
        <p className="mt-6 text-[11px] italic text-[#6b6f8c]">
          Summaries are written in plain language from the publishers' own material, partly with AI. Check the source before acting. Contains no patient information.
        </p>
      </article>
    </div>
  );
}
