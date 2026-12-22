import { useEffect } from "react";
import { AlertSidebar } from "./components/AlertSidebar";
import { ChatWorkspace } from "./components/ChatWorkspace";
import { HeaderBar } from "./components/HeaderBar";
import { PdfCitationViewer } from "./components/PdfCitationViewer";
import { useSseStream } from "./hooks/useSseStream";
import { fetchAlerts, fetchDevices, fetchHealth } from "./lib/api";
import { useWorkbenchStore } from "./stores/useWorkbenchStore";

export function App() {
  const setHealth = useWorkbenchStore((s) => s.setHealth);
  const setDevices = useWorkbenchStore((s) => s.setDevices);
  const setAlertsData = useWorkbenchStore((s) => s.setAlertsData);
  const { startDiagnosis, resumeWorkflow, stopStream } = useSseStream();

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      const [h, d, a] = await Promise.allSettled([
        fetchHealth(),
        fetchDevices(),
        fetchAlerts(),
      ]);
      if (!active) return;
      if (h.status === "fulfilled") setHealth(h.value);
      if (d.status === "fulfilled") setDevices(d.value.devices);
      if (a.status === "fulfilled") setAlertsData(a.value.alerts, a.value.scenarios);
    }
    bootstrap();
    return () => {
      active = false;
    };
  }, [setHealth, setDevices, setAlertsData]);

  return (
    <div className="flex h-full flex-col bg-control-bg text-slate-100">
      <HeaderBar />
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <AlertSidebar onStartDiagnosis={startDiagnosis} />
        <ChatWorkspace
          onStartDiagnosis={startDiagnosis}
          onResumeWorkflow={resumeWorkflow}
          onStopStream={stopStream}
        />
        <PdfCitationViewer />
      </div>
    </div>
  );
}
export default App;
