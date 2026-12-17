// Modal panels (memory editor, saved alerts, usage stats) shared by the sidebar.
import { useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  checkAlert,
  createAlert,
  deleteAlert,
  fetchMemory,
  fetchStats,
  listAlerts,
  patchMemory,
  patchThreadSummary,
} from "../api";
import type { AlertItem, Thread, UsageStats } from "../types";
import { CloseIcon, RefreshIcon, SparkleIcon, TrashIcon } from "./Icons";

type PanelKind = "memory" | "alerts" | "stats";

// Shared modal shell with backdrop click and Escape to close.
function ModalShell({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}): ReactNode {
  useEffect(() => {
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="dialog modal-card" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close panel">
            <CloseIcon size={17} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

// Readable error text for panel actions.
function panelError(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

// One editable memory bullet: a category label plus its text.
interface Fact {
  label: string;
  text: string;
}

const FACT_LABELS = [
  "Likes / preferences",
  "Dislikes / avoid",
  "Goals & ongoing work",
  "Goals / tasks",
  "Constraints / context",
  "Decisions",
  "Open loops",
  "Note",
];

// Parse stored "- **Label:** text" bullets into editable fact rows.
function parseFacts(summary: string): Fact[] {
  const facts: Fact[] = [];
  for (const rawLine of summary.split("\n")) {
    const line = rawLine.trim();
    if (!line) continue;
    const match = line.match(/^[-*•]\s*\*\*(.+?):\*\*\s*(.*)$/);
    if (match) {
      facts.push({ label: match[1].trim(), text: match[2].trim() });
    } else {
      facts.push({ label: "Note", text: line.replace(/^[-*•]\s*/, "") });
    }
  }
  return facts;
}

// Serialize fact rows back into the stored bullet format.
function serializeFacts(facts: Fact[]): string {
  return facts
    .filter((fact) => fact.text.trim())
    .map((fact) => `- **${fact.label}:** ${fact.text.trim()}`)
    .join("\n");
}

// Editable list of memory facts with add/remove and per-row category picker.
function FactEditor({
  title,
  facts,
  onChange,
}: {
  title: string;
  facts: Fact[];
  onChange: (facts: Fact[]) => void;
}): ReactNode {
  const [newLabel, setNewLabel] = useState("Likes / preferences");
  const [newText, setNewText] = useState("");

  const addFact = (): void => {
    const text = newText.trim();
    if (!text) return;
    onChange([...facts, { label: newLabel, text }]);
    setNewText("");
  };

  return (
    <section className="memory-section">
      <div className="memory-section-head">
        <h3>{title}</h3>
        <span className="memory-count">
          {facts.length} {facts.length === 1 ? "fact" : "facts"}
        </span>
      </div>
      {facts.length === 0 ? (
        <p className="panel-empty">Nothing here yet — add a fact below.</p>
      ) : (
        <div className="fact-list">
          {facts.map((fact, index) => (
            <div className="fact-row" key={`${fact.label}-${index}`}>
              <select
                className="fact-select"
                value={fact.label}
                onChange={(event) =>
                  onChange(
                    facts.map((item, i) =>
                      i === index ? { ...item, label: event.target.value } : item,
                    ),
                  )
                }
                aria-label="Fact category"
              >
                {FACT_LABELS.map((label) => (
                  <option key={label} value={label}>
                    {label}
                  </option>
                ))}
                {!FACT_LABELS.includes(fact.label) && (
                  <option key={fact.label} value={fact.label}>
                    {fact.label}
                  </option>
                )}
              </select>
              <input
                type="text"
                className="fact-input"
                value={fact.text}
                onChange={(event) =>
                  onChange(
                    facts.map((item, i) =>
                      i === index ? { ...item, text: event.target.value } : item,
                    ),
                  )
                }
                aria-label="Fact text"
                maxLength={400}
              />
              <button
                type="button"
                className="msg-action-btn fact-remove"
                onClick={() => onChange(facts.filter((_item, i) => i !== index))}
                aria-label="Remove fact"
              >
                <TrashIcon size={15} />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="fact-add">
        <select
          className="fact-select"
          value={newLabel}
          onChange={(event) => setNewLabel(event.target.value)}
          aria-label="New fact category"
        >
          {FACT_LABELS.map((label) => (
            <option key={label} value={label}>
              {label}
            </option>
          ))}
        </select>
        <input
          type="text"
          className="fact-input"
          value={newText}
          onChange={(event) => setNewText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              addFact();
            }
          }}
          placeholder="Add a fact, e.g. calm weekend trips from Delhi"
          maxLength={400}
          aria-label="New fact text"
        />
        <button
          type="button"
          className="secondary-button fact-add-btn"
          onClick={addFact}
          disabled={!newText.trim()}
        >
          Add
        </button>
      </div>
    </section>
  );
}

// Memory editor: view/edit the global summary and the active thread summary as facts.
export function MemoryPanel({
  thread,
  onClose,
  onUpdated,
}: {
  thread: Thread | null;
  onClose: () => void;
  onUpdated: () => void;
}): ReactNode {
  const [globalFacts, setGlobalFacts] = useState<Fact[]>([]);
  const [threadFacts, setThreadFacts] = useState<Fact[]>(() => parseFacts(thread?.summary ?? ""));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const memory = await fetchMemory();
        if (!cancelled) setGlobalFacts(parseFacts(memory.global_summary));
      } catch (caught) {
        if (!cancelled) setError(panelError(caught, "Could not load your memory."));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    setThreadFacts(parseFacts(thread?.summary ?? ""));
  }, [thread?.thread_id]);

  const save = async (): Promise<void> => {
    if (busy) return;
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await patchMemory(serializeFacts(globalFacts));
      if (thread) {
        await patchThreadSummary(thread.thread_id, serializeFacts(threadFacts));
      }
      setSaved(true);
      onUpdated();
    } catch (caught) {
      setError(panelError(caught, "Could not save memory. Try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalShell title="What I remember" onClose={onClose}>
      <p className="panel-note">
        These facts guide future replies. Edit or remove any of them anytime —
        greetings never use them, and preferences here act as standing style rules.
      </p>
      {error && (
        <div className="form-error" role="alert">
          {error}
        </div>
      )}
      <FactEditor title="Your memory across chats" facts={globalFacts} onChange={setGlobalFacts} />
      {thread && (
        <FactEditor title="This thread" facts={threadFacts} onChange={setThreadFacts} />
      )}
      {saved && (
        <p className="panel-saved" role="status">
          Saved — future replies will use the updated memory.
        </p>
      )}
      <div className="dialog-actions modal-actions">
        <button type="button" className="secondary-button" onClick={onClose}>
          Done
        </button>
        <button
          type="button"
          className="primary-button panel-save"
          onClick={() => void save()}
          disabled={busy}
        >
          {busy ? "Saving…" : "Save memory"}
        </button>
      </div>
    </ModalShell>
  );
}

// Saved search alerts: create, check for fresh results, and delete.
export function AlertsPanel({ onClose }: { onClose: () => void }): ReactNode {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [query, setQuery] = useState("");
  const [location, setLocation] = useState("");
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = async (): Promise<void> => {
    try {
      setAlerts(await listAlerts());
    } catch (caught) {
      setError(panelError(caught, "Could not load your alerts."));
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const add = async (): Promise<void> => {
    if (!query.trim() || busyId) return;
    setBusyId("creating");
    setError("");
    try {
      await createAlert({
        query: query.trim(),
        location: location.trim() || undefined,
        time_range: "week",
      });
      setQuery("");
      setLocation("");
      await load();
    } catch (caught) {
      setError(panelError(caught, "Could not create that alert."));
    } finally {
      setBusyId("");
    }
  };

  const check = async (alert: AlertItem): Promise<void> => {
    setBusyId(alert.alert_id);
    setError("");
    setNotice("");
    try {
      const result = await checkAlert(alert.alert_id);
      setNotice(
        result.new_count > 0
          ? `${result.new_count} new result${result.new_count === 1 ? "" : "s"} for “${alert.query}”.`
          : `No new results for “${alert.query}” yet.`,
      );
      await load();
    } catch (caught) {
      setError(panelError(caught, "Check failed. Try again in a moment."));
    } finally {
      setBusyId("");
    }
  };

  const remove = async (alert: AlertItem): Promise<void> => {
    setBusyId(alert.alert_id);
    try {
      await deleteAlert(alert.alert_id);
      await load();
    } catch (caught) {
      setError(panelError(caught, "Could not delete that alert."));
    } finally {
      setBusyId("");
    }
  };

  return (
    <ModalShell title="Job & news alerts" onClose={onClose}>
      <p className="panel-note">
        Save a search (for example “Flutter developer jobs” in Mohali), then tap
        Check to see only fresh results since your last check.
      </p>
      {error && (
        <div className="form-error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <p className="panel-saved" role="status">
          {notice}
        </p>
      )}
      <div className="alert-create">
        <label className="field">
          <span className="field-label">What to watch</span>
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Flutter developer jobs"
            maxLength={300}
          />
        </label>
        <label className="field">
          <span className="field-label">Location (optional)</span>
          <input
            type="text"
            value={location}
            onChange={(event) => setLocation(event.target.value)}
            placeholder="Mohali"
            maxLength={120}
          />
        </label>
        <button
          type="button"
          className="primary-button panel-save"
          onClick={() => void add()}
          disabled={!query.trim() || busyId === "creating"}
        >
          {busyId === "creating" ? "Adding…" : "Add alert"}
        </button>
      </div>
      <div className="alert-list">
        {alerts.length === 0 ? (
          <p className="panel-empty">No alerts yet. Add one above to start watching.</p>
        ) : (
          alerts.map((alert) => (
            <div className="alert-row" key={alert.alert_id}>
              <span className="alert-copy">
                <strong>{alert.query}</strong>
                <span>
                  {[alert.location, `last ${alert.time_range}`].filter(Boolean).join(" · ")}
                  {alert.last_checked_at
                    ? ` · checked ${new Date(alert.last_checked_at).toLocaleDateString()}`
                    : " · never checked"}
                  {alert.last_new_count > 0 ? ` · ${alert.last_new_count} new` : ""}
                </span>
              </span>
              <button
                type="button"
                className="msg-action-btn"
                onClick={() => void check(alert)}
                disabled={busyId === alert.alert_id}
              >
                <RefreshIcon size={14} />
                {busyId === alert.alert_id ? "Checking…" : "Check"}
              </button>
              <button
                type="button"
                className="msg-action-btn"
                onClick={() => void remove(alert)}
                disabled={busyId === alert.alert_id}
                aria-label={`Delete alert ${alert.query}`}
              >
                <TrashIcon size={14} />
              </button>
            </div>
          ))
        )}
      </div>
    </ModalShell>
  );
}

// Usage stats cards computed from your stored messages.
export function StatsPanel({ onClose }: { onClose: () => void }): ReactNode {
  const [stats, setStats] = useState<UsageStats | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await fetchStats();
        if (!cancelled) setStats(data);
      } catch (caught) {
        if (!cancelled) setError(panelError(caught, "Could not load usage stats."));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const cards: Array<{ label: string; value: string }> = stats
    ? [
        { label: "Threads", value: String(stats.thread_count) },
        { label: "Messages", value: String(stats.message_count) },
        {
          label: "Avg first token",
          value:
            stats.avg_ttft_ms === null
              ? "—"
              : stats.avg_ttft_ms < 1000
                ? `${Math.round(stats.avg_ttft_ms)} ms`
                : `${(stats.avg_ttft_ms / 1000).toFixed(2)} s`,
        },
        { label: "Tool calls", value: String(stats.tool_calls) },
        { label: "Web searches", value: String(stats.searches) },
        { label: "Assistant replies", value: String(stats.assistant_count) },
      ]
    : [];

  return (
    <ModalShell title="Your usage" onClose={onClose}>
      {error && (
        <div className="form-error" role="alert">
          {error}
        </div>
      )}
      {!stats && !error ? (
        <p className="panel-empty">Loading your usage…</p>
      ) : (
        <div className="stats-grid">
          {cards.map((card) => (
            <div className="stat-card" key={card.label}>
              <span className="stat-value">{card.value}</span>
              <span className="stat-label">{card.label}</span>
            </div>
          ))}
        </div>
      )}
      <p className="panel-note">
        <SparkleIcon size={13} /> First-token time includes any web search for that
        reply, so searched answers naturally take a little longer.
      </p>
      <div className="dialog-actions">
        <button type="button" className="secondary-button" onClick={onClose}>
          Done
        </button>
      </div>
    </ModalShell>
  );
}

export type { PanelKind };
