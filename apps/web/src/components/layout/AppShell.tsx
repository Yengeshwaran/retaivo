import { ReactNode } from "react";
import { StatusPill } from "../common/StatusPill";
import { AppConfig, EventStreamStatus } from "../../types/voice";

export type AppView =
  | "Overview"
  | "Voice Assistant"
  | "Receiving"
  | "Inventory"
  | "Suppliers"
  | "Claims"
  | "Activity";

interface AppShellProps {
  activeView: AppView;
  onNavigate: (view: AppView) => void;
  config: AppConfig | null;
  hasConfigError: boolean;
  selectedLanguage: string | null;
  eventStreamStatus: EventStreamStatus;
  children: ReactNode;
}

const navigation: Array<{ label: AppView; icon: string }> = [
  { label: "Overview", icon: "M3 10.5 12 3l9 7.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19.5z M9 21v-7h6v7" },
  { label: "Voice Assistant", icon: "M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z M19 10v1a7 7 0 0 1-14 0v-1 M12 18v4 M8 22h8" },
  { label: "Receiving", icon: "M3 7h18v14H3z M7 7V4h10v3 M8 12h8 M8 16h5" },
  { label: "Inventory", icon: "M4 6.5 12 3l8 3.5v11L12 21l-8-3.5z M4 6.5l8 4 8-4 M12 10.5V21" },
  { label: "Suppliers", icon: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M20 8v6 M17 11h6" },
  { label: "Claims", icon: "M12 3 20 6v5c0 5-3.4 8.5-8 10-4.6-1.5-8-5-8-10V6z M8.5 12l2.2 2.2 4.8-5" },
  { label: "Activity", icon: "M3 12h4l2.5-7 5 14 2.5-7H21" },
];

export function AppShell({
  activeView,
  onNavigate,
  config,
  hasConfigError,
  selectedLanguage,
  eventStreamStatus,
  children,
}: AppShellProps) {
  const modeLabel = config
    ? config.demo_mode
      ? "DEMO MODE"
      : "LIVE MODE"
    : hasConfigError
      ? "CONFIG UNAVAILABLE"
      : "CONNECTING";
  const streamLabel: Record<EventStreamStatus, string> = {
    not_started: "Session not started",
    connecting: "Connecting to events",
    connected: "Events connected",
    disconnected: "Event stream disconnected",
  };
  const streamTone =
    eventStreamStatus === "connected"
      ? "success"
      : eventStreamStatus === "disconnected"
        ? "danger"
        : "neutral";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand-lockup"
          href="#overview"
          aria-label="RETAIVO overview"
          onClick={(event) => {
            event.preventDefault();
            onNavigate("Overview");
          }}
        >
          <span className="brand-symbol" aria-hidden="true">R</span>
          <span>
            <strong>RETAIVO</strong>
            <small>Retail, in your language</small>
          </span>
        </a>

        <p className="sidebar-label">WORKSPACE</p>
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map((item) => (
            <button
              key={item.label}
              type="button"
              aria-label={item.label}
              title={item.label}
              className={`nav-item${activeView === item.label ? " active" : ""}`}
              aria-current={activeView === item.label ? "page" : undefined}
              onClick={() => onNavigate(item.label)}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={item.icon} />
              </svg>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <StatusPill tone={config?.demo_mode ? "warning" : "neutral"} dot>
            {modeLabel}
          </StatusPill>
          <p>Built for everyday retail work.</p>
        </div>
      </aside>

      <div className="app-content">
        <header className="topbar">
          <div className="shop-context">
            <span className="shop-avatar" aria-hidden="true">SM</span>
            <span className="shop-copy">
              <small>Current shop</small>
              <strong>Sri Murugan Stores</strong>
            </span>
          </div>
          <div className="topbar-context">
            <StatusPill tone={streamTone} dot>{streamLabel[eventStreamStatus]}</StatusPill>
            <span className="topbar-divider" aria-hidden="true" />
            <span className="language-context">
              <span className="language-context-label">Language</span>
              <strong>{selectedLanguage ?? "Choose a language"}</strong>
            </span>
            <StatusPill tone={config?.demo_mode ? "warning" : "neutral"}>{modeLabel}</StatusPill>
          </div>
        </header>
        <main className="main-content">{children}</main>
      </div>
    </div>
  );
}
