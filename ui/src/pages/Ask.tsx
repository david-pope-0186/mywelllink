// Ask the research assistant (PLAN 7.6): question -> web research with citations ->
// save the useful sources to the library.
import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent, type ReactElement } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, track } from "../api";
import { Explained } from "../components/Glossary";
import { Badge, Button, Empty, ErrorNote, FilterChips, PageTitle, SidePanel, Spinner, cx } from "../components/ui";
import { stateOptions, useApi, useTaxonomy } from "../data";
import { fmtDate, relative } from "../format";

interface Citation {
  n: number;
  title: string;
  url: string;
  publisher: string;
  published_date: string | null;
  in_library: string | null;
}
interface Request {
  request_id: string;
  question: string;
  status: "queued" | "running" | "done" | "failed";
  asked_at: string;
  sources_found: number | null;
  sources_saved: number | null;
  rating: string | null;
  answer?: string;
  key_takeaways?: string[];
  what_to_do?: string | null;
  caveats?: string | null;
  disclaimer?: string;
  citations?: Citation[];
}
interface Limits {
  daily_limit: number;
  asked_today: number;
  available: boolean;
}

const SINCE = [
  { id: "", name: "Any time" },
  { id: "3m", name: "Last 3 months" },
  { id: "12m", name: "Last 12 months" },
];

function sinceDate(v: string): string | undefined {
  if (!v) return undefined;
  const d = new Date();
  d.setMonth(d.getMonth() - (v === "3m" ? 3 : 12));
  return d.toISOString().slice(0, 10);
}

