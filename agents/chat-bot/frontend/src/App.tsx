// Top-level state machine: session, threads, streaming, and card actions.
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ApiError,
  createThread,
  deleteThread,
  fetchMe,
  getThread,
  listMessages,
  listThreads,
  setCsrfToken,
  setMessageFeedback,
  signOut as apiSignOut,
  streamChat,
  submitAction,
  uploadAttachment,
} from "./api";
import { AuthScreen } from "./components/AuthScreen";
import { ChatView } from "./components/ChatView";
import { OrbMark } from "./components/Icons";
import { AlertsPanel, MemoryPanel, StatsPanel } from "./components/Panels";
import { Sidebar } from "./components/Sidebar";
import type {
  A2UIAction,
  AttachmentInfo,
  AuthResponse,
  GeneratedFileInfo,
  Message,
  Source,
  Thread,
  TokenUsage,
  ToolTrace,
  User,
} from "./types";
import { makeRequestId } from "./utils";

type BootState = "loading" | "auth" | "ready";


// Append streamed text into a message's last text part.
function appendDelta(message: Message, delta: string): Message {
  const parts = [...message.parts];
  const last = parts[parts.length - 1];
  if (last && last.type === "text") {
    parts[parts.length - 1] = {
      ...last,
      payload: { ...last.payload, text: String(last.payload.text ?? "") + delta },
    };
  } else {
    parts.push({ type: "text", payload: { text: delta } });
  }
  return {
    ...message,
    parts,
    content: `${message.content ?? ""}${delta}`,
  };
}

// Keep only well-formed generated-file payloads from an SSE value.
function generatedFilesFrom(value: unknown): GeneratedFileInfo[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is GeneratedFileInfo => {
    if (!item || typeof item !== "object") return false;
    const file = item as Partial<GeneratedFileInfo>;
    return (
      typeof file.file_id === "string" &&
      file.file_id.length > 0 &&
      typeof file.name === "string" &&
      file.name.trim().length > 0 &&
      typeof file.download_url === "string" &&
      file.download_url.startsWith("/api/threads/")
    );
  });
}

// Return a message with generated-file parts merged by file id.
function withGeneratedFiles(message: Message, files: GeneratedFileInfo[]): Message {
  if (!files.length) return message;
  const known = new Set<string>();
  const generatedParts: Message["parts"] = [];
  for (const part of message.parts) {
    if (part.type !== "generated_file") continue;
    const fileId = String(part.payload.file_id ?? "");
    if (fileId && !known.has(fileId)) known.add(fileId);
  }
  for (const file of files) {
    if (known.has(file.file_id)) continue;
    known.add(file.file_id);
    generatedParts.push({
      type: "generated_file",
      payload: { ...file } as Record<string, unknown>,
    });
  }
  if (!generatedParts.length) return message;
  return {
    ...message,
    parts: [
      ...message.parts.filter((part) => part.type !== "generated_file"),
      ...message.parts.filter((part) => part.type === "generated_file"),
      ...generatedParts,
    ],
  };
}

// Short sidebar title from the first message (until the server titles it).
function quickTitle(text: string): string {
  const cleaned = text.replace(/\s+/g, " ").trim();
  if (!cleaned) return "New chat";
  const words: string[] = [];
  let total = 0;
  for (const word of cleaned.split(" ")) {
    if (words.length >= 7 || total + word.length + (words.length ? 1 : 0) > 48) break;
    words.push(word);
    total += word.length + (words.length > 1 ? 1 : 0);
  }
  const title = words.join(" ").replace(/[.,!?:;-]+$/, "") || cleaned.slice(0, 48);
  return title.charAt(0).toUpperCase() + title.slice(1);
}

// Turn any thrown error into a message the user can act on.
function readableError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof TypeError) {
    return "Could not reach the server. Check that it is running and try again.";
  }
  return fallback;
}

