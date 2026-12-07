// Members and organizations (the member record).
import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState, type FormEvent } from "react";
import { api } from "../../api";
import { DataTable } from "../../components/DataTable";
import { SelectField, TextField } from "../../components/Field";
import { Badge, Button, ErrorNote, PageTitle, Section, Spinner } from "../../components/ui";
import { stateOptions, useApi, useTaxonomy } from "../../data";
import { fmtDate, relative } from "../../format";
import { useSession } from "../../session";
import { Notice } from "./Layout";

interface User {
  user_id: string;
  name: string;
  email: string | null;
  job_title: string | null;
  role: string | null;
  role_id: string | null;
  organization: string | null;
  org_id: string | null;
  state: string | null;
  status: string;
  is_admin: boolean;
  consent_tracking: boolean;
  last_visit: string | null;
  logins: number;
  joined: string | null;
}
interface Org {
  org_id: string;
  name: string;
  facility_type_id: string | null;
  facility_type: string | null;
  bed_size_band: string | null;
  ownership: string | null;
  state: string | null;
  city: string | null;
  system_affiliation: string | null;
  ccn: string | null;
  membership_status: string | null;
  members: number;
}
const BEDS = ["<25", "25-99", "100-199", "200-399", "400+", "n/a"];
const OWN = ["nonprofit", "for_profit", "public", "government", "other"];
const MEMBERSHIP = ["prospect", "trial", "active", "lapsed", "cancelled"];
const opts = (xs: string[]) => xs.map((x) => ({ id: x, name: x.replace("_", " ") }));

export default function People() {
  const users = useApi<User[]>("/api/admin/users");
  const orgs = useApi<Org[]>("/api/admin/organizations");
  const userCols = useMemo<ColumnDef<User, unknown>[]>(
    () => [
      { id: "name", header: "Name", accessorFn: (u) => u.name, enableHiding: false, cell: ({ row }) => (
        <span><b>{row.original.name}</b>{row.original.is_admin && <> <Badge tone="accent">Admin</Badge></>}{row.original.status !== "active" && <> <Badge>{row.original.status}</Badge></>}</span>
      ) },
      { id: "email", header: "Email", accessorFn: (u) => u.email ?? "" },
      { id: "role", header: "Role", accessorFn: (u) => u.role ?? "" },
      { id: "org", header: "Organization", accessorFn: (u) => u.organization ?? "" },
      { id: "last", header: "Last visit", accessorFn: (u) => u.last_visit ?? "", cell: ({ row }) => (row.original.last_visit ? relative(row.original.last_visit) : "never") },
      { id: "logins", header: "Sign-ins", accessorFn: (u) => u.logins },
      { id: "joined", header: "Joined", accessorFn: (u) => u.joined ?? "", cell: ({ row }) => fmtDate(row.original.joined) },
    ],
    [],
  );
  const orgCols = useMemo<ColumnDef<Org, unknown>[]>(
    () => [
      { id: "name", header: "Organization", accessorFn: (o) => o.name, enableHiding: false, cell: ({ row }) => <b>{row.original.name}</b> },
      { id: "type", header: "Facility type", accessorFn: (o) => o.facility_type ?? "" },
      { id: "beds", header: "Beds", accessorFn: (o) => o.bed_size_band ?? "" },
      { id: "own", header: "Ownership", accessorFn: (o) => o.ownership ?? "" },
      { id: "state", header: "State", accessorFn: (o) => (o.state ?? "").replace("US-", "") },
      { id: "membership", header: "Membership", accessorFn: (o) => o.membership_status ?? "" },
      { id: "members", header: "Members", accessorFn: (o) => o.members },
    ],
    [],
  );
  return (
    <div>
      <PageTitle title="Members" subtitle="People and organizations. Suspending someone signs them out everywhere at once." />
      <details className="mb-6 rounded-xl border border-line bg-surface p-4">
        <summary className="cursor-pointer font-semibold">Add a member</summary>
        <div className="mt-4"><AddMember orgs={orgs.data ?? []} onAdded={users.reload} /></div>
      </details>
      {users.error ? <ErrorNote error={users.error} /> : null}
      {!users.data ? <Spinner /> : (
        <DataTable data={users.data} columns={userCols} caption="Members" initialSort={[{ id: "last", desc: true }]} initialHidden={["joined"]}
          renderExpanded={(u) => <UserDetail u={u} orgs={orgs.data ?? []} onSaved={users.reload} />} />
      )}
      <Section title="Organizations">
        {!orgs.data ? <Spinner /> : (
          <DataTable data={orgs.data} columns={orgCols} caption="Organizations" initialSort={[{ id: "name", desc: false }]}
            renderExpanded={(o) => <OrgForm org={o} onSaved={() => { orgs.reload(); users.reload(); }} />} />
        )}
        <details className="mt-4 rounded-xl border border-line bg-surface p-4">
          <summary className="cursor-pointer font-semibold">Add an organization</summary>
          <div className="mt-4"><OrgForm onSaved={orgs.reload} /></div>
        </details>
      </Section>
    </div>
  );
}

