// Dates and labels shown the same way on every page.

const DAY = 86_400_000;

/** Dates without a time ("2027-01-20") are calendar days, not midnight UTC. */
export function toDate(s: string | null | undefined): Date | null {
  if (!s) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    const [y, m, d] = s.split("-").map(Number);
    return new Date(y, m - 1, d);
  }
  const d = new Date(s);
  return isNaN(d.getTime()) ? null : d;
}

export function fmtDate(s: string | null | undefined, opts: Intl.DateTimeFormatOptions = {}): string {
  const d = toDate(s);
  return d ? d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", ...opts }) : "";
}

export function fmtDateTime(s: string | null | undefined): string {
  const d = toDate(s);
  return d
    ? d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
    : "";
}

export function daysUntil(s: string | null | undefined): number | null {
  const d = toDate(s);
  if (!d) return null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const t = new Date(d);
  t.setHours(0, 0, 0, 0);
  return Math.round((t.getTime() - today.getTime()) / DAY);
}

export function relative(s: string | null | undefined): string {
  const d = toDate(s);
  if (!d) return "";
  const diff = Date.now() - d.getTime();
  const h = Math.round(diff / 3_600_000);
  if (h < 1) return "just now";
  if (h < 24) return `${h} hour${h === 1 ? "" : "s"} ago`;
  const days = Math.round(diff / DAY);
  if (days < 7) return `${days} day${days === 1 ? "" : "s"} ago`;
  return fmtDate(s);
}

export function dueLabel(s: string | null | undefined): string {
  const n = daysUntil(s);
  if (n === null) return "";
  if (n < 0) return `${-n} day${n === -1 ? "" : "s"} ago`;
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  return `in ${n} days`;
}

export function stateLabel(j: string | null | undefined): string {
  if (!j) return "";
  if (j === "US-Federal") return "Federal";
  return j.replace(/^US-/, "");
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? word : many}`;
}
