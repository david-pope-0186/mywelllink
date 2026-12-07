// Account & Preferences (PLAN 7.3): profile, topics followed, email, privacy, password,
// download my data, delete my account.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, setCsrf, type UserProfile } from "../api";
import { SelectField, TextField } from "../components/Field";
import { Button, ErrorNote, PageTitle, Spinner } from "../components/ui";
import { stateOptions, useApi, useTaxonomy, type Taxonomy } from "../data";
import { useSession } from "../session";

type Profile = UserProfile & { followed_states: string[]; alert_channels: string[]; seniority: string | null; timezone: string | null };

export default function Account() {
  const { data, error, reload, setData } = useApi<Profile>("/api/me/preferences");
  const tax = useTaxonomy();
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data || !tax) return <Spinner />;
  return (
    <div className="max-w-3xl">
      <PageTitle title="Account & preferences" subtitle={data.email} />
      <nav aria-label="On this page" className="mb-8 flex flex-wrap gap-x-5 gap-y-2 text-sm font-semibold text-accent">
        {[["profile", "Profile"], ["topics", "Topics"], ["emails", "Email & alerts"], ["privacy", "Privacy"], ["password", "Password"]].map(([id, l]) => (
          <a key={id} href={`#${id}`} className="hover:underline">{l}</a>
        ))}
      </nav>
      <div className="space-y-8">
        <ProfileForm p={data} onSaved={setData} tax={tax} />
        <TopicsForm p={data} onSaved={setData} tax={tax} />
        <EmailForm p={data} onSaved={setData} />
        <PrivacyForm p={data} onSaved={setData} />
        <PasswordForm />
      </div>
    </div>
  );
}

function Block({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-6 rounded-xl border border-line bg-surface p-6">
      <h2 id={`${id}-h`} className="mb-4 text-xl font-bold">{title}</h2>
      {children}
    </section>
  );
}

function useSave(onSaved: (p: Profile) => void) {
  const { refresh } = useSession();
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const save = async (body: Record<string, unknown>, msg = "Saved.") => {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const p = await api.put<Profile>("/api/me/preferences", body);
      onSaved(p);
      setStatus(msg);
      refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const feedback = (
    <>
      {error ? <ErrorNote error={error} /> : null}
      {status && <p role="status" className="text-sm font-semibold text-good">{status}</p>}
    </>
  );
  return { save, busy, feedback };
}

function ProfileForm({ p, onSaved, tax }: { p: Profile; onSaved: (p: Profile) => void; tax: Taxonomy }) {
  const { save, busy, feedback } = useSave(onSaved);
  const [f, setF] = useState({ first_name: p.first_name ?? "", last_name: p.last_name ?? "", job_title: p.job_title ?? "", role_id: p.role?.id ?? "", state: p.state ?? "" });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <Block id="profile" title="Profile">
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save({ ...f, role_id: f.role_id || null, state: f.state || null }, "Profile saved. Your briefing will reflect any change.");
        }}
        className="grid gap-5 sm:grid-cols-2"
      >
        <TextField label="First name" value={f.first_name} onChange={set("first_name")} autoComplete="given-name" />
        <TextField label="Last name" value={f.last_name} onChange={set("last_name")} autoComplete="family-name" />
        <TextField label="Job title" value={f.job_title} onChange={set("job_title")} autoComplete="organization-title" />
        <SelectField label="Role" options={tax.roles} value={f.role_id} onChange={set("role_id")} />
        <SelectField label="State" options={stateOptions(tax)} value={f.state} onChange={set("state")} />
        <div className="flex items-end">
          <p className="text-sm text-ink-soft">Organization: {p.organization?.name ?? "—"} (ask an administrator to change it)</p>
        </div>
        <div className="space-y-2 sm:col-span-2">
          {feedback}
          <Button type="submit" disabled={busy}>Save profile</Button>
        </div>
      </form>
    </Block>
  );
}

