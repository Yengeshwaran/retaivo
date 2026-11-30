import { useState } from "react";
import { formatPaiseToRupees } from "../../lib/format";
import type { CustomerBalance } from "../../types/business";
import type { EventStreamStatus, VoiceEventEnvelope } from "../../types/voice";
import { EmptyState } from "../common/EmptyState";
import { StatusPill } from "../common/StatusPill";

type ActivityFilter = "all" | "customer" | "product" | "assistant" | "system";

interface ActivityViewProps {
  events: VoiceEventEnvelope[];
  balanceCard: CustomerBalance | null;
  sessionId: string | null;
  eventStreamStatus: EventStreamStatus;
  onOpenVoice: () => void;
}

export function ActivityView({
  events,
  balanceCard,
  sessionId,
  eventStreamStatus,
  onOpenVoice,
}: ActivityViewProps) {
  const [filter, setFilter] = useState<ActivityFilter>("all");

  const meaningfulEvents = events.filter((event) =>
    [
      "transcript_final",
      "assistant_text",
      "card",
      "clarification",
      "confirmation_request",
      "error",
    ].includes(event.type),
  );

  const customerLookupCount = events.filter(
    (event) =>
      (event.type === "card" && event.data.card === "customer_balance") ||
      (event.type === "clarification" && event.data.slot === "customer"),
  ).length;

  const productLookupCount = events.filter((event) => isProductLookupEvent(event)).length;
  const assistantReplyCount = events.filter((event) => event.type === "assistant_text").length;

  const filteredEvents = meaningfulEvents.filter((event) => {
    if (filter === "all") return true;
    if (filter === "customer") {
      return (
        (event.type === "card" && event.data.card === "customer_balance") ||
        (event.type === "clarification" && event.data.slot === "customer")
      );
    }
    if (filter === "product") return isProductLookupEvent(event);
    if (filter === "assistant") {
      return event.type === "assistant_text" || event.type === "transcript_final";
    }
    return event.type === "error" || event.type === "confirmation_request";
  });

  return (
    <section className="directory-view">
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">LIVE SESSION TELEMETRY · REAL SSE EVENTS</p>
          <h1>Activity</h1>
          <p>Real voice commands, customer balance lookups, product lookups, and assistant responses from this session.</p>
        </div>
        <StatusPill
          tone={
            eventStreamStatus === "connected"
              ? "success"
              : eventStreamStatus === "disconnected"
                ? "danger"
                : "neutral"
          }
          dot
        >
          {sessionId ? `Session ${sessionId}` : "No active session yet"}
        </StatusPill>
      </div>

      <div className="summary-grid">
        <section className="summary-card">
          <span className="summary-icon activity-summary-icon" aria-hidden="true">↗</span>
          <div>
            <p>Assistant responses</p>
            <strong>{assistantReplyCount}</strong>
            <small>Recorded from the live SSE stream</small>
          </div>
        </section>
        <section className="summary-card">
          <span className="summary-icon receiving-summary-icon" aria-hidden="true">₹</span>
          <div>
            <p>Customer lookups</p>
            <strong>{customerLookupCount}</strong>
            <small>Balance cards and customer clarifications</small>
          </div>
        </section>
        <section className="summary-card">
          <span className="summary-icon pending-summary-icon" aria-hidden="true">⌕</span>
          <div>
            <p>Product lookups</p>
            <strong>{productLookupCount}</strong>
            <small>Matched catalogue lookups in this session</small>
          </div>
        </section>
      </div>

      <div className="workspace-grid activity-page-grid">
        <section className="panel directory-panel">
          <div className="panel-heading compact-heading">
            <div>
              <p className="section-eyebrow">EVENT TIMELINE</p>
              <h2>Session feed</h2>
            </div>
            <div className="filter-pills" role="group" aria-label="Filter activity events">
              {(
                [
                  ["all", "All"],
                  ["customer", "Customer lookups"],
                  ["product", "Product lookups"],
                  ["assistant", "Transcripts & replies"],
                  ["system", "Alerts"],
                ] as Array<[ActivityFilter, string]>
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`filter-pill${filter === key ? " active" : ""}`}
                  onClick={() => setFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {filteredEvents.length > 0 ? (
            <ol className="activity-list activity-timeline">
              {filteredEvents.map((event) => (
                <li key={event.id} className="activity-item">
                  <span
                    className={`activity-marker activity-marker-${event.type}`}
                    aria-hidden="true"
                  />
                  <div className="activity-item-body">
                    <div className="activity-item-meta">
                      <strong>{describeEventHeading(event)}</strong>
                      <small>{formatEventTime(event.ts)}</small>
                    </div>
                    <p>{describeEventBody(event)}</p>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <div className="empty-with-action">
              <EmptyState
                title={
                  meaningfulEvents.length === 0
                    ? "No session activity yet"
                    : "No events match this filter"
                }
                description={
                  meaningfulEvents.length === 0
                    ? "Start a voice session or send a typed command to see real customer balance lookups, product lookups, and responses here."
                    : "Try switching back to All to inspect all events captured in this session."
                }
              />
              {meaningfulEvents.length === 0 && (
                <button type="button" className="secondary-button" onClick={onOpenVoice}>
                  Go to Voice Assistant
                </button>
              )}
            </div>
          )}
        </section>

        <aside className="activity-panel">
          <section className="panel activity-card">
            <div className="panel-heading compact-heading">
              <div>
                <p className="section-eyebrow">LATEST LOOKUP</p>
                <h2>Customer balance snapshot</h2>
              </div>
            </div>
            {balanceCard ? (
              <div className="balance-card">
                <div className="balance-header">
                  <div>
                    <h3>{balanceCard.customer.name}</h3>
                    <p>{balanceCard.customer.locality}</p>
                  </div>
                  <p className="balance-amount">
                    {formatPaiseToRupees(balanceCard.balance_paise)}
                  </p>
                </div>
                {balanceCard.entries && balanceCard.entries.length > 0 && (
                  <ul className="balance-entries">
                    {balanceCard.entries.map((entry) => (
                      <li key={entry.id}>
                        <span>
                          {entry.kind} · {entry.ref || entry.ts}
                          <small className="entry-source">Source: {entry.source}</small>
                        </span>
                        <span>{formatPaiseToRupees(entry.amount_paise)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ) : (
              <EmptyState
                title="No balance lookup yet"
                description="Ask for a customer's balance to view the verified ledger breakdown here."
              />
            )}
          </section>
        </aside>
      </div>
    </section>
  );
}

function isProductLookupEvent(event: VoiceEventEnvelope): boolean {
  if (event.type === "clarification" && event.data.slot === "product") return true;
  if (event.type === "assistant_text" && typeof event.data.text === "string") {
    const text = event.data.text;
    return (
      text.startsWith("Found product ") ||
      text.includes(" costs ₹") ||
      text.includes("விலை ₹") ||
      text.includes("பொருள் கிடைத்தது") ||
      text.includes("का दाम ₹") ||
      text.includes("प्रोडक्ट ") ||
      text.includes("ధర ₹") ||
      text.includes("ప్రొడక్ట్ ") ||
      text.includes("ಬೆಲೆ ₹") ||
      text.includes("ಉತ್ಪನ್ನ ")
    );
  }
  return false;
}

function describeEventHeading(event: VoiceEventEnvelope): string {
  if (event.type === "transcript_final") return "Spoken / typed command";
  if (event.type === "card" && event.data.card === "customer_balance") {
    return "Customer balance lookup";
  }
  if (event.type === "clarification") {
    return event.data.slot === "product"
      ? "Product clarification"
      : "Customer ambiguity clarification";
  }
  if (isProductLookupEvent(event)) return "Product lookup response";
  if (event.type === "assistant_text") return "Assistant response";
  if (event.type === "confirmation_request") return "Confirmation request";
  if (event.type === "error") return "Service notice";
  return event.type;
}

function describeEventBody(event: VoiceEventEnvelope): string {
  if (event.type === "transcript_final" && typeof event.data.text === "string") {
    const lang =
      typeof event.data.detected_language === "string"
        ? ` (${event.data.detected_language})`
        : "";
    return `"${event.data.text}"${lang}`;
  }
  if (event.type === "assistant_text" && typeof event.data.text === "string") {
    return event.data.text;
  }
  if (event.type === "card" && event.data.card === "customer_balance") {
    const payload = event.data.payload as CustomerBalance | undefined;
    if (payload?.customer?.name && typeof payload.balance_paise === "number") {
      return `${payload.customer.name} (${payload.customer.locality}) — ${formatPaiseToRupees(payload.balance_paise)}`;
    }
    return "Customer balance card received";
  }
  if (event.type === "clarification" && Array.isArray(event.data.options)) {
    const labels = (event.data.options as Array<{ label?: string }>)
      .map((opt) => opt.label)
      .filter(Boolean)
      .join(" · ");
    return labels || "Clarification requested";
  }
  if (event.type === "error" && typeof event.data.message === "string") {
    return event.data.message;
  }
  return "Session event received";
}

function formatEventTime(ts: string): string {
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}
