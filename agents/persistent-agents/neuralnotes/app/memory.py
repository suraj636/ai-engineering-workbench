from __future__ import annotations

from pathlib import Path

from .db import Store
from .utils import utc_now_iso

TAG_LABELS = {
    "useful": "useful",
    "too_long": "too long",
    "too_basic": "not technical enough",
    "too_technical": "too technical",
    "too_hypey": "too hypey",
    "off_topic": "off topic",
}

TAG_DIRECTIVES = {
    "useful": "Keep the current format: compact overview, concrete key points, and a clear why-it-matters line.",
    "too_long": "Make briefings shorter and denser. Lead with the core fact in one or two sentences and trim background.",
    "too_basic": "Go deeper technically: include architecture, APIs, benchmarks, mechanisms, and trade-offs.",
    "too_technical": "Explain jargon plainly on first use and put practical impact before low-level detail.",
    "too_hypey": "Use neutral, evidence-led language. Strip marketing adjectives and unsupported superlatives.",
    "off_topic": "Stay tightly focused on concrete product, research, and engineering updates; skip routine corporate or policy news unless it changes the technical landscape.",
}


class Memory:
    """Feedback and discoveries distilled into prompt context and auditable files."""

    def __init__(self, store: Store, memory_dir: Path | None = None):
        self.store = store
        self.memory_dir = Path(memory_dir) if memory_dir else None
        if self.memory_dir:
            self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.refresh()

    def _write_file(self, name: str, content: str) -> None:
        if self.memory_dir:
            (self.memory_dir / name).write_text(content, encoding="utf-8")

    def refresh(self) -> dict:
        counts = self.store.feedback_counts()
        directives = [
            TAG_DIRECTIVES[tag]
            for tag, _count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
            if tag in TAG_DIRECTIVES
        ]
        recent = self.store.list_feedback(limit=50)
        notes = [
            {"note": item["note"], "created_at": item["created_at"]}
            for item in recent
            if item.get("note")
        ][:10]
        item_rows = self.store.list_feedback_items(limit=100)
        liked: list[str] = []
        disliked: list[str] = []
        for row in item_rows:
            title = row.get("article_title") or row.get("article_url") or "Untitled"
            target = liked if row["sentiment"] == "more" else disliked
            if title not in target:
                target.append(title)
        liked = liked[:8]
        disliked = disliked[:8]
        updated_at = utc_now_iso()
        self.store.set_preference("style_directives", directives)
        self.store.set_preference("recent_notes", notes)
        self.store.set_preference("liked_articles", liked)
        self.store.set_preference("disliked_articles", disliked)
        self.store.set_preference("feedback_counts", counts)
        self.store.set_preference("memory_updated_at", updated_at)
        snapshot = self.snapshot()
        self._write_file("profile.md", self._render_profile(snapshot))
        return snapshot

    def _render_profile(self, snapshot: dict) -> str:
        lines = [
            "# Reader profile memory",
            "",
            f"Updated: {snapshot.get('updated_at') or 'unknown'}",
            "",
            "## Presentation rules",
        ]
        if snapshot["directives"]:
            lines.extend(f"- {item}" for item in snapshot["directives"])
        else:
            lines.append("- No explicit style feedback yet; use the default study-note style.")
        if snapshot["recent_notes"]:
            lines.extend(["", "## Recent reader notes"])
            for item in snapshot["recent_notes"]:
                lines.append(f"- ({item['created_at'][:10]}) {item['note']}")
        if snapshot["liked_articles"]:
            lines.extend(["", "## More like this"])
            lines.extend(f"- {title}" for title in snapshot["liked_articles"])
        if snapshot["disliked_articles"]:
            lines.extend(["", "## Less like this"])
            lines.extend(f"- {title}" for title in snapshot["disliked_articles"])
        if snapshot.get("discoveries"):
            lines.extend(["", "## Operational discoveries"])
            lines.extend(f"- {item}" for item in snapshot["discoveries"])
        return "\n".join(lines).strip() + "\n"

    def set_discoveries(self, notes: list[str]) -> None:
        cleaned = [str(note).strip() for note in notes if str(note).strip()]
        self.store.set_preference("discoveries", cleaned[:20])
        self.store.set_preference("memory_updated_at", utc_now_iso())
        lines = ["# Operational discoveries", ""]
        lines.extend(f"- {note}" for note in cleaned) if cleaned else lines.append("- No discoveries yet.")
        self._write_file("discoveries.md", "\n".join(lines).strip() + "\n")
        self._write_file("profile.md", self._render_profile(self.snapshot()))

    def write_heartbeat_checklist(self, content: str) -> None:
        self._write_file("heartbeat.md", content.strip() + "\n")

    def append_dream_log(self, content: str) -> None:
        if not self.memory_dir:
            return
        path = self.memory_dir / "dream-log.md"
        header = "" if path.exists() else "# Dream log\n\nScheduled memory compaction runs.\n\n"
        with path.open("a", encoding="utf-8") as handle:
            if header:
                handle.write(header)
            handle.write(content.strip() + "\n\n")

    def snapshot(self) -> dict:
        return {
            "directives": self.store.get_preference("style_directives", []),
            "recent_notes": self.store.get_preference("recent_notes", []),
            "liked_articles": self.store.get_preference("liked_articles", []),
            "disliked_articles": self.store.get_preference("disliked_articles", []),
            "feedback_counts": self.store.get_preference("feedback_counts", {}),
            "discoveries": self.store.get_preference("discoveries", []),
            "updated_at": self.store.get_preference("memory_updated_at"),
        }

    def context(self) -> str:
        snap = self.snapshot()
        lines = ["Learned presentation preferences:"]
        if snap["directives"]:
            lines.extend(f"- {directive}" for directive in snap["directives"])
        else:
            lines.append("- No explicit style feedback yet; use the default study-note style.")
        if snap["recent_notes"]:
            lines.append("")
            lines.append("Recent reader notes:")
            for item in snap["recent_notes"]:
                lines.append(f"- {item['note']}")
        if snap["liked_articles"]:
            lines.append("")
            lines.append("Articles the reader marked 'more like this':")
            lines.extend(f"- {title}" for title in snap["liked_articles"])
        if snap["disliked_articles"]:
            lines.append("")
            lines.append("Articles the reader marked 'less like this':")
            lines.extend(f"- {title}" for title in snap["disliked_articles"])
        if snap.get("discoveries"):
            lines.append("")
            lines.append("Recent operational discoveries:")
            lines.extend(f"- {note}" for note in snap["discoveries"][:8])
        return "\n".join(lines)
