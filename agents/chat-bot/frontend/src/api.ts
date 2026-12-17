// Browser API client: auth, threads, actions, and the SSE stream reader.
import type {
  ActionResponse,
  AlertCheckResult,
  AlertItem,
  AttachmentInfo,
  AuthResponse,
  GeneratedFilePreview,
  MemoryInfo,
  Message,
  MessageListResponse,
  StreamCallbacks,
  Thread,
  ThreadListResponse,
  UsageStats,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

let csrfToken = "";

// Remember the CSRF token so write requests can send it.
export function setCsrfToken(token: string): void {
  csrfToken = token;
}

// Read back the stored CSRF token.
export function getCsrfToken(): string {
  return csrfToken;
}

// Pull a readable message out of an error response.
async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    const detail = (body as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return "";
        })
        .filter(Boolean);
      if (messages.length) return messages.join(" ");
    }
  } catch {
    // Fall through to the generic status message.
  }
  if (response.status === 429) return "Too many requests. Please slow down and try again.";
  return response.statusText || "Something went wrong. Please try again.";
}

// One fetch wrapper: credentials, CSRF header, and error handling.
async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD"].includes(method) && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
  });
  if (!response.ok) {
    throw new ApiError(response.status, await errorDetail(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

// Create an account and start a session.
export async function signUp(
  name: string,
  email: string,
  password: string,
): Promise<AuthResponse> {
  const body = await apiFetch<AuthResponse>("/api/auth/sign-up", {
    method: "POST",
    body: JSON.stringify({ name: name.trim() || undefined, email, password }),
  });
  setCsrfToken(body.csrf_token);
  return body;
}

// Sign in and start a session.
export async function signIn(email: string, password: string): Promise<AuthResponse> {
  const body = await apiFetch<AuthResponse>("/api/auth/sign-in", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setCsrfToken(body.csrf_token);
  return body;
}

// End the session on the server and locally.
export async function signOut(): Promise<void> {
  try {
    await apiFetch<{ ok: boolean }>("/api/auth/sign-out", { method: "POST" });
  } finally {
    setCsrfToken("");
  }
}

// Check for an existing session on page load.
export async function fetchMe(): Promise<AuthResponse> {
  const body = await apiFetch<AuthResponse>("/api/auth/me");
  setCsrfToken(body.csrf_token);
  return body;
}

// Fetch one page of the signed-in user's threads.
export async function listThreads(params: {
  limit?: number;
  cursor?: string | null;
} = {}): Promise<ThreadListResponse> {
  const search = new URLSearchParams();
  if (params.limit) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  const query = search.toString();
  return apiFetch<ThreadListResponse>(`/api/threads${query ? `?${query}` : ""}`);
}

// Start a new empty thread on the server.
export async function createThread(title?: string): Promise<Thread> {
  return apiFetch<Thread>("/api/threads", {
    method: "POST",
    body: JSON.stringify({ title: title?.trim() || null }),
  });
}

// Fetch one thread's metadata (and summary version).
export async function getThread(threadId: string): Promise<Thread> {
  return apiFetch<Thread>(`/api/threads/${encodeURIComponent(threadId)}`);
}

// Archive a thread on the server.
export async function deleteThread(threadId: string): Promise<void> {
  await apiFetch<void>(`/api/threads/${encodeURIComponent(threadId)}`, {
    method: "DELETE",
  });
}

// Fetch a page of a thread's messages.
export async function listMessages(
  threadId: string,
  params: { limit?: number; cursor?: string | null } = {},
): Promise<MessageListResponse> {
  const search = new URLSearchParams();
  if (params.limit) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  const query = search.toString();
  return apiFetch<MessageListResponse>(
    `/api/threads/${encodeURIComponent(threadId)}/messages${query ? `?${query}` : ""}`,
  );
}

// Send a validated card click back to the server.
export async function submitAction(
  threadId: string,
  payload: {
    message_id: string;
    request_id: string;
    action: { name: string; context: Record<string, unknown> };
  },
): Promise<ActionResponse> {
  return apiFetch<ActionResponse>(
    `/api/threads/${encodeURIComponent(threadId)}/actions`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// Parse one SSE block into an event name + JSON data.
function parseSseBlock(
  block: string,
  callbacks: StreamCallbacks,
): void {
  let eventName = "message";
  const dataLines: string[] = [];
  for (const rawLine of block.split("\n")) {
    const line = rawLine.trimEnd();
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).replace(/^ /, ""));
    }
  }
  if (!dataLines.length) return;
  const raw = dataLines.join("\n");
  let data: Record<string, unknown>;
  try {
    data = JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return;
  }
  callbacks.onEvent(eventName, data);
}

// POST a message and consume the SSE reply stream chunk by chunk.
// Save or clear a thumb rating on one assistant message.
export async function setMessageFeedback(
  threadId: string,
  messageId: string,
  rating: "up" | "down" | null,
): Promise<Message> {
  return apiFetch<Message>(
    `/api/threads/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/feedback`,
    { method: "PATCH", body: JSON.stringify({ rating }) },
  );
}

// Fetch the signed-in user's global memory summary.
export async function fetchMemory(): Promise<MemoryInfo> {
  return apiFetch<MemoryInfo>("/api/memory");
}

// Replace the global summary from the memory panel.
export async function patchMemory(globalSummary: string): Promise<MemoryInfo> {
  return apiFetch<MemoryInfo>("/api/memory", {
    method: "PATCH",
    body: JSON.stringify({ global_summary: globalSummary }),
  });
}

// Replace one thread's summary from the memory panel.
export async function patchThreadSummary(
  threadId: string,
  summary: string,
): Promise<Thread> {
  return apiFetch<Thread>(`/api/threads/${encodeURIComponent(threadId)}/summary`, {
    method: "PATCH",
    body: JSON.stringify({ summary }),
  });
}

// List saved search alerts for the alerts panel.
export async function listAlerts(): Promise<AlertItem[]> {
  return apiFetch<AlertItem[]>("/api/alerts");
}

// Create a saved search alert.
export async function createAlert(payload: {
  query: string;
  location?: string;
  time_range?: string;
}): Promise<AlertItem> {
  return apiFetch<AlertItem>("/api/alerts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// Delete one saved alert.
export async function deleteAlert(alertId: string): Promise<void> {
  await apiFetch<void>(`/api/alerts/${encodeURIComponent(alertId)}`, {
    method: "DELETE",
  });
}

// Re-run an alert now and return only previously-unseen results.
export async function checkAlert(alertId: string): Promise<AlertCheckResult> {
  return apiFetch<AlertCheckResult>(
    `/api/alerts/${encodeURIComponent(alertId)}/check`,
    { method: "POST", body: "{}" },
  );
}

// Upload a file to a thread so its text can be used as context.
export async function uploadAttachment(
  threadId: string,
  file: File,
): Promise<AttachmentInfo> {
  const form = new FormData();
  form.append("file", file);
  const headers = new Headers();
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(
    `/api/threads/${encodeURIComponent(threadId)}/attachments`,
    { method: "POST", headers, credentials: "same-origin", body: form },
  );
  if (!response.ok) {
    throw new ApiError(response.status, await errorDetail(response));
  }
  return (await response.json()) as AttachmentInfo;
}

// Fetch structured preview content for a generated file's artifact window.
export async function fetchGeneratedFilePreview(
  threadId: string,
  messageId: string,
  fileId: string,
): Promise<GeneratedFilePreview> {
  return apiFetch<GeneratedFilePreview>(
    `/api/threads/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/files/${encodeURIComponent(fileId)}/preview`,
  );
}

// Fetch aggregate usage numbers for the stats panel.
export async function fetchStats(): Promise<UsageStats> {
  return apiFetch<UsageStats>("/api/stats");
}

export async function streamChat(
  threadId: string,
  payload: { content: string; request_id: string; attachment_id?: string },
  callbacks: StreamCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const headers = new Headers({
    Accept: "text/event-stream",
    "Content-Type": "application/json",
  });
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(
    `/api/threads/${encodeURIComponent(threadId)}/messages/stream`,
    {
      method: "POST",
      headers,
      credentials: "same-origin",
      body: JSON.stringify(payload),
      signal,
    },
  );
  if (!response.ok) {
    throw new ApiError(response.status, await errorDetail(response));
  }
  const reader = response.body?.getReader();
  if (!reader) {
    throw new ApiError(500, "Streaming is not supported in this browser.");
  }
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, "\n");
      let separator = buffer.indexOf("\n\n");
      while (separator !== -1) {
        const block = buffer.slice(0, separator);
        buffer = buffer.slice(separator + 2);
        parseSseBlock(block, callbacks);
        separator = buffer.indexOf("\n\n");
      }
    }
    buffer = (buffer + decoder.decode()).replace(/\r\n/g, "\n");
    if (buffer.trim()) {
      parseSseBlock(buffer, callbacks);
    }
  } finally {
    reader.releaseLock();
  }
}
