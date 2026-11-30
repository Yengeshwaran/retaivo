import { CustomerBalance } from "../../types/business";
import { VoiceEventEnvelope } from "../../types/voice";
import { formatPaiseToRupees } from "../../lib/format";
import { EmptyState } from "../common/EmptyState";

interface ActivityPanelProps {
  events: VoiceEventEnvelope[];
  balanceCard: CustomerBalance | null;
}

export function ActivityPanel({ events, balanceCard }: ActivityPanelProps) {
  const actionEvents = events.filter((event) =>
    ["assistant_text", "confirmation_request", "error", "card"].includes(event.type),
  );
  const confirmationEvents = events.filter((event) => event.type === "confirmation_request");
  const transactions = balanceCard?.entries ?? [];

  return (
    <aside className="activity-panel">
      <section className="panel activity-card">
        <div className="panel-heading compact-heading">
          <div>
            <p className="section-eyebrow">SESSION FEED</p>
            <h2>Recent assistant actions</h2>
          </div>
          <span className="feed-count">{actionEvents.length}</span>
        </div>
        {actionEvents.length > 0 ? (
          <ol className="activity-list">
            {actionEvents.slice(0, 5).map((event) => (
              <li key={event.id} className="activity-item">
                <span className={`activity-marker activity-marker-${event.type}`} aria-hidden="true" />
                <div>
                  <strong>{activityTitle(event)}</strong>
                  <p>{activityDescription(event)}</p>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <EmptyState
            title="No assistant actions yet"
            description="Responses and results from this session will appear here."
          />
        )}
      </section>

      <section className="panel activity-card">
        <div className="panel-heading compact-heading">
          <div>
            <p className="section-eyebrow">OWNER REVIEW</p>
            <h2>Pending confirmations</h2>
          </div>
        </div>
        {confirmationEvents.length > 0 ? (
          <>
            <ul className="confirmation-list">
              {confirmationEvents.slice(0, 3).map((event) => (
                <li key={event.id}>
                  <span>{typeof event.data.readback === "string" ? event.data.readback : "Confirmation requested"}</span>
                </li>
              ))}
            </ul>
            <p className="integration-note">
              Showing confirmation requests from this event stream; action status is not connected.
            </p>
          </>
        ) : (
          <EmptyState
            title="No confirmation requests"
            description="Owner confirmations will be shown when pending-action events are connected."
          />
        )}
      </section>

      <section className="panel activity-card">
        <div className="panel-heading compact-heading">
          <div>
            <p className="section-eyebrow">CUSTOMER LEDGER</p>
            <h2>Recent transactions</h2>
          </div>
        </div>
        {transactions.length > 0 ? (
          <ul className="transaction-list">
            {transactions.slice(0, 4).map((entry) => (
              <li key={entry.id}>
                <span>
                  <strong>{entry.kind}</strong>
                  <small>{entry.ref || entry.ts}</small>
                  <small className="entry-source">Source: {entry.source}</small>
                </span>
                <strong>{formatPaiseToRupees(entry.amount_paise)}</strong>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            title="No transaction data"
            description="Ledger entries appear here after a customer balance response."
          />
        )}
      </section>
    </aside>
  );
}

function activityTitle(event: VoiceEventEnvelope): string {
  if (event.type === "assistant_text") return "Assistant response";
  if (event.type === "confirmation_request") return "Confirmation requested";
  if (event.type === "error") return "Service event";
  if (event.type === "card") return "Result card";
  return "Activity";
}

function activityDescription(event: VoiceEventEnvelope): string {
  if (event.type === "assistant_text" && typeof event.data.text === "string") {
    return event.data.text;
  }
  if (event.type === "confirmation_request" && typeof event.data.readback === "string") {
    return event.data.readback;
  }
  if (event.type === "error" && typeof event.data.message === "string") {
    return event.data.message;
  }
  if (event.type === "card" && typeof event.data.card === "string") {
    return event.data.card.replace(/_/g, " ");
  }
  return "Event received";
}
