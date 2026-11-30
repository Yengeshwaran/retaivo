import { formatPaiseToRupees } from "../../lib/format";
import { VoiceAssistantModel } from "../../hooks/useVoiceAssistant";
import { StatusPill } from "../common/StatusPill";
import { LanguagePicker } from "./LanguagePicker";

interface VoiceWorkspaceProps {
  assistant: VoiceAssistantModel;
}

function stateLabel(
  state: VoiceAssistantModel["voiceConnectionState"],
  liveVoiceAvailable: boolean,
): string {
  const labels = {
    unavailable: liveVoiceAvailable ? "Ready to connect" : "Voice unavailable",
    connecting: "Connecting",
    connected: "Connected",
    listening: "Listening",
    processing: "Processing",
    speaking: "Speaking",
    disconnected: "Disconnected",
    permission_denied: "Microphone permission denied",
    error: "Needs attention",
  };
  return labels[state];
}

export function VoiceWorkspace({ assistant }: VoiceWorkspaceProps) {
  const {
    language,
    languageOptions,
    command,
    setCommand,
    assistantText,
    balanceCard,
    clarification,
    transcript,
    latestTypedCommand,
    voiceConnectionState,
    liveVoiceAvailable,
    voiceAvailabilityNote,
    isLiveVoiceActive,
    statusNote,
    errorMessage,
    isSending,
    sessionId,
    config,
    events,
    showDevPanel,
    setShowDevPanel,
    handleLanguageSelect,
    startLiveVoice,
    stopLiveVoice,
    sendTypedCommand,
    onSubmit,
  } = assistant;
  const selectedLanguageLabel =
    languageOptions.find((option) => option.code === language)?.label ?? "No language selected";
  const statusTone =
    voiceConnectionState === "error" ||
    voiceConnectionState === "disconnected" ||
    voiceConnectionState === "permission_denied"
      ? "danger"
      : voiceConnectionState === "processing" ||
          voiceConnectionState === "connecting" ||
          voiceConnectionState === "listening"
        ? "warning"
        : voiceConnectionState === "speaking" || voiceConnectionState === "connected"
          ? "success"
          : "neutral";

  return (
    <section className="voice-workspace panel" aria-label="Voice Assistant workspace">
      <div className="panel-heading voice-heading">
        <div>
          <p className="section-eyebrow">VOICE-FIRST RETAIL ASSISTANT</p>
          <h2>Voice assistant</h2>
          <p className="panel-subtitle">Speak naturally in your selected language.</p>
        </div>
        <StatusPill tone={statusTone} dot>
          {stateLabel(voiceConnectionState, liveVoiceAvailable)}
        </StatusPill>
      </div>

      <div className="voice-stage">
        <div className="microphone-control">
          <button
            className={`mic-button${isLiveVoiceActive ? " active" : ""}`}
            type="button"
            aria-label={isLiveVoiceActive ? "Stop live voice" : "Start live voice"}
            title={
              liveVoiceAvailable
                ? "Start the live PCM16 voice session"
                : voiceAvailabilityNote
            }
            disabled={
              (!liveVoiceAvailable && !isLiveVoiceActive) ||
              !language ||
              isSending ||
              voiceConnectionState === "connecting"
            }
            onClick={() => {
              if (isLiveVoiceActive) stopLiveVoice();
              else void startLiveVoice();
            }}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <rect x="9" y="2.5" width="6" height="12" rx="3" />
              <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0 M12 18v3.5 M9 21.5h6" />
            </svg>
          </button>
          <strong>
            {isLiveVoiceActive
              ? "Live microphone connected"
              : liveVoiceAvailable
                ? "Start live voice"
                : "Voice input is unavailable"}
          </strong>
          <span>
            {voiceConnectionState === "permission_denied" || voiceConnectionState === "error"
              ? errorMessage
              : liveVoiceAvailable
                ? "PCM16 audio is sent to the voice service; transcripts and results arrive over SSE."
                : voiceAvailabilityNote}
          </span>
        </div>

        <div className="voice-output">
          <div className="output-section transcript-section" aria-live="polite">
            <div className="output-heading">
              <span>Live transcript</span>
              {transcript && (
                <small>{transcript.type === "transcript_partial" ? "In progress" : "Final"}</small>
              )}
            </div>
            {transcript ? (
              <p>{transcript.text}</p>
            ) : latestTypedCommand ? (
              <p className="typed-transcript">
                <span>Typed request</span>
                {latestTypedCommand}
              </p>
            ) : (
              <p className="placeholder-copy">
                Live speech transcription will appear here when microphone transport is available.
              </p>
            )}
          </div>
          <div className="output-section assistant-section" aria-live="polite">
            <div className="output-heading">
              <span>Assistant response</span>
              <span className="assistant-mark" aria-hidden="true">R</span>
            </div>
            {assistantText ? (
              <p>{assistantText}</p>
            ) : (
              <p className="placeholder-copy">
                Responses to your requests will appear here.
              </p>
            )}
            {balanceCard && (
              <section className="balance-card" aria-label="Customer balance">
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
              </section>
            )}
            {clarification && (
              <div className="clarification-panel">
                <p>
                  {clarification.slot === "customer"
                    ? "Which customer did you mean?"
                    : `Choose a ${clarification.slot} to continue.`}
                </p>
                <div className="clarification-options">
                  {clarification.options.map((option) => (
                    <button
                      key={option.id}
                      type="button"
                      className="clarification-button"
                      disabled={!language || isSending || clarification.slot !== "customer"}
                      title={
                        clarification.slot === "customer"
                          ? undefined
                          : "This clarification flow is not connected yet"
                      }
                      onClick={() => {
                        if (clarification.slot === "customer") {
                          void sendTypedCommand(`How much does ${option.label.split(",")[0]} owe?`);
                        }
                      }}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      <LanguagePicker
        selectedLanguage={language}
        disabled={isSending || isLiveVoiceActive || voiceConnectionState === "connecting"}
        onSelect={(code) => void handleLanguageSelect(code)}
      />

      <form className="typed-fallback" aria-label="Typed command" onSubmit={onSubmit}>
        <div className="typed-fallback-heading">
          <div>
            <p className="section-eyebrow">BACKUP INPUT</p>
            <label htmlFor="typed-command">Type a command</label>
          </div>
          <span>{selectedLanguageLabel}</span>
        </div>
        <div className="typed-row">
          <input
            id="typed-command"
            type="text"
            value={command}
            onChange={(event) => setCommand(event.target.value)}
            placeholder="Example: Ramesh balance"
            autoComplete="off"
            disabled={isLiveVoiceActive || voiceConnectionState === "connecting"}
          />
          <button
            type="submit"
            disabled={
              !language ||
              !command.trim() ||
              isSending ||
              isLiveVoiceActive ||
              voiceConnectionState === "connecting"
            }
          >
            {isSending ? "Sending…" : "Send"}
          </button>
        </div>
        {isLiveVoiceActive && (
          <p className="status-note">Stop live voice before using typed commands.</p>
        )}
        <p className={`status-note${errorMessage ? " error" : ""}`} role={errorMessage ? "alert" : "status"}>
          {errorMessage || statusNote}
        </p>
      </form>

      <div className="developer-section">
        <button
          type="button"
          className="developer-toggle"
          aria-expanded={showDevPanel}
          onClick={() => setShowDevPanel(!showDevPanel)}
        >
          <span>Developer panel {showDevPanel ? "−" : "+"}</span>
        </button>
        {showDevPanel && (
          <div className="developer-panel">
            <p>Session: {sessionId ?? "not started"}</p>
            <p>Providers: {JSON.stringify(config?.providers ?? {})}</p>
            <p>Voice transport: {liveVoiceAvailable ? "PCM16 WebSocket v1" : "unavailable"}</p>
            <div className="event-log" aria-label="Voice event log">
              {events.map((event) => (
                <div key={event.id} className="event-log-entry">
                  [{event.type}] {JSON.stringify(event.data)}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
