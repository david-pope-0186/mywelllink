// Thin client for the Python API. Cookies carry the sign-in; every change (POST/PUT/DELETE)
// also sends the CSRF token the API handed out at sign-in.

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

let csrfToken: string | null = null;
export function setCsrf(token: string | null) {
  csrfToken = token;
}
function csrfFromCookie(): string | null {
  const m = document.cookie.match(/(?:^|;\s*)llh_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

type Params = Record<string, string | number | boolean | string[] | undefined | null>;

export function qs(params: Params = {}): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (Array.isArray(v)) v.forEach((x) => u.append(k, x));
    else u.append(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const t = csrfToken ?? csrfFromCookie();
    if (t) headers["X-CSRF-Token"] = t;
  }
  const res = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText || "Something went wrong.";
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    if (res.status === 503) msg = "The service is busy for a moment. Please try again.";
    throw new ApiError(res.status, msg);
  }
  const type = res.headers.get("content-type") || "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T>(path: string, params?: Params) => request<T>("GET", path + qs(params)),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  del: <T>(path: string) => request<T>("DELETE", path),
};

/** Record something only the browser knows (page views, outbound clicks). Never throws. */
export function track(event: ActivityEvent) {
  api.post("/api/me/activity", event).catch(() => undefined);
}

// ---- types (mirror app/api/serialize.py) ------------------------------------------------
export type Impact = "High" | "Medium" | "Low";
export interface Ref {
  id: string;
  name: string;
}
export interface Why {
  score: number;
  reasons: string[];
  parts: Record<string, number>;
}
export interface ResourceCard {
  id: string;
  title: string;
  url: string | null;
  publisher: string | null;
  source: Ref | null;
  type: { id: string; name: string; group: string | null } | null;
  published_at: string | null;
  synopsis: string | null;
  what_to_do: string | null;
  impact: Impact | null;
  jurisdiction: string | null;
  status: string | null;
  topics: Ref[];
  access: string | null;
  reading_time_min: number | null;
  featured: boolean;
  is_new: boolean;
  new_for_you: boolean;
  also_reported_by: number;
  needs_review: boolean;
  why?: Why;
  next_deadline?: string | null;
  ref?: string;
  policy?: PolicyFields | null;
}
export interface PolicyFields {
  policy_id: string;
  agency: string | null;
  docket_id: string | null;
  rule_stage: string | null;
  status: string | null;
  comment_deadline: string | null;
  effective_date: string | null;
  compliance_date: string | null;
  what_to_do: string | null;
  jurisdiction: string | null;
  impact: Impact | null;
}
export interface DeadlineRow {
  deadline_id: string;
  type: string | null;
  due_date: string;
  description: string | null;
  jurisdiction: string | null;
  resource: { id: string; title: string; impact: Impact | null; url: string | null } | null;
}
export interface EventRow {
  event_id: string;
  title: string;
  organizer: string | null;
  kind: string | null;
  format: string | null;
  start_at: string | null;
  end_at: string | null;
  location: string | null;
  registration_url: string | null;
  cost: string | null;
  description: string | null;
}
export interface UserProfile {
  user_id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
  job_title: string | null;
  role: Ref | null;
  state: string | null;
  organization: { id: string; name: string; facility_type_id: string | null } | null;
  preferred_topics: string[];
  email_digest: string | null;
  consent_tracking: boolean;
  is_admin: boolean;
  onboarding_state: string | null;
}
export interface Me {
  csrf_token: string;
  user: UserProfile;
  first_visit: boolean;
  new_since: string;
  new_since_last_visit: number;
  unread_notifications: number;
  library: { items: number; updated_at: string | null; last_run_at: string | null; last_run_new_items: number | null };
}
export interface Meta {
  brand: {
    product_name?: string;
    tagline?: string;
    colors?: Record<string, string>;
    footer_links?: { label: string; href: string }[];
    support_email?: string;
  };
  features: Record<string, boolean>;
  signed_in: boolean;
  library: { items: number; updated_at: string | null; sources: number };
  upcoming_events: { title: string; start_at: string; format: string | null; organizer: string | null }[];
}
export interface Briefing {
  week_of: string;
  first_visit: boolean;
  first_visit_note: string | null;
  library_status: { updated_at: string | null; last_run_at: string | null; last_run_new_items: number | null };
  stats: {
    new_since_last_visit: number;
    deadlines_next_30_days: number;
    upcoming_events: number;
    unread_notifications: number;
    open_requests: number;
  };
  onboarding: { steps: { key: string; label: string; link: string; done: boolean }[]; done: number; total: number } | null;
  headlines: ResourceCard[];
  policy_watch: ResourceCard[];
  hot_this_week: ResourceCard[];
  upcoming: { deadlines: DeadlineRow[]; events: EventRow[] };
  for_your_role: ResourceCard[];
  trending_with_peers: ResourceCard[];
  new_by_topic: { id: string; name: string; count: number }[] | null;
  sponsored: { partner: string; title: string; description: string; label: string } | null;
}
export interface SignupOptions {
  roles: Ref[];
  facility_types: Ref[];
  states: string[];
  seniority: string[];
  allow_signup: boolean;
  min_password_length: number;
}
export interface ActivityEvent {
  event_type: string;
  object_type?: string;
  object_id?: string;
  page?: string;
  referrer_component?: string;
  position_in_list?: number;
  metadata?: Record<string, unknown>;
}
