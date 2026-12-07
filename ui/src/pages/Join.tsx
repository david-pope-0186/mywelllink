// Join form: captures what personalizes the briefing (role, facility type, state).
import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, setCsrf, type SignupOptions } from "../api";
import { SelectField, TextField } from "../components/Field";
import { Button, ErrorNote, Spinner } from "../components/ui";
import { brandName, useSession } from "../session";

export default function Join() {
  const { me, meta, refresh } = useSession();
  const nav = useNavigate();
  const [opts, setOpts] = useState<SignupOptions | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({
    first_name: "",
    last_name: "",
    email: "",
    password: "",
    job_title: "",
    role_id: "",
    organization: "",
    facility_type_id: "",
    state: "",
    consent_tracking: false, // never pre-ticked
  });
  useEffect(() => {
    api.get<SignupOptions>("/api/auth/signup-options").then(setOpts).catch(setError);
  }, []);
  if (me) return <Navigate to="/briefing" replace />;
  if (!opts) return error ? <ErrorNote error={error} /> : <Spinner />;
  if (!opts.allow_signup)
    return (
      <div className="mx-auto max-w-lg">
        <h1 className="text-3xl font-bold">Membership is by invitation</h1>
        <p className="mt-3 text-ink-soft">Ask your organization's administrator for an account.</p>
      </div>
    );

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === "" ? null : v]));
      const r = await api.post<{ csrf_token: string }>("/api/auth/signup", body);
      setCsrf(r.csrf_token);
      await refresh();
      nav("/briefing", { replace: true });
    } catch (err) {
      setError(err);
      window.scrollTo(0, 0);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl">
      <h1 className="text-3xl font-bold">Join {brandName(meta)}</h1>
      <p className="mt-2 text-ink-soft">Your role, facility type and state decide what your weekly briefing puts first. You can change them later.</p>
      <form onSubmit={submit} className="mt-8 space-y-6 rounded-xl border border-line bg-surface p-6">
        {error ? <ErrorNote error={error} /> : null}
        <fieldset className="grid gap-5 sm:grid-cols-2">
          <legend className="mb-2 text-lg font-bold">About you</legend>
          <TextField label="First name" required autoComplete="given-name" value={f.first_name} onChange={set("first_name")} />
          <TextField label="Last name" required autoComplete="family-name" value={f.last_name} onChange={set("last_name")} />
          <TextField label="Job title" autoComplete="organization-title" value={f.job_title} onChange={set("job_title")} />
          <SelectField label="Your role" options={opts.roles} value={f.role_id} onChange={set("role_id")} placeholder="Choose the closest" />
        </fieldset>
        <fieldset className="grid gap-5 sm:grid-cols-2">
          <legend className="mb-2 text-lg font-bold">Your organization</legend>
          <div className="sm:col-span-2">
            <TextField label="Organization" autoComplete="organization" value={f.organization} onChange={set("organization")} />
          </div>
          <SelectField label="Facility type" options={opts.facility_types} value={f.facility_type_id} onChange={set("facility_type_id")} />
          <SelectField label="State" options={opts.states.map((s) => ({ id: s, name: s }))} value={f.state} onChange={set("state")} />
        </fieldset>
        <fieldset className="grid gap-5">
          <legend className="mb-2 text-lg font-bold">Sign-in</legend>
          <TextField label="Work email" type="email" required autoComplete="email" value={f.email} onChange={set("email")} />
          <TextField
            label="Password"
            type="password"
            required
            autoComplete="new-password"
            minLength={opts.min_password_length}
            value={f.password}
            onChange={set("password")}
            hint={`At least ${opts.min_password_length} characters. A short phrase is easiest to remember.`}
          />
        </fieldset>
        <div className="rounded-lg bg-panel p-4">
          <label className="flex items-start gap-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5"
              checked={f.consent_tracking}
              onChange={(e) => setF({ ...f, consent_tracking: e.target.checked })}
            />
            <span>
              <span className="font-semibold">Use what I read to improve my briefing.</span>
              <span className="block text-sm text-ink-soft">
                We record which items you open, save and search for, to rank your briefing and to see what members find useful. Turn
                this off at any time in Account. Sign-ins are always recorded for security.
              </span>
            </span>
          </label>
        </div>
        <Button type="submit" disabled={busy} className="w-full sm:w-auto">
          {busy ? "Creating your account…" : "Create my account"}
        </Button>
        <p className="text-sm text-ink-soft">
          By joining you agree to the <Link className="underline" to="/terms">terms of use</Link> and the{" "}
          <Link className="underline" to="/privacy">privacy notice</Link>. Never enter patient information.
        </p>
      </form>
    </div>
  );
}
