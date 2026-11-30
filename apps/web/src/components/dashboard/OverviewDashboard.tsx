import { ReactNode } from "react";
import { CustomerBalance } from "../../types/business";
import { VoiceEventEnvelope } from "../../types/voice";
import { AppView } from "../layout/AppShell";
import { StatusPill } from "../common/StatusPill";
import { ActivityPanel } from "./ActivityPanel";
import { ReceivingSummary } from "../receiving/ReceivingSummary";

interface OverviewDashboardProps {
  events: VoiceEventEnvelope[];
  activityEvents: VoiceEventEnvelope[];
  balanceCard: CustomerBalance | null;
  onNavigate?: (view: AppView) => void;
  children: ReactNode;
}

export function OverviewDashboard({
  events,
  activityEvents,
  balanceCard,
  onNavigate,
  children,
}: OverviewDashboardProps) {
  const today = new Date().toDateString();
  const todayEventCount = events.filter((event) => {
    const timestamp = new Date(event.ts);
    return !Number.isNaN(timestamp.getTime()) && timestamp.toDateString() === today;
  }).length;
  const confirmationCount = events.filter((event) => event.type === "confirmation_request").length;

  return (
    <>
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">RETAIL OPERATIONS</p>
          <h1>Overview</h1>
          <p>One clear view of your shop’s assistant activity and live workspaces.</p>
        </div>
        <span className="date-label">
          {new Intl.DateTimeFormat("en-IN", {
            weekday: "long",
            day: "numeric",
            month: "long",
          }).format(new Date())}
        </span>
      </div>

      <div className="summary-grid">
        <section className="summary-card">
          <span className="summary-icon activity-summary-icon" aria-hidden="true">↗</span>
          <div>
            <p>Today’s activity</p>
            <strong>{todayEventCount}</strong>
            <small>Events received in this session today</small>
          </div>
        </section>
        <section className="summary-card receiving-summary-card">
          <span className="summary-icon receiving-summary-icon" aria-hidden="true">↔</span>
          <div>
            <p>Receiving</p>
            <strong>Demo preview</strong>
            <small>Frontend workflow is not integrated yet; demo preview available</small>
          </div>
        </section>
        <section className="summary-card pending-summary-card">
          <span className="summary-icon pending-summary-icon" aria-hidden="true">!</span>
          <div>
            <p>Confirmation requests</p>
            <strong>{confirmationCount}</strong>
            <small>Events only; pending-action status is not connected</small>
          </div>
        </section>
      </div>

      {onNavigate && (
        <section className="workspace-shortcuts" aria-label="Shop workspaces">
          <button
            type="button"
            className="shortcut-card"
            onClick={() => onNavigate("Suppliers")}
          >
            <div className="shortcut-card-top">
              <strong>Suppliers</strong>
              <StatusPill tone="success">Live DB</StatusPill>
            </div>
            <small>Browse seeded suppliers and multilingual aliases</small>
          </button>
          <button
            type="button"
            className="shortcut-card"
            onClick={() => onNavigate("Inventory")}
          >
            <div className="shortcut-card-top">
              <strong>Inventory</strong>
              <StatusPill tone="success">Live DB</StatusPill>
            </div>
            <small>Search 35 seeded catalogue products and MRPs</small>
          </button>
          <button
            type="button"
            className="shortcut-card"
            onClick={() => onNavigate("Receiving")}
          >
            <div className="shortcut-card-top">
              <strong>Receiving</strong>
              <StatusPill tone="warning">Demo</StatusPill>
            </div>
            <small>Preview sample invoice lines and discrepancy flags</small>
          </button>
          <button
            type="button"
            className="shortcut-card"
            onClick={() => onNavigate("Claims")}
          >
            <div className="shortcut-card-top">
              <strong>Claims</strong>
              <StatusPill tone="warning">Demo</StatusPill>
            </div>
            <small>Generate a neutral supplier claim draft preview</small>
          </button>
        </section>
      )}

      <div className="workspace-grid overview-workspace-grid">
        <div className="workspace-main">
          {children}
          <ReceivingSummary
            onOpenReceiving={onNavigate ? () => onNavigate("Receiving") : undefined}
          />
        </div>
        <ActivityPanel events={activityEvents} balanceCard={balanceCard} />
      </div>
    </>
  );
}
