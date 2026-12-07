import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, setCsrf } from "../api";
import { TextField } from "../components/Field";
import { Button, ErrorNote } from "../components/ui";
import { brandName, useSession } from "../session";

export default function SignIn() {
  const { me, meta, refresh } = useSession();
  const nav = useNavigate();
  const loc = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const next = (loc.state as { from?: string } | null)?.from ?? "/briefing";
  if (me) return <Navigate to={next} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ csrf_token: string }>("/api/auth/login", { email, password });
      setCsrf(r.csrf_token);
      await refresh();
      nav(next, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-3xl font-bold">Sign in</h1>
      <p className="mt-2 text-ink-soft">Welcome back to {brandName(meta)}.</p>
      <form onSubmit={submit} className="mt-8 space-y-5 rounded-xl border border-line bg-surface p-6" noValidate>
        {error ? <ErrorNote error={error} /> : null}
        <TextField label="Email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <TextField label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button type="submit" disabled={busy || !email || !password} className="w-full">
          {busy ? "Signing in…" : "Sign in"}
        </Button>
        <p className="text-sm text-ink-soft">
          Forgot your password? Ask your administrator to reset it
          {meta?.brand.support_email ? (
            <>
              {" "}
              or email <a className="text-accent underline" href={`mailto:${meta.brand.support_email}`}>{meta.brand.support_email}</a>
            </>
          ) : null}
          .
        </p>
      </form>
      <p className="mt-6 text-center">
        New here?{" "}
        <Link to="/join" className="font-semibold text-accent hover:underline">
          Join as a member
        </Link>
      </p>
    </div>
  );
}
