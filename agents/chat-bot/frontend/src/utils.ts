// Small display helpers: initials, dates, grouping, and request ids.
import type { Thread } from "./types";

// One/two-letter avatar text from a name or email.
export function initials(name: string, email: string): string {
  const source = (name || email || "U").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

// Friendly first name for greetings.
export function firstName(name: string, email: string): string {
  const cleaned = (name || "").trim();
  if (cleaned) return cleaned.split(/\s+/)[0];
  return (email.split("@")[0] || "there").replace(/[._-]+/g, " ");
}

// Message time like 10:24 AM.
export function formatClock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

// Sidebar bucket label: Today / Yesterday / This week / Older.
export function formatThreadDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDate = new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate(),
  ).getTime();
  const diffDays = Math.round((startOfToday - startOfDate) / 86400000);
  if (diffDays <= 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) return "This week";
  return "Older";
}

export interface ThreadGroup {
  label: string;
  items: Thread[];
}

// Bucket threads into those date groups for the sidebar.
export function groupThreads(threads: Thread[]): ThreadGroup[] {
  const order = ["Today", "Yesterday", "This week", "Older"];
  const buckets = new Map<string, Thread[]>();
  for (const label of order) buckets.set(label, []);
  for (const thread of threads) {
    const label = formatThreadDate(thread.updated_at);
    const bucket = buckets.get(label) ?? buckets.get("Older")!;
    bucket.push(thread);
  }
  return order
    .map((label) => ({ label, items: buckets.get(label) ?? [] }))
    .filter((group) => group.items.length > 0);
}

// Fresh idempotency key for each message/action submit.
export function makeRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

// Title-case a name out of an email local-part.
export function friendlyNameFromEmail(email: string): string {
  const local = (email.split("@")[0] || "User").replace(/[._-]+/g, " ");
  return local.replace(/\b\w/g, (letter) => letter.toUpperCase());
}
