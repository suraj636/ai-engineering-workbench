// Shared TS shapes for users, threads, messages, and A2UI payloads.
export interface User {
  user_id: string;
  name: string;
  email: string;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  csrf_token: string;
}

export interface Thread {
  thread_id: string;
  title: string;
  summary: string;
  summary_version: number;
  summary_updated_at: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ThreadListResponse {
  items: Thread[];
  next_cursor: string | null;
}

export interface MessagePart {
  type: "text" | "a2ui" | "file" | "generated_file";
  payload: Record<string, unknown>;
}

export interface GeneratedFileInfo {
  file_id: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  download_url: string;
  preview_url?: string;
}

export interface PreviewBlock {
  type: string;
  text: string;
}

export type PreviewCell = string | number | boolean | null;

export interface GeneratedFilePreview {
  file_id: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  kind: string;
  title: string;
  sheet_name?: string | null;
  headers: PreviewCell[];
  rows: PreviewCell[][];
  row_count: number;
  blocks: PreviewBlock[];
  content: string;
}

export interface ToolTrace {
  tool: string;
  label: string;
  status: string;
  duration_ms: number;
  sources_count: number;
  file_id?: string | null;
  file_name?: string | null;
  mime_type?: string | null;
  size_bytes?: number | null;
}

export interface AlertItem {
  alert_id: string;
  query: string;
  location: string | null;
  time_range: string;
  created_at: string;
  last_checked_at: string | null;
  last_new_count: number;
}

export interface AlertCheckResult {
  alert: AlertItem;
  new_sources: Source[];
  new_count: number;
}

export interface MemoryInfo {
  global_summary: string;
  included_thread_ids: string[];
  summary_version: number;
  updated_at: string | null;
}

export interface AttachmentInfo {
  attachment_id: string;
  name: string;
  char_count: number;
  chunk_count: number;
  created_at: string;
}

export interface UsageStats {
  message_count: number;
  assistant_count: number;
  thread_count: number;
  avg_ttft_ms: number | null;
  tool_calls: number;
  searches: number;
}

export interface Source {
  title: string;
  url: string;
  snippet?: string;
  published_date?: string | null;
  score?: number | null;
}

export type MessageStatus = "pending" | "streaming" | "completed" | "failed";

export interface Message {
  message_id: string;
  thread_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string | null;
  parts: MessagePart[];
  suggested_questions?: string[];
  sources?: Source[];
  ttft_ms?: number | null;
  feedback?: string | null;
  tool_trace?: ToolTrace[];
  status: MessageStatus;
  model?: string | null;
  usage?: { input_tokens: number; output_tokens: number } | null;
  request_id?: string | null;
  error_code?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface MessageListResponse {
  items: Message[];
  next_cursor: string | null;
}

export interface A2UIMessage {
  version: string;
  createSurface?: Record<string, unknown>;
  updateComponents?: Record<string, unknown>;
  updateDataModel?: Record<string, unknown>;
  deleteSurface?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface A2UIAction {
  name: string;
  context: Record<string, unknown>;
}

export interface ActionResponse {
  user_message: Message;
  assistant_message: Message;
  summary_due?: boolean;
}

export interface TokenUsage {
  input_tokens: number;
  output_tokens: number;
}

export interface StreamCallbacks {
  onEvent: (event: string, data: Record<string, unknown>) => void;
}