export default function Ask() {
  const [sp] = useSearchParams();
  const rid = sp.get("r");
  const history = useApi<Request[]>("/api/research");
  return (
    <div>
      <PageTitle
        title="Ask the research assistant"
        subtitle="For questions the library can't answer yet. It searches trusted sources on the web and cites every claim."
      />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0">{rid ? <Answer id={rid} onChange={history.reload} /> : <AskForm onAsked={history.reload} />}</div>
        <SidePanel title="My questions">
          {history.data?.length ? (
            <ul className="space-y-3">
              {history.data.map((r) => (
                <li key={r.request_id}>
                  <Link to={`/ask?r=${r.request_id}`} className={cx("block rounded-lg p-2 hover:bg-surface", r.request_id === rid && "bg-surface")}>
                    <span className="line-clamp-2 font-medium leading-snug">{r.question}</span>
                    <span className="mt-1 flex items-center gap-2 text-sm text-ink-soft">
                      <StatusBadge status={r.status} /> {relative(r.asked_at)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-soft">Your questions and answers are kept here.</p>
          )}
          {rid && (
            <Link to="/ask" className="mt-4 inline-block font-semibold text-accent hover:underline">
              Ask another question
            </Link>
          )}
        </SidePanel>
      </div>
    </div>
  );
}

function StatusBadge({ status }: { status: Request["status"] }) {
  if (status === "done") return <Badge tone="good">Answered</Badge>;
  if (status === "failed") return <Badge>Failed</Badge>;
  return <Badge tone="accent">{status === "queued" ? "Waiting" : "Researching"}</Badge>;
}

function AskForm({ onAsked }: { onAsked: () => void }) {
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const tax = useTaxonomy();
  const limits = useApi<Limits>("/api/research/limits");
  const [question, setQuestion] = useState(sp.get("q") ?? "");
  const [jurisdiction, setJurisdiction] = useState("");
  const [since, setSince] = useState("");
  const [topics, setTopics] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const used = limits.data ? limits.data.asked_today >= limits.data.daily_limit : false;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<Request>("/api/research", {
        question,
        scope: { jurisdiction: jurisdiction || null, topics, since: sinceDate(since) ?? null },
        query_id: sp.get("query_id"),
      });
      onAsked();
      nav(`/ask?r=${r.request_id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-5 rounded-xl border border-line bg-surface p-6">
      {error ? <ErrorNote error={error} /> : null}
      <div>
        <label htmlFor="question" className="text-lg font-bold">Your question</label>
        <textarea
          id="question"
          required
          minLength={10}
          maxLength={2000}
          rows={4}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. What changed in the 2027 OPPS final rule for site-neutral payments, and when does it take effect?"
          aria-describedby="phi-note"
          className="mt-2 block w-full rounded-lg border border-line bg-page p-3 text-base"
        />
        <p id="phi-note" className="mt-1 text-sm text-ink-soft">
          Never include patient names, record numbers, dates of birth or other patient details.
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="jur" className="font-semibold">Where</label>
          <select id="jur" value={jurisdiction} onChange={(e) => setJurisdiction(e.target.value)} className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3">
            <option value="">Federal (all states)</option>
            {stateOptions(tax).map((s) => (
              <option key={s.id} value={s.name}>{s.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="since" className="font-semibold">Published</label>
          <select id="since" value={since} onChange={(e) => setSince(e.target.value)} className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3">
            {SINCE.map((o) => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </select>
        </div>
      </div>
      {tax && (
        <fieldset>
          <legend className="mb-2 font-semibold">Topics (optional)</legend>
          <FilterChips
            label="Topics"
            chips={tax.topics.map((t) => ({ id: t.id, label: t.name }))}
            selected={topics}
            onToggle={(id) => setTopics((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
          />
        </fieldset>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <Button type="submit" disabled={busy || used || question.trim().length < 10 || limits.data?.available === false}>
          {busy ? "Sending…" : "Ask"}
        </Button>
        {limits.data && (
          <span className="text-sm text-ink-soft">
            {limits.data.available
              ? `${limits.data.asked_today} of ${limits.data.daily_limit} questions used today. Answers take about a minute.`
              : "The research assistant has reached this month's budget."}
          </span>
        )}
      </div>
    </form>
  );
}

function Answer({ id, onChange }: { id: string; onChange: () => void }) {
  const { data, error, reload } = useApi<Request>(`/api/research/${encodeURIComponent(id)}`);
  const [picked, setPicked] = useState<number[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [saveErr, setSaveErr] = useState<unknown>(null);
  const [rated, setRated] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const opened = useRef(false);

  // poll while the answer is being prepared
  useEffect(() => {
    if (!data || data.status === "done" || data.status === "failed") return;
    const t = setInterval(() => {
      setElapsed((e) => e + 3);
      reload();
    }, 3000);
    return () => clearInterval(t);
  }, [data, reload]);
  useEffect(() => {
    setPicked([]);
    setSaveMsg(null);
    setRated(null);
    setElapsed(0);
    opened.current = false;
  }, [id]);
  useEffect(() => {
    if (data?.status === "done") {
      onChange();
      if (!opened.current) {
        opened.current = true;
        track({ event_type: "llm_result_open", object_type: "query", object_id: id });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.status]);

  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data) return <Spinner />;

  if (data.status === "queued" || data.status === "running") {
    return (
      <div className="rounded-xl border border-line bg-surface p-6" aria-live="polite">
        <h2 className="text-xl font-bold">{data.question}</h2>
        <div className="mt-4 flex items-center gap-3 text-ink-soft">
          <span aria-hidden="true" className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-accent" />
          {data.status === "queued" ? "Waiting to start…" : "Searching trusted sources and reading what they say…"}
          {elapsed > 0 && <span className="tabular-nums">({elapsed}s)</span>}
        </div>
        <p className="mt-3 text-sm text-ink-soft">You can leave this page; you'll get a notification when the answer is ready.</p>
      </div>
    );
  }
  if (data.status === "failed") {
    return (
      <div className="rounded-xl border border-line bg-surface p-6">
        <h2 className="text-xl font-bold">{data.question}</h2>
        <p className="mt-3">The research assistant couldn't answer this time. It didn't count towards your daily limit.</p>
        <Link to={`/ask?q=${encodeURIComponent(data.question)}`} className="mt-3 inline-block font-semibold text-accent hover:underline">
          Try again
        </Link>
      </div>
    );
  }

  const cites = data.citations ?? [];
  const save = async () => {
    setSaving(true);
    setSaveErr(null);
    try {
      const r = await api.post<{ saved: number; already_in_library: number; queued: number }>(`/api/research/${id}/save`, { citations: picked });
      setSaveMsg(
        r.queued
          ? `${r.queued} source(s) will be added after tonight's library update.`
          : `${r.saved} source(s) added to the library${r.already_in_library ? `, ${r.already_in_library} already there` : ""}. An editor will review them.`,
      );
      setPicked([]);
      reload();
    } catch (e) {
      setSaveErr(e);
    } finally {
      setSaving(false);
    }
  };
  const rate = async (rating: "up" | "down") => {
    await api.post(`/api/research/${id}/rate`, { rating });
    setRated(rating);
  };

  return (
    <article className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold leading-snug">{data.question}</h2>
        <p className="mt-1 text-sm text-ink-soft">Answered {fmtDate(data.asked_at)} · {cites.length} sources</p>
      </div>
      <p role="note" className="rounded-lg bg-medium px-4 py-2 text-sm font-medium text-medium-ink">
        {data.disclaimer ?? "AI-generated summary: verify with the cited source before acting."}
      </p>
      <section className="rounded-xl border border-line bg-surface p-6">
        <h3 className="sr-only">Answer</h3>
        <AnswerText text={data.answer ?? ""} />
        {data.key_takeaways && data.key_takeaways.length > 0 && (
          <>
            <h3 className="mt-5 font-bold">Key takeaways</h3>
            <ul className="mt-2 list-disc space-y-1 pl-6">
              {data.key_takeaways.map((k) => (
                <li key={k}><AnswerText text={k} inline /></li>
              ))}
            </ul>
          </>
        )}
        {data.what_to_do && (
          <p className="mt-5 rounded-lg bg-panel px-4 py-3">
            <span className="font-semibold">What to do: </span>
            <AnswerText text={data.what_to_do} inline />
          </p>
        )}
        {data.caveats && <p className="mt-4 text-sm text-ink-soft"><span className="font-semibold">Caveats: </span>{data.caveats}</p>}
        <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
          <span className="text-ink-soft">Was this answer useful?</span>
          {rated || data.rating ? (
            <span>Thanks for the feedback.</span>
          ) : (
            <>
              <button type="button" onClick={() => rate("up")} className="rounded-lg border border-line px-3 py-1 hover:bg-panel">👍 <span className="sr-only">Useful</span></button>
              <button type="button" onClick={() => rate("down")} className="rounded-lg border border-line px-3 py-1 hover:bg-panel">👎 <span className="sr-only">Not useful</span></button>
            </>
          )}
        </div>
      </section>

      <section aria-labelledby="sources-h" className="rounded-xl border border-line bg-surface p-6">
        <h3 id="sources-h" className="text-lg font-bold">Sources</h3>
        <p className="mt-1 text-sm text-ink-soft">Tick the ones worth keeping and add them to the library for everyone.</p>
        {cites.length === 0 ? (
          <Empty>No sources were cited.</Empty>
        ) : (
          <ol className="mt-4 space-y-3">
            {cites.map((c) => (
              <li key={c.n} id={`cite-${c.n}`} className="flex gap-3 rounded-lg p-2 target:bg-accent-soft">
                {c.in_library ? (
                  <span className="mt-1 w-5 shrink-0 text-good" aria-hidden="true">✓</span>
                ) : (
                  <input
                    type="checkbox"
                    className="mt-1 h-5 w-5 shrink-0"
                    aria-label={`Save source ${c.n} to the library`}
                    checked={picked.includes(c.n)}
                    onChange={() => setPicked((p) => (p.includes(c.n) ? p.filter((x) => x !== c.n) : [...p, c.n]))}
                  />
                )}
                <div className="min-w-0">
                  <span className="mr-1 font-semibold text-ink-soft">[{c.n}]</span>
                  <a href={c.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent hover:underline">
                    {c.title}<span className="sr-only"> (opens in a new tab)</span>
                  </a>
                  <p className="text-sm text-ink-soft">
                    {[c.publisher, c.published_date && fmtDate(c.published_date)].filter(Boolean).join(" · ")}
                    {c.in_library && (
                      <>
                        {" · "}
                        <Link to={`/item/${c.in_library}?ref=search`} className="font-semibold text-good hover:underline">In the library</Link>
                      </>
                    )}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
        {saveErr ? <div className="mt-3"><ErrorNote error={saveErr} /></div> : null}
        {saveMsg && <p role="status" className="mt-3 font-semibold text-good">{saveMsg}</p>}
        {cites.some((c) => !c.in_library) && (
          <Button className="mt-4" onClick={save} disabled={!picked.length || saving}>
            {saving ? "Adding to the library…" : `Save ${picked.length || ""} selected to the library`}
          </Button>
        )}
        {saving && (
          <p role="status" className="mt-2 text-sm text-ink-soft">
            Reading each page and writing its summary; this can take up to a minute.
          </p>
        )}
      </section>
    </article>
  );
}

/** Turns "[2]" markers into links to the numbered sources. */
function AnswerText({ text, inline = false }: { text: string; inline?: boolean }) {
  const parts = useMemo(() => text.split(/(\[\d+\])/g), [text]);
  const body = parts.map((p, i) => {
    const m = p.match(/^\[(\d+)\]$/);
    return m ? (
      <sup key={i}>
        <a href={`#cite-${m[1]}`} className="font-semibold text-accent no-underline hover:underline" aria-label={`source ${m[1]}`}>
          [{m[1]}]
        </a>
      </sup>
    ) : (
      <Fragment key={i}><Explained text={p} /></Fragment>
    );
  });
  if (inline) return <>{body}</>;
  return <div className="space-y-3 text-lg leading-relaxed">{blocks(text)}</div>;
}

/** Paragraphs and "- " bullet lists, as Claude writes them. */
function blocks(text: string) {
  const out: ReactElement[] = [];
  let list: string[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) out.push(<p key={out.length}><AnswerText text={para.join(" ")} inline /></p>);
    if (list.length)
      out.push(
        <ul key={out.length} className="list-disc space-y-1 pl-6">
          {list.map((li, i) => (
            <li key={i}><AnswerText text={li} inline /></li>
          ))}
        </ul>,
      );
    para = [];
    list = [];
  };
  // a "-" that starts a line, or follows a colon mid-line, begins a bullet
  for (const raw of text.replace(/:\s+-\s/g, ":\n- ").replace(/\s+-\s(?=[A-Z])/g, "\n- ").split("\n")) {
    const line = raw.trim();
    if (!line) {
      flush();
    } else if (/^[-•]\s/.test(line)) {
      if (para.length) {
        out.push(<p key={out.length}><AnswerText text={para.join(" ")} inline /></p>);
        para = [];
      }
      list.push(line.replace(/^[-•]\s/, ""));
    } else {
      if (list.length) flush();
      para.push(line);
    }
  }
  flush();
  return out;
}