// Owns session/thread/stream state and wires everything together.
export function App(): ReactNode {
  const [bootState, setBootState] = useState<BootState>("loading");
  const [user, setUser] = useState<User | null>(null);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [messagesCursor, setMessagesCursor] = useState<string | null>(null);
  const [hasOlder, setHasOlder] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [creatingThread, setCreatingThread] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [actionPending, setActionPending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Desktop sidebar collapse preference, remembered across visits.
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem("chatbot_sidebar_collapsed") === "1";
    } catch {
      return false;
    }
  });
  // Colour theme, remembered across visits (defaults to the system preference).
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const storedTheme = window.localStorage.getItem("chatbot_theme");
      if (storedTheme === "dark" || storedTheme === "light") return storedTheme;
    } catch {
      // Storage unavailable — fall through to the system preference.
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const [deleteTarget, setDeleteTarget] = useState<Thread | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  const [summaryCreated, setSummaryCreated] = useState(false);
  const [webSearching, setWebSearching] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const activeThreadRef = useRef<string | null>(null);
  const streamingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const streamRunRef = useRef(0);
  const loadSeqRef = useRef(0);
  const summaryTimerRef = useRef<number | null>(null);

  // Point the app at a thread id (and remember it in a ref).
  const activateThread = (threadId: string | null): void => {
    activeThreadRef.current = threadId;
    setActiveThreadId(threadId);
  };

  // Persist + apply the desktop sidebar collapse preference.
  const setCollapsed = (value: boolean): void => {
    setSidebarCollapsed(value);
    try {
      window.localStorage.setItem("chatbot_sidebar_collapsed", value ? "1" : "0");
    } catch {
      // Storage unavailable (private mode) — collapse just won't persist.
    }
  };

  // Header button: drawer on mobile, collapse toggle on desktop.
  const handleSidebarToggle = (): void => {
    if (window.matchMedia("(max-width: 900px)").matches) {
      setSidebarOpen(true);
    } else {
      setCollapsed(!sidebarCollapsed);
    }
  };

  // Track streaming in both React state and a ref for guards.
  const setStreamingState = (value: boolean): void => {
    streamingRef.current = value;
    setStreaming(value);
  };

  // Abort any in-flight stream and clear its loading state.
  const cancelActiveStream = (): void => {
    if (!streamingRef.current) return;
    streamRunRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    setStreamingState(false);
  };

  // Wipe local state and bounce back to the auth screen.
  const handleUnauthorized = (): void => {
    cancelActiveStream();
    streamRunRef.current += 1;
    setUser(null);
    setBootState("auth");
    setThreads([]);
    activateThread(null);
    setMessages([]);
    setHasOlder(false);
    setMessagesCursor(null);
    setLoadingMessages(false);
    setLoadingOlder(false);
    setActionPending(false);
    setSidebarOpen(false);
    setDeleteTarget(null);
    setErrorNotice(null);
    setCsrfToken("");
  };

  // Reload the thread list in the background after changes.
  const refreshThreadsSilently = async (): Promise<void> => {
    try {
      const list = await listThreads({ limit: 50 });
      setThreads(list.items);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      }
    }
  };

  useEffect(() => {
    let cancelled = false;
    const boot = async (): Promise<void> => {
      try {
        const auth = await fetchMe();
        if (cancelled) return;
        setUser(auth.user);
        setBootState("ready");
        try {
          const list = await listThreads({ limit: 50 });
          if (!cancelled) setThreads(list.items);
        } catch (error) {
          if (!cancelled && error instanceof ApiError && error.status === 401) {
            setUser(null);
            setBootState("auth");
          }
        }
      } catch {
        if (!cancelled) {
          setUser(null);
          setBootState("auth");
        }
      }
    };
    void boot();
    return () => {
      cancelled = true;
      streamRunRef.current += 1;
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!deleteTarget) return;
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape" && !deleting) setDeleteTarget(null);
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [deleteTarget, deleting]);

  useEffect(
    () => () => {
      if (summaryTimerRef.current !== null) {
        window.clearTimeout(summaryTimerRef.current);
      }
    },
    [],
  );

  // Apply the theme to the document and remember the choice.
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem("chatbot_theme", theme);
    } catch {
      // Storage unavailable — theme just won't persist.
    }
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "dark" ? "#0d1412" : "#faf6ec");
  }, [theme]);

  // Flip between light and dark themes.
  const handleToggleTheme = (): void => {
    setTheme((previous) => (previous === "dark" ? "light" : "dark"));
  };

  // Enter the workspace after a successful sign-in/up.
  const handleAuthenticated = (auth: AuthResponse): void => {
    setUser(auth.user);
    setBootState("ready");
    setErrorNotice(null);
    activateThread(null);
    setMessages([]);
    setHasOlder(false);
    setMessagesCursor(null);
    void (async () => {
      try {
        const list = await listThreads({ limit: 50 });
        setThreads(list.items);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) handleUnauthorized();
      }
    })();
  };

  // Sign out and reset to the auth screen.
  const handleSignOut = async (): Promise<void> => {
    cancelActiveStream();
    streamRunRef.current += 1;
    try {
      await apiSignOut();
    } catch {
      // Clear local state even if the session was already expired.
    }
    setUser(null);
    setBootState("auth");
    setThreads([]);
    activateThread(null);
    setMessages([]);
    setHasOlder(false);
    setMessagesCursor(null);
    setLoadingMessages(false);
    setSidebarOpen(false);
    setDeleteTarget(null);
    setErrorNotice(null);
    setActionPending(false);
  };

  // Load a thread + its messages and show them.
  const selectThread = async (threadId: string): Promise<void> => {
    if (threadId === activeThreadRef.current && !loadingMessages) {
      setSidebarOpen(false);
      return;
    }
    cancelActiveStream();
    setActionPending(false);
    setErrorNotice(null);
    const seq = ++loadSeqRef.current;
    activateThread(threadId);
    setSidebarOpen(false);
    setMessages([]);
    setHasOlder(false);
    setMessagesCursor(null);
    setLoadingMessages(true);
    try {
      const [thread, page] = await Promise.all([
        getThread(threadId),
        listMessages(threadId, { limit: 40 }),
      ]);
      if (seq !== loadSeqRef.current) return;
      setThreads((previous) =>
        previous.some((item) => item.thread_id === threadId)
          ? previous.map((item) => (item.thread_id === threadId ? thread : item))
          : [thread, ...previous],
      );
      setMessages(page.items);
      setMessagesCursor(page.next_cursor);
      setHasOlder(Boolean(page.next_cursor));
    } catch (error) {
      if (seq !== loadSeqRef.current) return;
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      if (error instanceof ApiError && error.status === 404) {
        setThreads((previous) => previous.filter((item) => item.thread_id !== threadId));
        if (activeThreadRef.current === threadId) activateThread(null);
        setErrorNotice("That conversation is no longer available.");
      } else {
        setErrorNotice(readableError(error, "Could not load the conversation."));
      }
    } finally {
      if (seq === loadSeqRef.current) setLoadingMessages(false);
    }
  };

  // Create a fresh thread and switch to it.
  const handleNewChat = async (): Promise<void> => {
    if (creatingThread) return;
    cancelActiveStream();
    setActionPending(false);
    loadSeqRef.current += 1;
    setCreatingThread(true);
    setSidebarOpen(false);
    setErrorNotice(null);
    try {
      const created = await createThread();
      activateThread(created.thread_id);
      setThreads((previous) => [
        created,
        ...previous.filter((item) => item.thread_id !== created.thread_id),
      ]);
      setMessages([]);
      setHasOlder(false);
      setMessagesCursor(null);
      setLoadingMessages(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else {
        setErrorNotice(readableError(error, "Could not start a new chat."));
      }
    } finally {
      setCreatingThread(false);
    }
  };

  // Prepend an older page of messages to the timeline.
  const loadOlder = async (): Promise<void> => {
    const threadId = activeThreadRef.current;
    if (!threadId || !messagesCursor || loadingOlder) return;
    setLoadingOlder(true);
    try {
      const page = await listMessages(threadId, {
        limit: 40,
        cursor: messagesCursor,
      });
      if (activeThreadRef.current !== threadId) return;
      setMessages((previous) => [...page.items, ...previous]);
      setMessagesCursor(page.next_cursor);
      setHasOlder(Boolean(page.next_cursor));
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else {
        setErrorNotice(readableError(error, "Could not load earlier messages."));
      }
    } finally {
      setLoadingOlder(false);
    }
  };

  // Flash the composer glow + pill, then fade it out.
  const showSummaryCreated = (): void => {
    if (summaryTimerRef.current !== null) {
      window.clearTimeout(summaryTimerRef.current);
    }
    setSummaryCreated(true);
    summaryTimerRef.current = window.setTimeout(() => {
      setSummaryCreated(false);
      summaryTimerRef.current = null;
    }, 4200);
  };

  // Watch for summary_version to increase, then celebrate once.
  const pollSummary = async (
    threadId: string,
    baselineVersion: number,
  ): Promise<void> => {
    for (let attempt = 0; attempt < 15; attempt += 1) {
      await new Promise<void>((resolve) =>
        window.setTimeout(resolve, attempt === 0 ? 600 : 1000),
      );
      if (activeThreadRef.current !== threadId) return;
      try {
        const updatedThread = await getThread(threadId);
        if (updatedThread.summary_version > baselineVersion) {
          setThreads((previous) =>
            previous.map((item) =>
              item.thread_id === threadId ? updatedThread : item,
            ),
          );
          if (activeThreadRef.current === threadId) showSummaryCreated();
          return;
        }
      } catch (error) {
        if (error instanceof ApiError) {
          if (error.status === 401) {
            handleUnauthorized();
            return;
          }
          if (error.status === 404 || error.status === 429) return;
        }
      }
    }
  };

  // Drive one streamed reply into the timeline, event by event.
  const runStream = async (params: {
    threadId: string;
    content: string;
    requestId: string;
    userTempId: string;
    assistantTempId: string;
    baselineSummaryVersion: number;
    attachmentId?: string;
  }): Promise<void> => {
    const {
      threadId,
      content,
      requestId,
      userTempId,
      assistantTempId,
      baselineSummaryVersion,
      attachmentId,
    } = params;
    let activeAssistantId = assistantTempId;
    let receivedEvent = false;
    let summaryDue = false;
    const controller = new AbortController();
    abortRef.current = controller;
    const runId = ++streamRunRef.current;
    try {
      await streamChat(
        threadId,
        { content, request_id: requestId, attachment_id: attachmentId },
        {
          onEvent: (event, data) => {
            if (streamRunRef.current !== runId) return;
            receivedEvent = true;
            if (event === "message_start") {
              if (typeof data.message_id === "string") {
                const previousId = activeAssistantId;
                const nextId = data.message_id;
                activeAssistantId = nextId;
                setMessages((previous) =>
                  previous.map((message) =>
                    message.message_id === previousId
                      ? {
                          ...message,
                          message_id: nextId,
                          request_id: requestId,
                        }
                      : message,
                  ),
                );
              }
            } else if (event === "text_delta") {
              const delta = typeof data.delta === "string" ? data.delta : "";
              if (!delta) return;
              setMessages((previous) =>
                previous.map((message) =>
                  message.message_id === activeAssistantId
                    ? appendDelta(message, delta)
                    : message,
                ),
              );
            } else if (event === "a2ui_message") {
              const payload = data.payload;
              if (payload && typeof payload === "object") {
                setMessages((previous) =>
                  previous.map((message) =>
                    message.message_id === activeAssistantId
                      ? {
                          ...message,
                          parts: [
                            ...message.parts,
                            {
                              type: "a2ui",
                              payload: payload as Record<string, unknown>,
                            },
                          ],
                        }
                      : message,
                  ),
                );
              }
            } else if (event === "search_status") {
              const statusText = typeof data.status === "string" ? data.status : "";
              const queryText = typeof data.query === "string" ? data.query : "";
              if (statusText === "searching") {
                setWebSearching(true);
                setSearchQuery(queryText);
              } else if (statusText === "done") {
                setWebSearching(false);
                const doneSources: Source[] = Array.isArray(data.sources)
                  ? (data.sources as Source[]).filter(
                      (source) =>
                        source &&
                        typeof source.url === "string" &&
                        source.url.startsWith("https://") &&
                        typeof source.title === "string",
                    )
                  : [];
                if (doneSources.length) {
                  setMessages((previous) =>
                    previous.map((message) => {
                      if (message.message_id !== activeAssistantId) return message;
                      const merged = [...(message.sources ?? [])];
                      const known = new Set(merged.map((s) => s.url));
                      for (const source of doneSources) {
                        if (!known.has(source.url)) merged.push(source);
                      }
                      return { ...message, sources: merged };
                    }),
                  );
                }
                const doneFiles = generatedFilesFrom(data.generated_files);
                if (doneFiles.length) {
                  setMessages((previous) =>
                    previous.map((message) =>
                      message.message_id === activeAssistantId
                        ? withGeneratedFiles(message, doneFiles)
                        : message,
                    ),
                  );
                }
              }
            } else if (event === "generated_file") {
              const replayedFiles = generatedFilesFrom(
                Array.isArray(data.file) ? data.file : [data.file],
              );
              if (replayedFiles.length) {
                setMessages((previous) =>
                  previous.map((message) =>
                    message.message_id === activeAssistantId
                      ? withGeneratedFiles(message, replayedFiles)
                      : message,
                  ),
                );
              }
            } else if (event === "message_complete") {
              const usage =
                data.usage &&
                typeof data.usage === "object" &&
                typeof (data.usage as TokenUsage).input_tokens === "number"
                  ? (data.usage as TokenUsage)
                  : null;
              if (data.summary_due === true) summaryDue = true;
              const suggestedQuestions = Array.isArray(data.suggested_questions)
                ? data.suggested_questions.filter(
                    (item): item is string => typeof item === "string" && item.trim().length > 0,
                  )
                : [];
              const completeSources: Source[] = Array.isArray(data.sources)
                ? (data.sources as Source[]).filter(
                    (source) =>
                      source &&
                      typeof source.url === "string" &&
                      source.url.startsWith("https://") &&
                      typeof source.title === "string",
                  )
                : [];
              const completeFiles = generatedFilesFrom(data.generated_files);
              setWebSearching(false);
              setMessages((previous) =>
                previous.map((message) => {
                  if (message.message_id !== activeAssistantId) return message;
                  const completed: Message = {
                    ...message,
                    status: "completed",
                    usage,
                    suggested_questions: suggestedQuestions,
                    sources: completeSources.length ? completeSources : message.sources,
                    ttft_ms:
                      typeof data.ttft_ms === "number" ? data.ttft_ms : message.ttft_ms,
                    tool_trace: Array.isArray(data.tool_trace)
                      ? (data.tool_trace as ToolTrace[])
                      : message.tool_trace,
                    completed_at: new Date().toISOString(),
                  };
                  return withGeneratedFiles(completed, completeFiles);
                }),
              );
            } else if (event === "error") {
              const message =
                typeof data.message === "string"
                  ? data.message
                  : "Response generation failed. Please try again.";
              setMessages((previous) =>
                previous.map((item) =>
                  item.message_id === activeAssistantId
                    ? {
                        ...item,
                        status: "failed",
                        error_code:
                          typeof data.code === "string" ? data.code : "UPSTREAM_ERROR",
                      }
                    : item,
                ),
              );
              setWebSearching(false);
              setErrorNotice(message);
            }
          },
        },
        controller.signal,
      );
      if (streamRunRef.current === runId) {
        setMessages((previous) =>
          previous.map((message) =>
            message.message_id === activeAssistantId && message.status === "streaming"
              ? { ...message, status: "failed", error_code: "interrupted" }
              : message,
          ),
        );
        void refreshThreadsSilently();
        if (summaryDue) {
          void pollSummary(threadId, baselineSummaryVersion);
        }
      }
    } catch (error) {
      if (streamRunRef.current !== runId) return;
      if (error instanceof DOMException && error.name === "AbortError") {
        setMessages((previous) =>
          previous.map((message) =>
            message.message_id === activeAssistantId && message.status === "streaming"
              ? { ...message, status: "failed", error_code: "interrupted" }
              : message,
          ),
        );
      } else if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else if (!receivedEvent) {
        setMessages((previous) =>
          previous.filter(
            (message) =>
              message.message_id !== userTempId &&
              message.message_id !== activeAssistantId,
          ),
        );
        setErrorNotice(
          readableError(error, "Could not send your message. Please try again."),
        );
      } else {
        setMessages((previous) =>
          previous.map((message) =>
            message.message_id === activeAssistantId && message.status === "streaming"
              ? { ...message, status: "failed", error_code: "UPSTREAM_ERROR" }
              : message,
          ),
        );
        setErrorNotice(
          readableError(error, "The connection was interrupted. Please try again."),
        );
      }
    } finally {
      if (streamRunRef.current === runId) {
        abortRef.current = null;
        setStreamingState(false);
        setWebSearching(false);
      }
    }
  };

  // Panel currently open over the chat (memory / alerts / stats), if any.
  const [panelOpen, setPanelOpen] = useState<"memory" | "alerts" | "stats" | null>(null);

  // Save a thumb rating on a message and reflect it locally.
  const handleFeedback = async (
    messageId: string,
    rating: "up" | "down" | null,
  ): Promise<void> => {
    const threadId = activeThreadRef.current;
    if (!threadId) return;
    try {
      const updated = await setMessageFeedback(threadId, messageId, rating);
      setMessages((previous) =>
        previous.map((message) =>
          message.message_id === messageId ? updated : message,
        ),
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else {
        setErrorNotice(readableError(error, "Could not save that feedback."));
      }
    }
  };

  // Ensure a thread exists, upload the file, and hand back its attachment info.
  const handleAttachFile = async (file: File): Promise<AttachmentInfo> => {
    let threadId = activeThreadRef.current;
    if (!threadId) {
      const created = await createThread();
      threadId = created.thread_id;
      activateThread(created.thread_id);
      setThreads((previous) => [
        created,
        ...previous.filter((item) => item.thread_id !== created.thread_id),
      ]);
      setMessages([]);
      setHasOlder(false);
      setMessagesCursor(null);
    }
    return uploadAttachment(threadId, file);
  };

  // Optimistically add the turn, then start streaming the reply.
  const handleSend = async (
    raw: string,
    attachment?: AttachmentInfo,
  ): Promise<boolean> => {
    const content = raw.trim();
    if (!content || streamingRef.current) return false;
    setErrorNotice(null);
    let threadId = activeThreadRef.current;
    if (!threadId) {
      try {
        const created = await createThread();
        threadId = created.thread_id;
        activateThread(created.thread_id);
        setThreads((previous) => [
          created,
          ...previous.filter((item) => item.thread_id !== created.thread_id),
        ]);
        setMessages([]);
        setHasOlder(false);
        setMessagesCursor(null);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          handleUnauthorized();
        } else {
          setErrorNotice(readableError(error, "Could not start a new chat."));
        }
        return false;
      }
    }
    if (!threadId) return false;
    const requestId = makeRequestId();
    const nowIso = new Date().toISOString();
    const userTempId = `temp-user-${requestId}`;
    const assistantTempId = `temp-assistant-${requestId}`;
    const userMessage: Message = {
      message_id: userTempId,
      thread_id: threadId,
      role: "user",
      content,
      parts: [
        { type: "text", payload: { text: content } },
        ...(attachment
          ? [
              {
                type: "file" as const,
                payload: {
                  name: attachment.name,
                  attachment_id: attachment.attachment_id,
                  char_count: attachment.char_count,
                },
              },
            ]
          : []),
      ],
      status: "completed",
      model: null,
      usage: null,
      request_id: requestId,
      created_at: nowIso,
      completed_at: nowIso,
    };
    const assistantMessage: Message = {
      message_id: assistantTempId,
      thread_id: threadId,
      role: "assistant",
      content: "",
      parts: [],
      status: "streaming",
      model: null,
      usage: null,
      request_id: requestId,
      created_at: new Date(Date.now() + 1).toISOString(),
      completed_at: null,
    };
    const baselineSummaryVersion =
      threads.find((item) => item.thread_id === threadId)?.summary_version ?? 0;
    setMessages((previous) => [...previous, userMessage, assistantMessage]);
    setThreads((previous) =>
      previous.map((thread) =>
        thread.thread_id === threadId
          ? {
              ...thread,
              title:
                thread.title.trim().toLowerCase() === "new chat"
                  ? quickTitle(content)
                  : thread.title,
              updated_at: nowIso,
            }
          : thread,
      ),
    );
    setStreamingState(true);
    void runStream({
      threadId,
      content,
      requestId,
      userTempId,
      assistantTempId,
      baselineSummaryVersion,
      attachmentId: attachment?.attachment_id,
    });
    return true;
  };

  // Stop the current generation from the composer button.
  const handleStop = (): void => {
    abortRef.current?.abort();
  };

  // Send a card click and append the continued conversation.
  const handleA2uiAction = async (
    messageId: string,
    action: A2UIAction & { surface_id?: string },
  ): Promise<void> => {
    const threadId = activeThreadRef.current;
    if (!threadId || streamingRef.current) return;
    const baselineSummaryVersion =
      threads.find((item) => item.thread_id === threadId)?.summary_version ?? 0;
    setActionPending(true);
    setErrorNotice(null);
    try {
      const response = await submitAction(threadId, {
        message_id: messageId,
        request_id: makeRequestId(),
        action: { name: action.name, context: action.context },
      });
      if (activeThreadRef.current === threadId) {
        setMessages((previous) => [
          ...previous,
          response.user_message,
          response.assistant_message,
        ]);
        if (response.summary_due) {
          void pollSummary(threadId, baselineSummaryVersion);
        }
      }
      void refreshThreadsSilently();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else {
        setErrorNotice(
          readableError(error, "Could not send that action. Please try again."),
        );
      }
    } finally {
      setActionPending(false);
    }
  };

  // Delete the chosen thread and clean up local state.
  const confirmDelete = async (): Promise<void> => {
    if (!deleteTarget || deleting) return;
    const target = deleteTarget;
    setDeleting(true);
    try {
      if (activeThreadRef.current === target.thread_id) cancelActiveStream();
      await deleteThread(target.thread_id);
      setThreads((previous) =>
        previous.filter((thread) => thread.thread_id !== target.thread_id),
      );
      if (activeThreadRef.current === target.thread_id) {
        activateThread(null);
        setMessages([]);
        setHasOlder(false);
        setMessagesCursor(null);
      }
      setDeleteTarget(null);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      } else if (error instanceof ApiError && error.status === 404) {
        setThreads((previous) =>
          previous.filter((thread) => thread.thread_id !== target.thread_id),
        );
        setDeleteTarget(null);
      } else {
        setErrorNotice(readableError(error, "Could not delete that conversation."));
        setDeleteTarget(null);
      }
    } finally {
      setDeleting(false);
    }
  };

  if (bootState === "loading") {
    return (
      <div className="boot-screen" role="status">
        <OrbMark size={56} />
        <span>Opening your workspace…</span>
      </div>
    );
  }

  if (bootState === "auth" || !user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  const activeThread =
    threads.find((thread) => thread.thread_id === activeThreadId) ?? null;

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to conversation
      </a>
      <Sidebar
        user={user}
        threads={threads}
        activeThreadId={activeThreadId}
        open={sidebarOpen}
        collapsed={sidebarCollapsed}
        creatingThread={creatingThread}
        onClose={() => setSidebarOpen(false)}
        onCollapse={() => setCollapsed(true)}
        onNewChat={() => void handleNewChat()}
        onSelectThread={(threadId) => void selectThread(threadId)}
        onRequestDelete={(thread) => setDeleteTarget(thread)}
        onSignOut={() => void handleSignOut()}
        onOpenPanel={(panel) => setPanelOpen(panel)}
      />
      <ChatView
        user={user}
        thread={activeThread}
        messages={messages}
        hasOlder={hasOlder}
        loadingMessages={loadingMessages}
        loadingOlder={loadingOlder}
        streaming={streaming}
        actionPending={actionPending}
        summaryCreated={summaryCreated}
        webSearching={webSearching}
        searchQuery={searchQuery}
        theme={theme}
        onToggleTheme={handleToggleTheme}
        errorNotice={errorNotice}
        onDismissNotice={() => setErrorNotice(null)}
        onOpenSidebar={handleSidebarToggle}
        onSend={handleSend}
        onStop={handleStop}
        onFeedback={(messageId, rating) => void handleFeedback(messageId, rating)}
        onResend={(text) => void handleSend(text)}
        onAttachFile={handleAttachFile}
        onLoadOlder={() => void loadOlder()}
        onA2uiAction={handleA2uiAction}
      />
      {panelOpen === "memory" && (
        <MemoryPanel
          thread={activeThread}
          onClose={() => setPanelOpen(null)}
          onUpdated={() => void refreshThreadsSilently()}
        />
      )}
      {panelOpen === "alerts" && (
        <AlertsPanel onClose={() => setPanelOpen(null)} />
      )}
      {panelOpen === "stats" && <StatsPanel onClose={() => setPanelOpen(null)} />}
      {deleteTarget && (
        <div
          className="dialog-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !deleting) {
              setDeleteTarget(null);
            }
          }}
        >
          <div
            className="dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-dialog-title"
            aria-describedby="delete-dialog-description"
          >
            <h2 id="delete-dialog-title">Delete this conversation?</h2>
            <p id="delete-dialog-description">
              &ldquo;{deleteTarget.title}&rdquo; will disappear from your history and
              from future memory summaries.
            </p>
            <div className="dialog-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
                autoFocus
              >
                Keep chat
              </button>
              <button
                type="button"
                className="danger-button"
                onClick={() => void confirmDelete()}
                disabled={deleting}
              >
                {deleting ? "Deleting…" : "Delete chat"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
