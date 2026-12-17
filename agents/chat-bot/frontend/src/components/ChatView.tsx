// Chat timeline, empty state, and composer for the active thread.
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import type {
  A2UIAction,
  A2UIMessage,
  AttachmentInfo,
  GeneratedFileInfo,
  Message,
  Thread,
  User,
} from "../types";
import { firstName, formatClock, initials } from "../utils";
import { A2UIRenderer } from "./A2UIRenderer";
import { ArtifactPreviewModal } from "./ArtifactPreview";
import {
  CloseIcon,
  CopyIcon,
  DownloadIcon,
  GlobeIcon,
  MenuIcon,
  MicIcon,
  MoonIcon,
  OrbMark,
  PaperclipIcon,
  PencilIcon,
  RefreshIcon,
  SearchIcon,
  SendIcon,
  SparkleIcon,
  StopIcon,
  SunIcon,
  ThumbsDownIcon,
  ThumbsUpIcon,
  VolumeIcon,
} from "./Icons";
import { MarkdownText } from "./MarkdownText";

interface ChatViewProps {
  user: User;
  thread: Thread | null;
  messages: Message[];
  hasOlder: boolean;
  loadingMessages: boolean;
  loadingOlder: boolean;
  streaming: boolean;
  actionPending: boolean;
  summaryCreated: boolean;
  webSearching?: boolean;
  searchQuery?: string;
  theme?: "light" | "dark";
  onToggleTheme?: () => void;
  errorNotice: string | null;
  onDismissNotice: () => void;
  onOpenSidebar: () => void;
  onSend: (content: string, attachment?: AttachmentInfo) => Promise<boolean>;
  onStop: () => void;
  onFeedback?: (messageId: string, rating: "up" | "down" | null) => void;
  onResend?: (text: string) => void;
  onAttachFile?: (file: File) => Promise<AttachmentInfo>;
  onLoadOlder: () => void;
  onA2uiAction: (
    messageId: string,
    action: A2UIAction & { surface_id?: string },
  ) => Promise<void>;
}

const SUGGESTIONS = [
  "Plan a weekend trip from Delhi",
  "Explain MongoDB indexes simply",
  "Help me outline a launch plan for a side project",
];

// Visible text for a stored message (text parts or content).
function messageText(message: Message): string {
  const parts = Array.isArray(message.parts) ? message.parts : [];
  const pieces = parts
    .filter((part) => part.type === "text")
    .map((part) => String((part.payload as { text?: unknown } | undefined)?.text ?? ""))
    .map((piece) => piece.trim())
    .filter(Boolean);
  if (pieces.length) return pieces.join("\n\n");
  return (message.content ?? "").trim();
}

