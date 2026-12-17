// Designed artifact window for previewing generated documents before download.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ApiError, fetchGeneratedFilePreview } from "../api";
import type {
  GeneratedFileInfo,
  GeneratedFilePreview,
  PreviewBlock,
  PreviewCell,
} from "../types";
import { CloseIcon, DownloadIcon, FileIcon } from "./Icons";
import { MarkdownText } from "./MarkdownText";

// Short format badge for a generated filename, like "PDF" or "XLSX".
function artifactBadge(name: string): string {
  const extension = name.split(".").pop() ?? "FILE";
  return extension.toUpperCase().slice(0, 5) || "FILE";
}

// Human-friendly description of the file's format.
function artifactKind(file: GeneratedFileInfo): string {
  const lower = file.name.toLowerCase();
  if (lower.endsWith(".xlsx") || lower.endsWith(".xls")) return "Excel spreadsheet";
  if (lower.endsWith(".docx") || lower.endsWith(".doc")) return "Word document";
  if (lower.endsWith(".pdf")) return "PDF document";
  if (lower.endsWith(".csv")) return "CSV data";
  if (lower.endsWith(".json")) return "JSON file";
  if (lower.endsWith(".md") || lower.endsWith(".markdown")) return "Markdown file";
  if (lower.endsWith(".txt")) return "Text file";
  return "Generated file";
}

