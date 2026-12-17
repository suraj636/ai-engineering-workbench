// Desktop sidebar + mobile drawer with thread history and profile menu.
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Thread, User } from "../types";
import { groupThreads, initials } from "../utils";
import {
  BellIcon,
  ChartIcon,
  ChatBubbleIcon,
  ChevronIcon,
  CloseIcon,
  LogOutIcon,
  OrbMark,
  PlusIcon,
  SparkleIcon,
  TrashIcon,
} from "./Icons";

interface SidebarProps {
  user: User;
  threads: Thread[];
  activeThreadId: string | null;
  open: boolean;
  collapsed?: boolean;
  creatingThread: boolean;
  onClose: () => void;
  onCollapse?: () => void;
  onNewChat: () => void;
  onSelectThread: (threadId: string) => void;
  onRequestDelete: (thread: Thread) => void;
  onSignOut: () => void;
  onOpenPanel?: (panel: "memory" | "alerts" | "stats") => void;
}

// Thread list, New chat, and profile/sign-out menu.
export function Sidebar({
  user,
  threads,
  activeThreadId,
  open,
  collapsed = false,
  creatingThread,
  onClose,
  onCollapse,
  onNewChat,
  onSelectThread,
  onRequestDelete,
  onSignOut,
  onOpenPanel,
}: SidebarProps): ReactNode {
  // Top-right button: close the drawer on mobile, collapse the panel on desktop.
  const handlePanelClose = (): void => {
    if (window.matchMedia("(max-width: 900px)").matches) {
      onClose();
    } else {
      onCollapse?.();
    }
  };

  const [menuOpen, setMenuOpen] = useState(false);
  const profileRef = useRef<HTMLDivElement | null>(null);
  const groups = groupThreads(threads);

  useEffect(() => {
    if (!menuOpen) return;
    const handlePointer = (event: MouseEvent | TouchEvent): void => {
      if (
        profileRef.current &&
        event.target instanceof Node &&
        !profileRef.current.contains(event.target)
      ) {
        setMenuOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", handlePointer);
    document.addEventListener("touchstart", handlePointer);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handlePointer);
      document.removeEventListener("touchstart", handlePointer);
      document.removeEventListener("keydown", handleKey);
    };
  }, [menuOpen]);

  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open, onClose]);

  return (
    <>
      <button
        type="button"
        className={`sidebar-backdrop${open ? " is-visible" : ""}`}
        onClick={onClose}
        aria-label="Close navigation"
        tabIndex={-1}
      />
      <aside
        className={`sidebar${open ? " is-open" : ""}${collapsed ? " is-collapsed" : ""}`}
        aria-label="Chat history"
        aria-hidden={collapsed && !open ? true : undefined}
      >
        <div className="sidebar-top">
          <div className="brand">
            <OrbMark size={34} />
            <span className="brand-name">Chat Bot</span>
          </div>
          <button
            type="button"
            className="icon-button sidebar-close"
            onClick={handlePanelClose}
            aria-label="Close navigation"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <button
          type="button"
          className="new-chat-button"
          onClick={onNewChat}
          disabled={creatingThread}
        >
          <PlusIcon size={18} />
          <span>{creatingThread ? "Starting new chat…" : "New chat"}</span>
        </button>

        <nav className="thread-list" aria-label="Conversations">
          {groups.length === 0 ? (
            <div className="threads-empty">
              <ChatBubbleIcon size={22} />
              <p>
                No conversations yet.
                <br />
                Start a new chat and it will show up here.
              </p>
            </div>
          ) : (
            groups.map((group) => (
              <section className="thread-group" key={group.label}>
                <h2 className="thread-group-label">{group.label}</h2>
                <ul className="thread-items">
                  {group.items.map((thread) => {
                    const active = thread.thread_id === activeThreadId;
                    return (
                      <li
                        key={thread.thread_id}
                        className={`thread-item${active ? " is-active" : ""}`}
                      >
                        <button
                          type="button"
                          className="thread-select"
                          onClick={() => onSelectThread(thread.thread_id)}
                          aria-current={active ? "page" : undefined}
                        >
                          <ChatBubbleIcon size={17} />
                          <span className="thread-title">{thread.title}</span>
                        </button>
                        <button
                          type="button"
                          className="thread-delete"
                          onClick={(event) => {
                            event.stopPropagation();
                            onRequestDelete(thread);
                          }}
                          aria-label={`Delete chat: ${thread.title}`}
                          title="Delete chat"
                        >
                          <TrashIcon size={15} />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))
          )}
        </nav>

        <div className="sidebar-panels">
          <button
            type="button"
            className="panel-button"
            onClick={() => onOpenPanel?.("memory")}
          >
            <SparkleIcon size={15} />
            <span>Memory</span>
          </button>
          <button
            type="button"
            className="panel-button"
            onClick={() => onOpenPanel?.("alerts")}
          >
            <BellIcon size={15} />
            <span>Alerts</span>
          </button>
          <button
            type="button"
            className="panel-button"
            onClick={() => onOpenPanel?.("stats")}
          >
            <ChartIcon size={15} />
            <span>Usage</span>
          </button>
        </div>

        <div className="profile-wrap" ref={profileRef}>
          {menuOpen && (
            <div className="profile-menu" role="menu" aria-label="Account">
              <div className="profile-menu-head">
                <span className="avatar avatar--sm">{initials(user.name, user.email)}</span>
                <div className="profile-menu-id">
                  <strong>{user.name}</strong>
                  <span>{user.email}</span>
                </div>
              </div>
              <div className="profile-menu-divider" />
              <button
                type="button"
                className="profile-menu-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onSignOut();
                }}
              >
                <LogOutIcon size={17} />
                Sign out
              </button>
            </div>
          )}
          <button
            type="button"
            className="profile-button"
            onClick={() => setMenuOpen((value) => !value)}
            aria-expanded={menuOpen}
            aria-haspopup="menu"
          >
            <span className="avatar">{initials(user.name, user.email)}</span>
            <span className="profile-copy">
              <span className="profile-name">{user.name}</span>
              <span className="profile-email">{user.email}</span>
            </span>
            <ChevronIcon size={17} className="profile-chevron" />
          </button>
        </div>
      </aside>
    </>
  );
}