// Strip Markdown markers so read-aloud doesn't say "asterisk asterisk" or "hash".
function speakableText(markdown: string): string {
  return markdown
    .replace(/```[a-zA-Z0-9_-]*\n?/g, "")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[([^\]]*)]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/~~([^~]+)~~/g, "$1")
    .replace(/(^|\s)\*([^*\n]+)\*(?=\s|[.!?,;:])/g, "$1$2")
    .replace(/(^|\s)_([^_\n]+)_(?=\s|[.!?,;:])/g, "$1$2")
    .replace(/^\s{0,3}>\s?/gm, "")
    .replace(/^\s{0,3}(---+|\*\*\*+|___+)\s*$/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
}

// Short friendly name for a tool that ran before this reply.
function toolLabel(tool: string): string {
  const labels: Record<string, string> = {
    tavily_search: "Web search",
    get_jobs: "Job search",
    get_weather: "Weather",
    fetch_url: "Fetched page",
    calculate: "Calculator",
    get_stock_quote: "Stock quote",
    convert_currency: "Currency",
    get_current_time: "Clock",
    generate_excel: "Excel file",
    generate_docx: "Word document",
    generate_doc: "Word document",
    generate_word: "Word document",
    generate_pdf: "PDF document",
    generate_csv: "CSV file",
    generate_text: "Text file",
  };
  return labels[tool] ?? tool;
}

// Extract validated generated-file downloads from an assistant message.
function generatedFiles(message: Message): GeneratedFileInfo[] {
  if (message.role === "user" || !Array.isArray(message.parts)) return [];
  const files: GeneratedFileInfo[] = [];
  const seen = new Set<string>();
  for (const part of message.parts) {
    if (part.type !== "generated_file") continue;
    const payload = part.payload as Partial<GeneratedFileInfo>;
    const fileId = typeof payload.file_id === "string" ? payload.file_id : "";
    const name = typeof payload.name === "string" ? payload.name : "";
    const downloadUrl =
      typeof payload.download_url === "string" ? payload.download_url : "";
    const expectedPrefix = `/api/threads/${message.thread_id}/messages/${message.message_id}/files/`;
    if (!fileId || seen.has(fileId) || !name || !downloadUrl.startsWith(expectedPrefix)) {
      continue;
    }
    seen.add(fileId);
    files.push({
      file_id: fileId,
      name,
      mime_type: typeof payload.mime_type === "string" ? payload.mime_type : "",
      size_bytes: typeof payload.size_bytes === "number" ? payload.size_bytes : 0,
      download_url: downloadUrl,
      preview_url: `${downloadUrl}/preview`,
    });
  }
  return files;
}

// Short format badge for a generated filename, like "PDF" or "XLSX".
function generatedFileBadge(name: string): string {
  const extension = name.split(".").pop() ?? "FILE";
  return extension.toUpperCase().slice(0, 5) || "FILE";
}

// Human-friendly label describing a generated file's kind.
function generatedFileKind(file: GeneratedFileInfo): string {
  const lowerName = file.name.toLowerCase();
  if (lowerName.endsWith(".xlsx") || lowerName.endsWith(".xls")) return "Excel spreadsheet";
  if (lowerName.endsWith(".docx") || lowerName.endsWith(".doc")) return "Word document";
  if (lowerName.endsWith(".pdf")) return "PDF document";
  if (lowerName.endsWith(".csv")) return "CSV data";
  if (lowerName.endsWith(".json")) return "JSON file";
  if (lowerName.endsWith(".md") || lowerName.endsWith(".markdown")) return "Markdown file";
  if (lowerName.endsWith(".txt")) return "Text file";
  return "Downloadable file";
}

// Human-friendly file size like "8 KB" or "1.4 MB".
function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes >= 10 * 1024 ? 0 : 1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// Human-friendly TTFT label like "812 ms" or "1.24 s".
function formatTtft(ttftMs: number): string {
  if (ttftMs < 1000) return `${Math.round(ttftMs)} ms`;
  return `${(ttftMs / 1000).toFixed(2)} s`;
}

// Extract A2UI card payloads from an assistant message.
function messageA2ui(message: Message): A2UIMessage[] {
  const parts = Array.isArray(message.parts) ? message.parts : [];
  return parts
    .filter((part) => part.type === "a2ui")
    .map((part) => part.payload as unknown as A2UIMessage)
    .filter(Boolean);
}

// One timeline row: avatar, author/time, text, and any cards.
function MessageRow({
  message,
  userInitials,
  onAction,
  onSuggest,
  onFeedback,
  onResend,
  onPreviewFile,
  precedingUserText = "",
  showSuggestions = false,
  disableActions,
}: {
  message: Message;
  userInitials: string;
  onAction: (
    messageId: string,
    action: A2UIAction & { surface_id?: string },
  ) => Promise<void>;
  onSuggest?: (question: string) => void;
  onFeedback?: (messageId: string, rating: "up" | "down" | null) => void;
  onResend?: (text: string) => void;
  onPreviewFile?: (file: GeneratedFileInfo) => void;
  precedingUserText?: string;
  showSuggestions?: boolean;
  disableActions: boolean;
}): ReactNode {
  const [copied, setCopied] = useState(false);
  const [listening, setListening] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editDraft, setEditDraft] = useState("");

  useEffect(
    () => () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    },
    [],
  );

  // Copy this message's text to the clipboard.
  const handleCopy = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard can be unavailable in some contexts — fail quietly.
    }
  };

  // Read this reply aloud, or stop speaking if already playing.
  const handleListen = (): void => {
    if (!("speechSynthesis" in window)) return;
    if (listening) {
      window.speechSynthesis.cancel();
      setListening(false);
      return;
    }
    const utterance = new SpeechSynthesisUtterance(speakableText(text));
    utterance.onend = () => setListening(false);
    utterance.onerror = () => setListening(false);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
    setListening(true);
  };
  const isUser = message.role === "user";
  const text = messageText(message);
  const cards = isUser ? [] : messageA2ui(message);
  const suggestions =
    !isUser && showSuggestions && Array.isArray(message.suggested_questions)
      ? message.suggested_questions.filter((item) => item.trim().length > 0).slice(0, 3)
      : [];
  const sources = !isUser && Array.isArray(message.sources)
    ? message.sources.filter(
        (source) =>
          source &&
          typeof source.url === "string" &&
          source.url.startsWith("https://") &&
          typeof source.title === "string" &&
          source.title.trim().length > 0,
      )
    : [];
  const fileParts = (Array.isArray(message.parts) ? message.parts : []).filter(
    (part) => part.type === "file",
  );
  const toolTrace = !isUser && Array.isArray(message.tool_trace) ? message.tool_trace : [];
  const downloads = generatedFiles(message);
  const isStreaming = message.status === "streaming";
  const time = formatClock(message.created_at);
  const author = isUser ? "You" : "Assistant";

  return (
    <article
      className={`message-row ${isUser ? "message-row--user" : "message-row--assistant"}${isStreaming && !isUser ? " is-streaming" : ""}`}
    >
      {!isUser && (
        <div className={`message-avatar assistant-avatar${isStreaming ? " is-live" : ""}`}>
          <OrbMark size={34} />
        </div>
      )}
      <div className="message-body">
        <header className="message-meta">
          <span className="message-author">{author}</span>
          {time && (
            <time className="message-time" dateTime={message.created_at}>
              {time}
            </time>
          )}
        </header>
        {isUser ? (
          editing ? (
            <div className="edit-box">
              <textarea
                className="edit-textarea"
                value={editDraft}
                onChange={(event) => setEditDraft(event.target.value)}
                rows={3}
                maxLength={8000}
                aria-label="Edit message"
              />
              <div className="edit-actions">
                <button
                  type="button"
                  className="secondary-button edit-btn"
                  onClick={() => setEditing(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="primary-button edit-btn"
                  disabled={!editDraft.trim() || disableActions}
                  onClick={() => {
                    setEditing(false);
                    onResend?.(editDraft.trim());
                  }}
                >
                  Send edited copy
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="user-bubble">
                {fileParts.map((part, index) => (
                  <span className="file-chip" key={`${String(part.payload.name ?? "file")}-${index}`}>
                    <PaperclipIcon size={13} />
                    <span>{String(part.payload.name ?? "file")}</span>
                  </span>
                ))}
                {text && <span>{text}</span>}
              </div>
              {!isStreaming && onResend && (
                <div className="message-actions">
                  <button
                    type="button"
                    className="msg-action-btn"
                    onClick={() => {
                      setEditDraft(text);
                      setEditing(true);
                    }}
                    aria-label="Edit and resend this message"
                  >
                    <PencilIcon size={14} />
                    <span>Edit</span>
                  </button>
                </div>
              )}
            </>
          )
        ) : (
          <div className={`assistant-content${isStreaming ? " is-streaming" : ""}`}>
            {text && <MarkdownText text={text} className="assistant-text" />}
            {isStreaming && !text && cards.length === 0 && (
              <div className="thinking" role="status" aria-label="Assistant is thinking">
                <span className="thinking-label">Thinking</span>
                <span className="thinking-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
                <span className="thinking-line" aria-hidden="true" />
              </div>
            )}
            {cards.length > 0 && (
              <A2UIRenderer
                messages={cards}
                disabled={disableActions || isStreaming}
                onAction={(action) => onAction(message.message_id, action)}
              />
            )}
            {downloads.length > 0 && (
              <div className="generated-files" aria-label="Generated files">
                {downloads.map((file) => (
                  <div className="generated-file-card" key={file.file_id}>
                    <button
                      type="button"
                      className="generated-file-open"
                      onClick={() => onPreviewFile?.(file)}
                      aria-label={`Preview ${file.name}`}
                      title={`Open ${file.name} in the artifact window`}
                    >
                      <span className="generated-file-badge" aria-hidden="true">
                        {generatedFileBadge(file.name)}
                      </span>
                      <span className="generated-file-copy">
                        <strong>{file.name}</strong>
                        <span>
                          {generatedFileKind(file)}
                          {file.size_bytes > 0 ? ` · ${formatBytes(file.size_bytes)}` : ""}
                          {" · Click to preview"}
                        </span>
                      </span>
                    </button>
                    <a
                      className="generated-file-action"
                      href={file.download_url}
                      download={file.name}
                      aria-label={`Download ${file.name}`}
                      title={`Download ${file.name}`}
                    >
                      <DownloadIcon size={17} />
                    </a>
                  </div>
                ))}
              </div>
            )}
            {toolTrace.length > 0 && (
              <div className="tool-trace" aria-label="Tools used">
                {toolTrace.map((trace, index) => (
                  <span
                    className={`tool-chip${trace.status === "failed" ? " is-failed" : ""}`}
                    key={`${trace.tool}-${index}`}
                  >
                    {toolLabel(trace.tool)} · {formatTtft(trace.duration_ms)}
                    {trace.file_name ? ` · ${trace.file_name}` : ""}
                    {trace.sources_count > 0 ? ` · ${trace.sources_count} sources` : ""}
                    {trace.status === "failed" ? " · failed" : ""}
                  </span>
                ))}
              </div>
            )}
            {sources.length > 0 && (
              <div className="source-list" aria-label="Sources">
                <div className="source-list-label">
                  <GlobeIcon size={13} />
                  <span>Sources</span>
                </div>
                {sources.map((source, index) => (
                  <a
                    key={`${source.url}-${index}`}
                    className="source-link"
                    href={source.url}
                    target="_blank"
                    rel="noreferrer noopener"
                  >
                    <span className="source-index">{index + 1}</span>
                    <span className="source-copy">
                      <span className="source-title">{source.title}</span>
                      {source.snippet && (
                        <span className="source-snippet">{source.snippet}</span>
                      )}
                      {source.published_date && (
                        <span className="source-date">{source.published_date}</span>
                      )}
                    </span>
                    <GlobeIcon size={14} />
                  </a>
                ))}
              </div>
            )}
            {suggestions.length > 0 && (
              <div className="followup-suggestions" aria-label="Suggested questions">
                {suggestions.map((question) => (
                  <button
                    key={question}
                    type="button"
                    className="followup-chip"
                    onClick={() => onSuggest?.(question)}
                    disabled={disableActions || isStreaming}
                  >
                    <SparkleIcon size={13} />
                    <span>{question}</span>
                  </button>
                ))}
              </div>
            )}
            {message.status === "failed" && (
              <p className="message-error" role="status">
                {text || cards.length
                  ? "This response was interrupted."
                  : "This response failed. Try sending your message again."}
              </p>
            )}
            {typeof message.ttft_ms === "number" && (
              <p className="message-ttft">
                First token · {formatTtft(message.ttft_ms)}
              </p>
            )}
            {!isStreaming && (
              <div className="message-actions">
                <button
                  type="button"
                  className={`msg-action-btn${copied ? " is-active" : ""}`}
                  onClick={() => void handleCopy()}
                  aria-label="Copy message"
                >
                  <CopyIcon size={14} />
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
                {text && "speechSynthesis" in window && (
                  <button
                    type="button"
                    className={`msg-action-btn${listening ? " is-active" : ""}`}
                    onClick={handleListen}
                    aria-pressed={listening}
                    aria-label={listening ? "Stop reading aloud" : "Read aloud"}
                  >
                    <VolumeIcon size={14} />
                    <span>{listening ? "Stop" : "Listen"}</span>
                  </button>
                )}
                {precedingUserText && onResend && (
                  <button
                    type="button"
                    className="msg-action-btn"
                    onClick={() => onResend(precedingUserText)}
                    disabled={disableActions}
                    aria-label="Regenerate response"
                  >
                    <RefreshIcon size={14} />
                    <span>Regenerate</span>
                  </button>
                )}
                {onFeedback && (
                  <>
                    <button
                      type="button"
                      className={`msg-action-btn${message.feedback === "up" ? " is-active" : ""}`}
                      onClick={() =>
                        onFeedback(message.message_id, message.feedback === "up" ? null : "up")
                      }
                      aria-pressed={message.feedback === "up"}
                      aria-label="Good response"
                    >
                      <ThumbsUpIcon size={14} />
                    </button>
                    <button
                      type="button"
                      className={`msg-action-btn${message.feedback === "down" ? " is-active" : ""}`}
                      onClick={() =>
                        onFeedback(message.message_id, message.feedback === "down" ? null : "down")
                      }
                      aria-pressed={message.feedback === "down"}
                      aria-label="Bad response"
                    >
                      <ThumbsDownIcon size={14} />
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      {isUser && <div className="message-avatar user-avatar">{userInitials}</div>}
    </article>
  );
}

// Animated dotted wave landscape for the welcome screen (static frame if reduced motion).
function WaveHero(): ReactNode {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let width = 0;
    let height = 0;
    let pointerX = 0.5;

    const resize = (): void => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = (t: number): void => {
      ctx.clearRect(0, 0, width, height);
      const cols = Math.max(40, Math.floor(width / 9));
      const rows = Math.max(18, Math.floor(height / 11));
      const time = t * 0.001;
      for (let j = 0; j < rows; j += 1) {
        const depth = rows > 1 ? j / (rows - 1) : 0;
        for (let i = 0; i < cols; i += 1) {
          const nx = cols > 1 ? (i / (cols - 1)) * 2 - 1 : 0;
          const ridge = 0.5 + 0.2 * Math.sin(nx * 2.1 + time * 0.55) + (pointerX - 0.5) * 0.12;
          const distToRidge = Math.abs(depth - ridge);
          const wave =
            Math.sin(nx * 3.4 + time * 1.35 + depth * 3.0) * 0.55 +
            Math.sin(depth * 5.2 - time * 0.9 + nx * 1.4) * 0.45;
          const crest = Math.exp(-(distToRidge * distToRidge) / 0.035);
          const edgeFade = Math.max(0, 1 - Math.abs(nx) * 0.55) * (0.45 + depth * 0.55);
          const lift = (wave * 0.5 + 0.5) * crest * 26 + wave * 6;
          const x = cols > 1 ? (i / (cols - 1)) * width : width / 2;
          const y = height * 0.16 + depth * height * 0.68 - lift;
          const alpha = Math.max(
            0,
            Math.min(1, (0.12 + crest * 0.75 + Math.max(0, wave) * 0.12) * edgeFade * 1.6),
          );
          if (alpha <= 0.01) continue;
          const radius = 0.7 + crest * 1.5 + depth * 0.9;
          ctx.fillStyle =
            crest > 0.55
              ? `rgba(45, 212, 191, ${alpha})`
              : `rgba(15, 118, 110, ${alpha * 0.85})`;
          ctx.beginPath();
          ctx.arc(x, y, radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    };

    const handlePointer = (event: PointerEvent): void => {
      const rect = canvas.getBoundingClientRect();
      pointerX = (event.clientX - rect.left) / Math.max(1, rect.width);
    };

    resize();
    if (reducedMotion) {
      draw(1200);
    } else {
      let last = 0;
      const loop = (t: number): void => {
        if (t - last > 33) {
          last = t;
          draw(t);
        }
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
    }
    canvas.addEventListener("pointermove", handlePointer);
    window.addEventListener("resize", resize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      canvas.removeEventListener("pointermove", handlePointer);
    };
  }, []);

  return (
    <div className="wave-hero" aria-hidden="true">
      <canvas ref={canvasRef} className="wave-canvas" />
    </div>
  );
}

// Header + timeline + composer for the active thread.
export function ChatView({
  user,
  thread,
  messages,
  hasOlder,
  loadingMessages,
  loadingOlder,
  streaming,
  actionPending,
  summaryCreated,
  webSearching = false,
  theme = "light",
  onToggleTheme,
  searchQuery = "",
  errorNotice,
  onDismissNotice,
  onOpenSidebar,
  onSend,
  onStop,
  onLoadOlder,
  onA2uiAction,
  onFeedback,
  onResend,
  onAttachFile,
}: ChatViewProps): ReactNode {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [pendingAttachment, setPendingAttachment] = useState<AttachmentInfo | null>(null);
  const [artifact, setArtifact] = useState<{
    file: GeneratedFileInfo;
    threadId: string;
    messageId: string;
  } | null>(null);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [listening, setListening] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const recognitionRef = useRef<unknown>(null);
  const previousThreadRef = useRef<string | null>(null);
  const userInitials = initials(user.name, user.email);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const threadChanged = previousThreadRef.current !== (thread?.thread_id ?? null);
    previousThreadRef.current = thread?.thread_id ?? null;
    const nearBottom =
      element.scrollHeight - element.scrollTop - element.clientHeight < 220;
    if (threadChanged || nearBottom || streaming) {
      requestAnimationFrame(() => {
        element.scrollTop = element.scrollHeight;
      });
    }
  }, [messages, streaming, thread?.thread_id, loadingMessages]);

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 168)}px`;
  }, [draft]);

  useEffect(() => {
    setDraft("");
    setPendingAttachment(null);
    setArtifact(null);
  }, [thread?.thread_id]);

  useEffect(
    () => () => {
      const recognition = recognitionRef.current as { abort?: () => void } | null;
      recognition?.abort?.();
    },
    [],
  );

  // Download this conversation as a Markdown file.
  const handleExport = (): void => {
    const lines = [`# ${thread?.title || "Chat Bot conversation"}`, ""];
    for (const message of messages) {
      const label = message.role === "user" ? "You" : "Assistant";
      lines.push(`## ${label}`, "", messageText(message), "");
      for (const source of message.sources ?? []) {
        lines.push(`- Source: [${source.title}](${source.url})`);
      }
      if (message.sources?.length) lines.push("");
      for (const file of generatedFiles(message)) {
        lines.push(`- Generated file: [${file.name}](${file.download_url})`);
      }
      if (generatedFiles(message).length) lines.push("");
    }
    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `chat-${thread?.thread_id ?? "export"}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  // Upload the picked file and remember it for the next send.
  const handlePickFile = async (file: File | undefined): Promise<void> => {
    if (!file || !onAttachFile || uploadingFile) return;
    setUploadingFile(true);
    try {
      const uploaded = await onAttachFile(file);
      setPendingAttachment(uploaded);
    } catch {
      // Upload errors surface via the composer staying unchanged; user can retry.
    } finally {
      setUploadingFile(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  // Toggle browser speech dictation into the composer draft.
  const handleDictate = (): void => {
    const SpeechRecognitionCtor = (
      window as unknown as {
        SpeechRecognition?: new () => {
          lang: string;
          interimResults: boolean;
          onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
          onend: (() => void) | null;
          onerror: (() => void) | null;
          start: () => void;
          stop: () => void;
          abort: () => void;
        };
        webkitSpeechRecognition?: new () => {
          lang: string;
          interimResults: boolean;
          onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
          onend: (() => void) | null;
          onerror: (() => void) | null;
          start: () => void;
          stop: () => void;
          abort: () => void;
        };
      }
    ).SpeechRecognition ?? (window as unknown as { webkitSpeechRecognition?: never }).webkitSpeechRecognition;
    if (!SpeechRecognitionCtor) return;
    if (listening) {
      (recognitionRef.current as { stop?: () => void } | null)?.stop?.();
      setListening(false);
      return;
    }
    const recognition = new SpeechRecognitionCtor();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript ?? "";
      if (transcript) setDraft((previous) => `${previous}${previous ? " " : ""}${transcript}`);
    };
    recognition.onend = () => setListening(false);
    recognition.onerror = () => setListening(false);
    recognitionRef.current = recognition;
    recognition.start();
    setListening(true);
  };

  // Send the composer draft if it's ready.
  const submit = async (): Promise<void> => {
    const content = draft.trim();
    if ((!content && !pendingAttachment) || streaming || sending) return;
    setSending(true);
    try {
      const accepted = await onSend(
        content || `Please review the attached file: ${pendingAttachment?.name ?? ""}`,
        pendingAttachment ?? undefined,
      );
      if (accepted) {
        setDraft("");
        setPendingAttachment(null);
      }
    } finally {
      setSending(false);
      textareaRef.current?.focus();
    }
  };

  // Validate fields, then call sign-in or sign-up.
  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    void submit();
  };

  // Enter sends; Shift+Enter inserts a new line.
  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>): void => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  const empty = messages.length === 0 && !loadingMessages;
  const lastAssistantId =
    [...messages].reverse().find((message) => message.role === "assistant")?.message_id ??
    null;

  return (
    <main className="chat-main" id="main-content">
      <div className="sr-only" role="status" aria-live="polite">
        {streaming ? "Assistant is responding…" : ""}
      </div>
      <header className="chat-header">
        <button
          type="button"
          className="icon-button sidebar-toggle"
          onClick={onOpenSidebar}
          aria-label="Toggle navigation"
        >
          <MenuIcon size={20} />
        </button>
        <div className="chat-heading">
          <h1 className="chat-title">{thread?.title || "New chat"}</h1>
          {thread ? (
            <p className="chat-thread-id">Thread ID: {thread.thread_id}</p>
          ) : (
            <p className="chat-thread-id">Ask anything to start a thread</p>
          )}
        </div>
        <button
          type="button"
          className="icon-button"
          onClick={handleExport}
          disabled={messages.length === 0}
          aria-label="Export chat as Markdown"
          title="Export chat as Markdown"
        >
          <DownloadIcon size={18} />
        </button>
        <button
          type="button"
          className="icon-button theme-toggle"
          onClick={onToggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
        >
          {theme === "dark" ? <SunIcon size={19} /> : <MoonIcon size={19} />}
        </button>
      </header>

      <div className="messages-scroll" ref={scrollRef}>
        {loadingMessages ? (
          <div className="chat-loading" role="status">
            <OrbMark size={36} soft />
            <span>Loading conversation…</span>
          </div>
        ) : empty ? (
          <section className="empty-state" aria-label="Start a conversation">
            <WaveHero />
            <p className="empty-greeting">Hi {firstName(user.name, user.email)}</p>
            <h2 className="empty-question">
              How can I <span className="accent">help you</span> today?
            </h2>
            <div className="suggestion-list">
              {SUGGESTIONS.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className="suggestion-chip"
                  onClick={() => {
                    void onSend(suggestion);
                  }}
                  disabled={streaming}
                >
                  <SparkleIcon size={16} />
                  <span>{suggestion}</span>
                </button>
              ))}
            </div>
          </section>
        ) : (
          <div className="messages-column">
            {hasOlder && (
              <div className="load-older-wrap">
                <button
                  type="button"
                  className="load-older"
                  onClick={onLoadOlder}
                  disabled={loadingOlder}
                >
                  {loadingOlder ? "Loading earlier messages…" : "Load earlier messages"}
                </button>
              </div>
            )}
            {messages.map((message, index) => {
              let precedingUserText = "";
              for (let i = index - 1; i >= 0; i -= 1) {
                if (messages[i].role === "user") {
                  precedingUserText = messageText(messages[i]);
                  break;
                }
              }
              return (
                <MessageRow
                  key={message.message_id}
                  message={message}
                  userInitials={userInitials}
                  onAction={onA2uiAction}
                  onSuggest={(question) => {
                    void onSend(question);
                  }}
                  onFeedback={onFeedback}
                  onResend={onResend}
                  onPreviewFile={(file) =>
                    setArtifact({
                      file,
                      threadId: message.thread_id,
                      messageId: message.message_id,
                    })
                  }
                  precedingUserText={precedingUserText}
                  showSuggestions={message.message_id === lastAssistantId}
                  disableActions={streaming || actionPending}
                />
              );
            })}
          </div>
        )}
      </div>

      <div className="composer-area">
        {webSearching && (
          <div className="searching-row" role="status" aria-live="polite">
            <span className="searching-pill">
              <SearchIcon size={14} />
              <span>
                {searchQuery.startsWith("Creating ")
                  ? `${searchQuery.replace(/\s+$/, "")}…`
                  : `Searching the web${searchQuery ? ` for “${searchQuery}”` : ""}…`}
              </span>
            </span>
            <div className="search-progress" aria-hidden="true">
              <span />
            </div>
          </div>
        )}
        {errorNotice && (
          <div className="chat-notice" role="alert">
            <span>{errorNotice}</span>
            <button
              type="button"
              className="chat-notice-close"
              onClick={onDismissNotice}
              aria-label="Dismiss message"
            >
              <CloseIcon size={14} />
            </button>
          </div>
        )}
        <div
          className={`composer-shell${summaryCreated ? " is-summary-created" : ""}`}
        >
          {summaryCreated && (
            <div className="summary-pill" role="status" aria-live="polite">
              <SparkleIcon size={14} />
              <span>Summary created</span>
            </div>
          )}
          {pendingAttachment && (
            <div className="pending-attachment">
              <PaperclipIcon size={14} />
              <span>{pendingAttachment.name}</span>
              <button
                type="button"
                className="pending-remove"
                onClick={() => setPendingAttachment(null)}
                aria-label="Remove attachment"
              >
                <CloseIcon size={13} />
              </button>
            </div>
          )}
          <form
            className={`composer${summaryCreated ? " is-summary-created" : ""}`}
            onSubmit={handleSubmit}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt,.md,.markdown,.csv,.log"
              className="sr-only"
              aria-label="Attach a file"
              onChange={(event) => void handlePickFile(event.target.files?.[0])}
            />
            <button
              type="button"
              className="icon-button composer-tool"
              onClick={() => fileInputRef.current?.click()}
              disabled={streaming || uploadingFile || !onAttachFile}
              aria-label={uploadingFile ? "Uploading file…" : "Attach a file"}
              title="Attach a file (PDF, TXT, MD, CSV)"
            >
              <PaperclipIcon size={18} />
            </button>
            <label className="sr-only" htmlFor="composer-input">
              Message Chat Bot
            </label>
            <textarea
              id="composer-input"
              ref={textareaRef}
              className="composer-input"
              rows={1}
              placeholder={streaming ? "Writing a reply…" : "Message Chat Bot…"}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              maxLength={8000}
              aria-label="Message Chat Bot"
            />
            {"SpeechRecognition" in window || "webkitSpeechRecognition" in window ? (
              <button
                type="button"
                className={`icon-button composer-tool${listening ? " is-listening" : ""}`}
                onClick={handleDictate}
                disabled={streaming}
                aria-pressed={listening}
                aria-label={listening ? "Stop dictation" : "Dictate message"}
                title={listening ? "Stop dictation" : "Dictate message"}
              >
                <MicIcon size={18} />
              </button>
            ) : null}
            {streaming ? (
              <button
                type="button"
                className="send-button is-stop"
                onClick={onStop}
                aria-label="Stop generating"
                title="Stop generating"
              >
                <StopIcon size={15} />
              </button>
            ) : (
              <button
                type="submit"
                className="send-button"
                disabled={(!draft.trim() && !pendingAttachment) || sending || uploadingFile}
                aria-label="Send message"
                title="Send message"
              >
                <SendIcon size={19} />
              </button>
            )}
          </form>
        </div>
        <p className="composer-hint">
          Enter to send <span aria-hidden="true">·</span> Shift+Enter for a new line
        </p>
      </div>
      {artifact && (
        <ArtifactPreviewModal
          file={artifact.file}
          threadId={artifact.threadId}
          messageId={artifact.messageId}
          onClose={() => setArtifact(null)}
        />
      )}
    </main>
  );
}