// Human-friendly file size such as "4.9 KB" or "1.4 MB".
function artifactSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(bytes >= 10 * 1024 ? 0 : 1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// Turn a preview cell into readable text (numbers use the user's locale).
function cellText(value: PreviewCell | undefined): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") {
    return Number.isFinite(value) ? new Intl.NumberFormat().format(value) : "";
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

// True for numeric cells so the table can right-align them.
function isNumericCell(value: PreviewCell | undefined): boolean {
  return typeof value === "number" && Number.isFinite(value);
}

// Styled spreadsheet/CSV table with a sticky header and row numbers.
function ArtifactTable({
  headers,
  rows,
  rowCount,
}: {
  headers: PreviewCell[];
  rows: PreviewCell[][];
  rowCount: number;
}): ReactNode {
  const columnCount = Math.max(
    headers.length,
    ...rows.map((row) => row.length),
    0,
  );
  if (columnCount === 0) {
    return <p className="artifact-empty-note">This table has no columns.</p>;
  }
  return (
    <>
      <div
        className="artifact-table-wrap"
        role="region"
        aria-label="Table preview"
        tabIndex={0}
      >
        <table className="artifact-table">
          <thead>
            <tr>
              <th className="artifact-row-gutter" scope="col" aria-label="Row number">
                #
              </th>
              {Array.from({ length: columnCount }, (_, index) => (
                <th key={index} scope="col">
                  {cellText(headers[index]) || `Column ${index + 1}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td className="artifact-table-empty" colSpan={columnCount + 1}>
                  No rows in this table.
                </td>
              </tr>
            ) : (
              rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  <th className="artifact-row-gutter" scope="row">
                    {rowIndex + 1}
                  </th>
                  {Array.from({ length: columnCount }, (_, colIndex) => {
                    const value = row[colIndex];
                    return (
                      <td
                        key={colIndex}
                        className={isNumericCell(value) ? "is-num" : undefined}
                      >
                        {cellText(value)}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      {rowCount > rows.length ? (
        <p className="artifact-note">
          Showing the first {rows.length} of {rowCount} rows.
        </p>
      ) : null}
    </>
  );
}

// Excel artifact: sheet header bar, styled table, and a sheet tab strip.
function SpreadsheetArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  const sheetName = preview.sheet_name || preview.title || "Sheet1";
  return (
    <article className="artifact-paper artifact-paper--wide">
      <div className="artifact-sheet-bar">
        <div>
          <p className="artifact-paper-kicker">Spreadsheet preview</p>
          <h3 className="artifact-paper-title">{preview.title || sheetName}</h3>
        </div>
        <span className="artifact-count-pill">
          {preview.row_count} {preview.row_count === 1 ? "row" : "rows"} ·{" "}
          {preview.headers.length} {preview.headers.length === 1 ? "column" : "columns"}
        </span>
      </div>
      <ArtifactTable
        headers={preview.headers}
        rows={preview.rows}
        rowCount={preview.row_count}
      />
      <div className="artifact-sheet-tabs" aria-label="Worksheet">
        <span className="artifact-sheet-tab">
          <span className="artifact-sheet-tab-dot" aria-hidden="true" />
          {sheetName}
        </span>
      </div>
    </article>
  );
}

// CSV artifact: table-focused paper with a compact data summary.
function TableArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  return (
    <article className="artifact-paper artifact-paper--wide">
      <div className="artifact-sheet-bar">
        <div>
          <p className="artifact-paper-kicker">Table preview</p>
          <h3 className="artifact-paper-title">{preview.title || "CSV data"}</h3>
        </div>
        <span className="artifact-count-pill">
          {preview.row_count} {preview.row_count === 1 ? "row" : "rows"} ·{" "}
          {preview.headers.length} {preview.headers.length === 1 ? "column" : "columns"}
        </span>
      </div>
      <ArtifactTable
        headers={preview.headers}
        rows={preview.rows}
        rowCount={preview.row_count}
      />
    </article>
  );
}

// Render one Word/PDF body block with document-like typography.
function DocumentBlock({ block }: { block: PreviewBlock }): ReactNode {
  if (block.type === "heading1") {
    return <h4 className="artifact-h1">{block.text}</h4>;
  }
  if (block.type === "heading2") {
    return <h5 className="artifact-h2">{block.text}</h5>;
  }
  if (block.type === "bullet") {
    return (
      <p className="artifact-bullet">
        <span className="artifact-bullet-dot" aria-hidden="true" />
        <span>{block.text}</span>
      </p>
    );
  }
  return <p className="artifact-paragraph">{block.text}</p>;
}

// Word/PDF artifact: a paper page with title, flow blocks, and optional table.
function DocumentArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  const hasTable = preview.headers.length > 0 || preview.rows.length > 0;
  return (
    <article className={`artifact-paper${hasTable ? " artifact-paper--wide" : ""}`}>
      <p className="artifact-paper-kicker">Document preview</p>
      <h3 className="artifact-doc-title">{preview.title || preview.name}</h3>
      <div className="artifact-rule" aria-hidden="true" />
      {preview.blocks.length > 0 ? (
        <div className="artifact-blocks">
          {preview.blocks.map((block, index) => (
            <DocumentBlock block={block} key={index} />
          ))}
        </div>
      ) : null}
      {hasTable ? (
        <div className="artifact-doc-table">
          <ArtifactTable
            headers={preview.headers}
            rows={preview.rows}
            rowCount={preview.row_count}
          />
        </div>
      ) : null}
    </article>
  );
}

// Markdown artifact: rendered in the paper page with document typography.
function MarkdownArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  return (
    <article className="artifact-paper">
      <p className="artifact-paper-kicker">Markdown preview</p>
      <div className="artifact-rule" aria-hidden="true" />
      <MarkdownText text={preview.content} className="artifact-markdown" />
    </article>
  );
}

// Plain-text artifact: a clean paper page with wrapped text.
function TextArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  return (
    <article className="artifact-paper">
      <p className="artifact-paper-kicker">Text preview</p>
      <h3 className="artifact-paper-title">{preview.title || preview.name}</h3>
      <div className="artifact-rule" aria-hidden="true" />
      <pre className="artifact-plain">{preview.content}</pre>
    </article>
  );
}

// JSON artifact: dark code panel with line numbers and horizontal scroll.
function JsonArtifact({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  const lines = preview.content.replace(/\r\n/g, "\n").split("\n");
  return (
    <article className="artifact-paper">
      <p className="artifact-paper-kicker">JSON preview</p>
      <div className="artifact-code-head">
        <h3 className="artifact-paper-title">{preview.title || preview.name}</h3>
        <span className="artifact-code-count">
          {lines.length} {lines.length === 1 ? "line" : "lines"}
        </span>
      </div>
      <div
        className="artifact-code"
        role="region"
        aria-label="JSON content"
        tabIndex={0}
      >
        {lines.map((line, index) => (
          <div className="artifact-code-row" key={index}>
            <span className="artifact-code-line" aria-hidden="true">
              {index + 1}
            </span>
            <code>{line || " "}</code>
          </div>
        ))}
      </div>
    </article>
  );
}

// Pick the preview presentation that matches the fetched artifact kind.
function PreviewContent({ preview }: { preview: GeneratedFilePreview }): ReactNode {
  switch (preview.kind) {
    case "spreadsheet":
      return <SpreadsheetArtifact preview={preview} />;
    case "table":
      return <TableArtifact preview={preview} />;
    case "document":
      return <DocumentArtifact preview={preview} />;
    case "markdown":
      return <MarkdownArtifact preview={preview} />;
    case "text":
      return <TextArtifact preview={preview} />;
    case "json":
      return <JsonArtifact preview={preview} />;
    default:
      return (
        <div className="artifact-empty">
          <span className="artifact-empty-icon" aria-hidden="true">
            <FileIcon size={26} />
          </span>
          <h3>Preview not available for this format</h3>
          <p>Download the file to open it in a native app.</p>
        </div>
      );
  }
}

// Window-sized skeleton shown while the preview content loads.
function ArtifactLoading(): ReactNode {
  return (
    <div className="artifact-loading" role="status" aria-live="polite">
      <div className="artifact-loading-sheet" aria-hidden="true">
        <span className="artifact-skeleton artifact-skeleton--title" />
        <span className="artifact-skeleton artifact-skeleton--short" />
        <span className="artifact-skeleton" />
        <span className="artifact-skeleton" />
        <span className="artifact-skeleton artifact-skeleton--mid" />
        <span className="artifact-skeleton" />
      </div>
      <p>Preparing preview…</p>
    </div>
  );
}

// Modal artifact window that fetches and displays one generated file's preview.
export function ArtifactPreviewModal({
  file,
  threadId,
  messageId,
  onClose,
}: {
  file: GeneratedFileInfo;
  threadId: string;
  messageId: string;
  onClose: () => void;
}): ReactNode {
  const [preview, setPreview] = useState<GeneratedFilePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    return () => previousFocus?.focus?.();
  }, []);

  useEffect(() => {
    const handleKey = (event: globalThis.KeyboardEvent): void => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const root = dialogRef.current;
      if (!root) return;
      const focusable = Array.from(
        root.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setPreview(null);
    void fetchGeneratedFilePreview(threadId, messageId, file.file_id)
      .then((data) => {
        if (!cancelled) setPreview(data);
      })
      .catch((caught: unknown) => {
        if (cancelled) return;
        if (caught instanceof ApiError && caught.status === 401) {
          setError("Your session expired. Refresh the page and sign in again.");
        } else if (caught instanceof Error && caught.message) {
          setError(caught.message);
        } else {
          setError("Could not load this preview. Try again in a moment.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt, file.file_id, messageId, threadId]);

  return (
    <div
      className="dialog-backdrop artifact-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="artifact-window"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={dialogRef}
      >
        <header className="artifact-header">
          <span className="artifact-badge" aria-hidden="true">
            {artifactBadge(file.name)}
          </span>
          <div className="artifact-head-copy">
            <p className="artifact-kicker">Artifact preview</p>
            <h2 className="artifact-title" id={titleId}>
              {file.name}
            </h2>
            <p className="artifact-meta">
              {artifactKind(file)}
              {file.size_bytes > 0 ? ` · ${artifactSize(file.size_bytes)}` : ""}
            </p>
          </div>
          <div className="artifact-toolbar">
            <a
              className="artifact-download"
              href={file.download_url}
              download={file.name}
              aria-label={`Download ${file.name}`}
            >
              <DownloadIcon size={16} />
              <span>Download</span>
            </a>
            <button
              ref={closeRef}
              type="button"
              className="icon-button artifact-close"
              onClick={onClose}
              aria-label="Close artifact preview"
              title="Close preview"
            >
              <CloseIcon size={18} />
            </button>
          </div>
        </header>
        <div className="artifact-body">
          {loading ? (
            <ArtifactLoading />
          ) : error ? (
            <div className="artifact-empty" role="alert">
              <span className="artifact-empty-icon" aria-hidden="true">
                <FileIcon size={26} />
              </span>
              <h3>Preview unavailable</h3>
              <p>{error}</p>
              <div className="artifact-empty-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setAttempt((value) => value + 1)}
                >
                  Try again
                </button>
                <a
                  className="primary-button"
                  href={file.download_url}
                  download={file.name}
                >
                  Download file
                </a>
              </div>
            </div>
          ) : preview ? (
            <PreviewContent preview={preview} />
          ) : null}
        </div>
      </div>
    </div>
  );
}
