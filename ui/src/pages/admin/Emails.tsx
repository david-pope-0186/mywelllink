// Emails written to outbox/ (iteration 1 doesn't send them): read them before switching sending on.
import { useEffect, useState } from "react";
import { api } from "../../api";

/** The email as its reader would see it, in a sandboxed frame (no scripts, no forms). */
function Preview({ id }: { id: string }) {
  const [html, setHtml] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    setHtml(null);
    api.get<string>(`/api/admin/outbox/${id}`).then(setHtml).catch(setErr);
  }, [id]);
  if (err) return <ErrorNote error={err} />;
  if (html === null) return <Spinner />;
  return <iframe title="Email preview" srcDoc={html} sandbox="" className="h-[48rem] w-full rounded-xl border border-line bg-white" />;
}
import { Badge, Empty, ErrorNote, PageTitle, Spinner, cx } from "../../components/ui";
import { useApi } from "../../data";

interface Mail {
  id: string;
  to: string;
  subject: string;
  kind: string | null;
  date: string;
}

export default function Emails() {
  const { data, error, reload } = useApi<Mail[]>("/api/admin/outbox");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div>
      <PageTitle title="Emails" subtitle="Digests and alerts the daily update wrote to outbox/emails/. They are not sent yet; real sending comes with the move to AWS." />
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {!data && !error && <Spinner />}
      {data && data.length === 0 && <Empty>No emails yet. They're written after each daily update for members who chose a digest or email alerts.</Empty>}
      <div className="grid gap-6 xl:grid-cols-[22rem_minmax(0,1fr)]">
        <ul className="divide-y divide-line self-start rounded-xl border border-line bg-surface">
          {data?.map((m) => (
            <li key={m.id}>
              <button type="button" onClick={() => setOpen(m.id)} aria-pressed={open === m.id}
                className={cx("block w-full p-3 text-left hover:bg-panel", open === m.id && "bg-accent-soft")}>
                <span className="flex items-center gap-2 text-sm text-ink-soft"><Badge tone="accent">{m.kind ?? "email"}</Badge>{m.date?.slice(0, 22)}</span>
                <span className="mt-1 block font-semibold leading-snug">{m.subject}</span>
                <span className="block text-sm text-ink-soft">to {m.to}</span>
              </button>
            </li>
          ))}
        </ul>
        {open && <Preview id={open} />}
      </div>
    </div>
  );
}