function TopicsForm({ p, onSaved, tax }: { p: Profile; onSaved: (p: Profile) => void; tax: Taxonomy }) {
  const { save, busy, feedback } = useSave(onSaved);
  const [sel, setSel] = useState<string[]>(p.preferred_topics);
  const [states, setStates] = useState<string[]>(p.followed_states);
  useEffect(() => setSel(p.preferred_topics), [p.preferred_topics]);
  const flip = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <Block id="topics" title="Topics you follow">
      <p className="mb-4 text-ink-soft">Your briefing puts these first. Following a main topic includes all of its sub-topics; pick sub-topics to narrow it.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save({ preferred_topics: sel, followed_states: states }, "Topics saved.");
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {tax.topics.map((t) => (
            <fieldset key={t.id} className="rounded-lg border border-line p-3">
              <legend className="sr-only">{t.name}</legend>
              <label className="flex min-h-9 items-center gap-2 font-semibold">
                <input type="checkbox" className="h-5 w-5" checked={sel.includes(t.id)} onChange={() => flip(t.id)} />
                {t.name}
              </label>
              <details className="mt-1">
                <summary className="cursor-pointer text-sm text-accent">Sub-topics{t.children.some((c) => sel.includes(c.id)) ? ` (${t.children.filter((c) => sel.includes(c.id)).length} chosen)` : ""}</summary>
                <div className="mt-2 space-y-1 pl-2">
                  {t.children.map((c) => (
                    <label key={c.id} className="flex min-h-8 items-start gap-2 text-sm">
                      <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={sel.includes(c.id)} onChange={() => flip(c.id)} />
                      {c.name}
                    </label>
                  ))}
                </div>
              </details>
            </fieldset>
          ))}
        </div>
        <div className="mt-5">
          <label htmlFor="states" className="font-semibold">Other states to follow</label>
          <p className="text-sm text-ink-soft">Hold Ctrl (or Cmd) to choose several. Your own state is always included.</p>
          <select
            id="states"
            multiple
            size={6}
            value={states}
            onChange={(e) => setStates([...e.target.selectedOptions].map((o) => o.value))}
            className="mt-1 block w-full max-w-xs rounded-lg border border-line bg-surface p-2"
          >
            {stateOptions(tax).map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        </div>
        <div className="mt-5 space-y-2">
          {feedback}
          <Button type="submit" disabled={busy}>Save topics</Button>
        </div>
      </form>
    </Block>
  );
}

