// Sign-in / create-account screen shown when there's no session.
import { useState, type ReactNode } from "react";
import { ApiError, signIn, signUp } from "../api";
import type { AuthResponse } from "../types";
import { OrbMark } from "./Icons";

type Mode = "sign-in" | "sign-up";

// Sign-in / sign-up form with inline errors.
export function AuthScreen({
  onAuthenticated,
}: {
  onAuthenticated: (response: AuthResponse) => void;
}): ReactNode {
  const [mode, setMode] = useState<Mode>("sign-in");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // Toggle between Sign in and Create account tabs.
  const switchMode = (next: Mode): void => {
    if (loading || next === mode) return;
    setMode(next);
    setError("");
  };

  // Validate fields, then call sign-in or sign-up.
  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (loading) return;
    setError("");
    const cleanedEmail = email.trim();
    if (!cleanedEmail || !password) {
      setError("Enter your email and password to continue.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanedEmail)) {
      setError("Enter a valid email address, like you@example.com.");
      return;
    }
    if (mode === "sign-up" && password.length < 8) {
      setError("Use at least 8 characters for your password.");
      return;
    }
    setLoading(true);
    try {
      const response =
        mode === "sign-up"
          ? await signUp(name, cleanedEmail, password)
          : await signIn(cleanedEmail, password);
      onAuthenticated(response);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Could not reach the server. Check that it is running and try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-shell">
      <aside className="auth-story">
        <div className="brand brand--auth">
          <OrbMark size={38} />
          <span className="brand-name">Chat Bot</span>
        </div>
        <div className="auth-story-main">
          <div className="orbit-stage" aria-hidden="true">
            <span className="orbit orbit--one" />
            <span className="orbit orbit--two" />
            <span className="orbit orbit--three" />
            <span className="orbit-core">
              <OrbMark size={74} />
            </span>
          </div>
          <p className="auth-headline">A calmer place to think out loud.</p>
          <p className="auth-lede">
            Keep every conversation in its own thread, pick up where you left
            off, and turn answers into choices you can act on.
          </p>
          <ul className="auth-points">
            <li>Answers stream in as they are written</li>
            <li>Each thread remembers what matters</li>
            <li>Interactive cards keep decisions one click away</li>
          </ul>
        </div>
        <p className="auth-footnote">
          Context carries across your recent conversations, never across other
          accounts.
        </p>
      </aside>

      <main className="auth-panel">
        <div className="auth-card">
          <div className="auth-mobile-brand brand">
            <OrbMark size={30} />
            <span className="brand-name">Chat Bot</span>
          </div>
          <div className="auth-tabs" role="tablist" aria-label="Account access">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "sign-in"}
              className={`auth-tab${mode === "sign-in" ? " is-active" : ""}`}
              onClick={() => switchMode("sign-in")}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "sign-up"}
              className={`auth-tab${mode === "sign-up" ? " is-active" : ""}`}
              onClick={() => switchMode("sign-up")}
            >
              Create account
            </button>
          </div>

          <div className="auth-heading">
            <h1>{mode === "sign-in" ? "Welcome back" : "Create your account"}</h1>
            <p>
              {mode === "sign-in"
                ? "Sign in to open your threads and pick up where you left off."
                : "One account keeps your threads and memory separate from everyone else's."}
            </p>
          </div>

          <form className="auth-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
            {mode === "sign-up" && (
              <label className="field">
                <span className="field-label">Name</span>
                <input
                  type="text"
                  name="name"
                  autoComplete="name"
                  placeholder="Ada Lovelace"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  maxLength={80}
                />
              </label>
            )}
            <label className="field">
              <span className="field-label">Email</span>
              <input
                type="email"
                name="email"
                autoComplete="email"
                inputMode="email"
                placeholder="you@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                maxLength={254}
                spellCheck={false}
              />
            </label>
            <label className="field">
              <span className="field-label">Password</span>
              <input
                type="password"
                name="password"
                autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
                placeholder={mode === "sign-up" ? "8 or more characters" : "Your password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                minLength={mode === "sign-up" ? 8 : 1}
                maxLength={128}
              />
            </label>

            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}

            <button type="submit" className="primary-button auth-submit" disabled={loading}>
              {loading
                ? mode === "sign-in"
                  ? "Signing in…"
                  : "Creating account…"
                : mode === "sign-in"
                  ? "Sign in"
                  : "Create account"}
            </button>
          </form>

          <p className="auth-note">
            Passwords are hashed with Argon2id. Your session lives in a secure,
            HTTP-only cookie.
          </p>
        </div>
      </main>
    </div>
  );
}
