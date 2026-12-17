// Renders assistant Markdown (with tables) safely as React.
import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Render Markdown with GFM tables into safe React elements.
export function MarkdownText({
  text,
  className,
}: {
  text: string;
  className?: string;
}): ReactNode {
  return (
    <div className={`md${className ? ` ${className}` : ""}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </div>
  );
}
