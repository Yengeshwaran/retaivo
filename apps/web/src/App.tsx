import { useState } from "react";
import { ActivityView } from "./components/activity/ActivityView";
import { ClaimsDemoView } from "./components/claims/ClaimsDemoView";
import { ActivityPanel } from "./components/dashboard/ActivityPanel";
import { OverviewDashboard } from "./components/dashboard/OverviewDashboard";
import { InventoryView } from "./components/inventory/InventoryView";
import { AppShell, type AppView } from "./components/layout/AppShell";
import { ReceivingSummary } from "./components/receiving/ReceivingSummary";
import { SuppliersView } from "./components/suppliers/SuppliersView";
import { VoiceWorkspace } from "./components/voice/VoiceWorkspace";
import { useVoiceAssistant } from "./hooks/useVoiceAssistant";
import "./App.css";

export default function App() {
  const assistant = useVoiceAssistant();
  const [activeView, setActiveView] = useState<AppView>("Overview");
  const selectedLanguage =
    assistant.languageOptions.find((option) => option.code === assistant.language)?.label ??
    null;

  return (
    <AppShell
      activeView={activeView}
      onNavigate={setActiveView}
      config={assistant.config}
      hasConfigError={Boolean(assistant.errorMessage && !assistant.config)}
      selectedLanguage={selectedLanguage}
      eventStreamStatus={assistant.eventStreamStatus}
    >
      {activeView === "Overview" ? (
        <OverviewDashboard
          events={assistant.events}
          activityEvents={assistant.currentCommandEvents}
          balanceCard={assistant.balanceCard}
          onNavigate={setActiveView}
        >
          <VoiceWorkspace assistant={assistant} />
        </OverviewDashboard>
      ) : activeView === "Voice Assistant" ? (
        <div className="workspace-grid voice-page-grid">
          <VoiceWorkspace assistant={assistant} />
          <ActivityPanel
            events={assistant.currentCommandEvents}
            balanceCard={assistant.balanceCard}
          />
        </div>
      ) : activeView === "Receiving" ? (
        <ReceivingSummary detailed onOpenClaims={() => setActiveView("Claims")} />
      ) : activeView === "Inventory" ? (
        <InventoryView />
      ) : activeView === "Suppliers" ? (
        <SuppliersView />
      ) : activeView === "Claims" ? (
        <ClaimsDemoView />
      ) : (
        <ActivityView
          events={assistant.events}
          balanceCard={assistant.balanceCard}
          sessionId={assistant.sessionId}
          eventStreamStatus={assistant.eventStreamStatus}
          onOpenVoice={() => setActiveView("Voice Assistant")}
        />
      )}
    </AppShell>
  );
}