/** Invitation-only sign-up: create the account and pass on the one-off password privately. */
function AddMember({ orgs, onAdded }: { orgs: Org[]; onAdded: () => void }) {
  const tax = useTaxonomy();
  const empty = { email: "", first_name: "", last_name: "", job_title: "", role_id: "", org_id: "", is_admin: false };
  const [f, setF] = useState(empty);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      const r = await api.post<{ temporary_password: string; note: string }>("/api/admin/users", {
        ...f, job_title: f.job_title || null, role_id: f.role_id || null, org_id: f.org_id || null });
      setMsg(`Account created for ${f.email}. One-off password: ${r.temporary_password}. ${r.note}`);
      setF(empty);
      onAdded();
    } catch (e2) {
      setErr(e2);
    }
  };
  return (
    <form onSubmit={submit} className="grid max-w-3xl gap-3 sm:grid-cols-2">
      <TextField label="First name" value={f.first_name} onChange={set("first_name")} required />
      <TextField label="Last name" value={f.last_name} onChange={set("last_name")} required />
      <TextField label="Work email" type="email" value={f.email} onChange={set("email")} required />
      <TextField label="Job title" value={f.job_title} onChange={set("job_title")} />
      <SelectField label="Role" options={tax?.roles ?? []} value={f.role_id} onChange={set("role_id")} />
      <SelectField label="Organization" options={orgs.map((o) => ({ id: o.org_id, name: o.name }))} value={f.org_id} onChange={set("org_id")}
        placeholder="Choose (add new ones under Organizations)" />
      <label className="flex items-center gap-2 font-semibold sm:col-span-2">
        <input type="checkbox" className="h-5 w-5" checked={f.is_admin} onChange={(e) => setF({ ...f, is_admin: e.target.checked })} />
        Administrator
      </label>
      <div className="space-y-2 sm:col-span-2">
        {err ? <ErrorNote error={err} /> : null}
        {msg && <Notice>{msg}</Notice>}
        <Button type="submit">Create account</Button>
      </div>
    </form>
  );
}

function UserDetail({ u, orgs, onSaved }: { u: User; orgs: Org[]; onSaved: () => void }) {
  const tax = useTaxonomy();
  const { me } = useSession();
  const [role, setRole] = useState(u.role_id ?? "");
  const [org, setOrg] = useState(u.org_id ?? "");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const self = me?.user.user_id === u.user_id;
  const put = async (body: Record<string, unknown>, done: string) => {
    setErr(null);
    setMsg(null);
    try {
      await api.put(`/api/admin/users/${u.user_id}`, body);
      setMsg(done);
      onSaved();
    } catch (e) {
      setErr(e);
    }
  };
  const reset = async () => {
    if (!confirm(`Set a new one-off password for ${u.name}? Their current password stops working and they are signed out.`)) return;
    try {
      const r = await api.post<{ temporary_password: string; note: string }>(`/api/admin/users/${u.user_id}/reset-password`);
      setMsg(`New password: ${r.temporary_password}. ${r.note}`);
    } catch (e) {
      setErr(e);
    }
  };
  return (
    <div className="max-w-3xl space-y-4">
      <p className="text-sm text-ink-soft">{u.job_title ?? "No job title"} · {u.state?.replace("US-", "") ?? "no state"} · activity tracking {u.consent_tracking ? "on" : "off"}</p>
      <div className="grid gap-3 sm:grid-cols-3 sm:items-end">
        <SelectField label="Role" options={tax?.roles ?? []} value={role} onChange={(e) => setRole(e.target.value)} />
        <SelectField label="Organization" options={orgs.map((o) => ({ id: o.org_id, name: o.name }))} value={org} onChange={(e) => setOrg(e.target.value)} />
        <Button variant="secondary" onClick={() => put({ role_id: role || null, org_id: org || null }, "Saved.")}>Save</Button>
      </div>
      <div className="flex flex-wrap gap-2">
        {!self && (u.status === "active"
          ? <Button variant="secondary" onClick={() => put({ status: "suspended" }, "Suspended and signed out.")}>Suspend</Button>
          : <Button variant="secondary" onClick={() => put({ status: "active" }, "Reactivated.")}>Reactivate</Button>)}
        {!self && <Button variant="secondary" onClick={() => put({ is_admin: !u.is_admin }, u.is_admin ? "No longer an administrator." : "Now an administrator.")}>{u.is_admin ? "Remove admin" : "Make admin"}</Button>}
        <Button variant="secondary" onClick={reset}>Reset password</Button>
      </div>
      {err ? <ErrorNote error={err} /> : null}
      {msg && <Notice>{msg}</Notice>}
    </div>
  );
}