function EmailForm({ p, onSaved }: { p: Profile; onSaved: (p: Profile) => void }) {
  const { save, busy, feedback } = useSave(onSaved);
  const [digest, setDigest] = useState(p.email_digest ?? "weekly");
  const [channels, setChannels] = useState<string[]>(p.alert_channels.length ? p.alert_channels : ["in_app"]);
  const flip = (c: string) => setChannels((s) => (s.includes(c) ? s.filter((x) => x !== c) : [...s, c]));
  return (
    <Block id="emails" title="Email & alerts">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const body: Record<string, unknown> = { email_digest: digest, alert_channels: channels };
          if (!p.onboarding_state || p.onboarding_state === "new") body.onboarding_state = "emails_chosen";
          save(body, "Email choices saved.");
        }}
        className="space-y-5"
      >
        <fieldset>
          <legend className="font-semibold">Briefing email</legend>
          <div className="mt-2 space-y-1">
            {[["daily", "Every weekday morning"], ["weekly", "Monday mornings"], ["off", "Don't email me a briefing"]].map(([v, l]) => (
              <label key={v} className="flex min-h-9 items-center gap-2">
                <input type="radio" name="digest" className="h-5 w-5" checked={digest === v} onChange={() => setDigest(v)} />
                {l}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="font-semibold">Send alerts</legend>
          <div className="mt-2 space-y-1">
            {[["in_app", "In the app (the bell)"], ["email", "By email"]].map(([v, l]) => (
              <label key={v} className="flex min-h-9 items-center gap-2">
                <input type="checkbox" className="h-5 w-5" checked={channels.includes(v)} onChange={() => flip(v)} />
                {l}
              </label>
            ))}
          </div>
        </fieldset>
        {feedback}
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" disabled={busy}>Save email choices</Button>
          <a href="/api/me/email-preview" target="_blank" rel="noopener" className="font-semibold text-accent hover:underline">
            Preview my briefing email<span className="sr-only"> (opens in a new tab)</span>
          </a>
        </div>
      </form>
    </Block>
  );
}

function PrivacyForm({ p, onSaved }: { p: Profile; onSaved: (p: Profile) => void }) {
  const { save, busy, feedback } = useSave(onSaved);
  const { signOut } = useSession();
  const nav = useNavigate();
  const [confirmText, setConfirmText] = useState("");
  const [error, setError] = useState<unknown>(null);
  const del = async () => {
    try {
      await api.post("/api/me/delete-account", { confirm: "DELETE" });
      setCsrf(null);
      await signOut().catch(() => undefined);
      nav("/", { replace: true });
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Block id="privacy" title="Privacy">
      <div className="space-y-6">
        <div>
          <label className="flex items-start gap-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5"
              checked={p.consent_tracking}
              disabled={busy}
              onChange={(e) => save({ consent_tracking: e.target.checked }, e.target.checked ? "Thanks. What you read will now shape your briefing." : "Turned off. We'll stop recording what you open and search.")}
            />
            <span>
              <span className="font-semibold">Use what I read to improve my briefing</span>
              <span className="block text-sm text-ink-soft">Records which items you open, save and search for. Sign-ins are always recorded for security.</span>
            </span>
          </label>
          <div className="mt-2">{feedback}</div>
        </div>
        <div>
          <h3 className="font-semibold">Your data</h3>
          <p className="text-sm text-ink-soft">Everything we hold about you, as a file.</p>
          <a href="/api/me/data" className="mt-2 inline-flex min-h-11 items-center rounded-lg border border-line px-4 font-semibold hover:bg-panel">
            Download my data
          </a>
        </div>
        <div className="rounded-lg border border-high p-4">
          <h3 className="font-semibold text-high-ink">Delete my account</h3>
          <p className="mt-1 text-sm">
            This removes your profile, saved items, lists, searches and notifications, and signs you out. It can't be undone. Records of what was read are kept
            only without your name, for totals.
          </p>
          {error ? <ErrorNote error={error} /> : null}
          <label htmlFor="confirm-del" className="mt-3 block text-sm font-semibold">Type DELETE to confirm</label>
          <div className="mt-1 flex flex-wrap gap-2">
            <input id="confirm-del" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} className="min-h-11 rounded-lg border border-line bg-surface px-3" autoComplete="off" />
            <Button variant="secondary" disabled={confirmText !== "DELETE"} onClick={del} className="border-high text-high-ink">
              Delete my account
            </Button>
          </div>
        </div>
      </div>
    </Block>
  );
}

function PasswordForm() {
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatus(null);
    try {
      const r = await api.post<{ csrf_token: string }>("/api/auth/password", { current_password: cur, new_password: next });
      setCsrf(r.csrf_token);
      setCur("");
      setNext("");
      setStatus("Password changed. You've been signed out everywhere else.");
    } catch (err) {
      setError(err);
    }
  };
  return (
    <Block id="password" title="Password">
      <form onSubmit={submit} className="grid max-w-md gap-4">
        <TextField label="Current password" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required />
        <TextField label="New password" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required hint="At least 10 characters." />
        {error ? <ErrorNote error={error} /> : null}
        {status && <p role="status" className="text-sm font-semibold text-good">{status}</p>}
        <Button type="submit" disabled={!cur || !next}>Change password</Button>
      </form>
    </Block>
  );
}
