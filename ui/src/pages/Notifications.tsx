import { Link } from "react-router-dom";
import { api } from "../api";
import { Button, Empty, ErrorNote, PageTitle, Spinner, cx } from "../components/ui";
import { useApi } from "../data";
import { relative } from "../format";
import { useSession } from "../session";

interface N {
  notification_id: string;
  type: string | null;
  message: string | null;
  object_type: string | null;
  object_id: string | null;
  created_at: string;
  read_at: string | null;
}
const LABEL: Record<string, string> = {
  policy_alert: "Policy alert",
  deadline: "Deadline",
  event_confirmation: "Event",
  research_done: "Research ready",
  reply: "Reply",
  item_changed: "Item updated",
  saved_search: "Saved search",
};

function linkFor(n: N): string | null {
  if (n.object_type === "resource" && n.object_id) return `/item/${n.object_id}?ref=alert`;
  if (n.object_type === "event") return "/events";
  if (n.object_type === "deadline") return "/calendar";
  if (n.type === "research_done" && n.object_id) return `/ask?r=${n.object_id}`;
  if (n.object_type === "query") return "/saved";
  return null;
}

export default function Notifications() {
  const { data, error, loading, reload } = useApi<{ unread: number; items: N[] }>("/api/me/notifications");
  const { refresh } = useSession();
  const markRead = async (n: N) => {
    if (n.read_at) return;
    await api.post(`/api/me/notifications/${n.notification_id}/read`);
    reload();
    refresh();
  };
  const markAll = async () => {
    await api.post("/api/me/notifications/read-all");
    reload();
    refresh();
  };

  return (
    <div className="max-w-3xl">
      <PageTitle title="Notifications" subtitle="Deadlines, alerts on rules you follow, and answers to your requests.">
        {data && data.unread > 0 && <Button variant="secondary" onClick={markAll}>Mark all as read</Button>}
      </PageTitle>
      {error ? <ErrorNote error={error} onRetry={reload} /> : null}
      {loading && !data && <Spinner />}
      {data && data.items.length === 0 && (
        <Empty>No notifications yet. Save a search with an alert, or follow topics in Account, and alerts will arrive here.</Empty>
      )}
      <ul className="space-y-2">
        {data?.items.map((n) => {
          const to = linkFor(n);
          const body = (
            <>
              <p className="flex items-center gap-2 text-sm font-semibold text-ink-soft">
                {!n.read_at && <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-accent" />}
                {LABEL[n.type ?? ""] ?? "Notice"} · {relative(n.created_at)}
                {!n.read_at && <span className="sr-only">(unread)</span>}
              </p>
              <p className={cx("mt-1", !n.read_at && "font-semibold")}>{n.message}</p>
            </>
          );
          return (
            <li key={n.notification_id} className={cx("rounded-xl border p-4", n.read_at ? "border-line bg-surface" : "border-accent bg-accent-soft")}>
              {to ? (
                <Link to={to} onClick={() => markRead(n)} className="block hover:underline">{body}</Link>
              ) : (
                <button type="button" onClick={() => markRead(n)} className="block w-full text-left">{body}</button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