/** The CMS Certification Number links an organization to its hospital's peer benchmarks. */
function CcnField({ value, onChange, state, name }: { value: string; onChange: (v: string) => void; state: string; name: string }) {
  const [found, setFound] = useState<{ ccn: string; name: string; city: string | null; state: string | null; beds: number | null }[] | null>(null);
  const look = async () => {
    setFound(await api.get("/api/benchmarks/hospitals", { q: name, state: state ? state.replace("US-", "") : undefined }));
  };
  return (
    <div className="sm:col-span-2">
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1">
          <TextField label="CMS hospital number (CCN)" value={value} onChange={(e) => onChange(e.target.value.trim())}
            hint="Links this organization to its own figures on Reports & Benchmarks." />
        </div>
        <Button type="button" variant="secondary" onClick={look} disabled={name.trim().length < 3}>Find by name</Button>
      </div>
      {found && (found.length ? (
        <ul className="mt-2 max-h-48 overflow-auto rounded-lg border border-line">
          {found.map((h) => (
            <li key={h.ccn}>
              <button type="button" className="block w-full px-3 py-2 text-left text-sm hover:bg-panel" onClick={() => { onChange(h.ccn); setFound(null); }}>
                <b>{h.name}</b> · {h.city}, {h.state} · {h.beds ?? "?"} beds · {h.ccn}
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="mt-1 text-sm text-ink-soft">No match with a full-year cost report; try fewer words.</p>)}
    </div>
  );
}

function OrgForm({ org, onSaved }: { org?: Org; onSaved: () => void }) {
  const tax = useTaxonomy();
  const [f, setF] = useState({
    name: org?.name ?? "", facility_type_id: org?.facility_type_id ?? "", bed_size_band: org?.bed_size_band ?? "",
    ownership: org?.ownership ?? "", state: org?.state ?? "", city: org?.city ?? "", system_affiliation: org?.system_affiliation ?? "", ccn: org?.ccn ?? "",
    membership_status: org?.membership_status ?? "trial",
  });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    const body = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v || null]));
    try {
      if (org) await api.put(`/api/admin/organizations/${org.org_id}`, body);
      else await api.post("/api/admin/organizations", body);
      setMsg("Saved.");
      onSaved();
    } catch (e2) {
      setErr(e2);
    }
  };
  return (
    <form onSubmit={submit} className="grid max-w-3xl gap-3 sm:grid-cols-2">
      <TextField label="Name" value={f.name} onChange={set("name")} required />
      <SelectField label="Facility type" options={tax?.facility_types ?? []} value={f.facility_type_id} onChange={set("facility_type_id")} />
      <SelectField label="Bed size" options={opts(BEDS)} value={f.bed_size_band} onChange={set("bed_size_band")} />
      <SelectField label="Ownership" options={opts(OWN)} value={f.ownership} onChange={set("ownership")} />
      <SelectField label="State" options={stateOptions(tax)} value={f.state} onChange={set("state")} />
      <TextField label="City" value={f.city} onChange={set("city")} />
      <TextField label="Health system" value={f.system_affiliation} onChange={set("system_affiliation")} />
      <CcnField value={f.ccn} onChange={(v) => setF({ ...f, ccn: v })} state={f.state} name={f.name} />
      <SelectField label="Membership" options={opts(MEMBERSHIP)} value={f.membership_status} onChange={set("membership_status")} />
      <div className="space-y-2 sm:col-span-2">
        {err ? <ErrorNote error={err} /> : null}
        {msg && <Notice>{msg}</Notice>}
        <Button type="submit">{org ? "Save organization" : "Add organization"}</Button>
      </div>
    </form>
  );
}
