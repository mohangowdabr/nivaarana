import { useState } from "react";
import { triggerSos } from "../api";
import { useI18n } from "../i18n";

function playEmergencyTone() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    [0, 0.22, 0.44].forEach((offset) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.value = 0.14;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + offset);
      osc.stop(ctx.currentTime + offset + 0.15);
    });
  } catch {
    // ignore Web Audio block
  }
}

export default function SosFloatingButton({ patientProfile }) {
  const { t } = useI18n();
  const patientId = patientProfile?.patient_id || 1;
  const [sosToast, setSosToast] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleTriggerSos() {
    if (busy) return;
    setBusy(true);
    try {
      const res = await triggerSos(patientId, "Always-on screen SOS button");
      playEmergencyTone();
      const cgName = res?.caregiver_name || patientProfile?.caregiver_name || "Caregiver";
      setSosToast(`SOS sent to ${cgName}`);
      setTimeout(() => setSosToast(""), 3500);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {sosToast && (
        <div
          role="status"
          className="fixed bottom-36 sm:bottom-24 right-4 sm:right-6 z-50 px-3.5 py-2 rounded-xl bg-rose-700 text-white font-bold text-xs shadow-lg border border-rose-300 animate-toast flex items-center gap-2"
        >
          <span>{sosToast}</span>
          <button
            type="button"
            onClick={() => setSosToast("")}
            aria-label="Dismiss"
            className="text-rose-200 hover:text-white font-extrabold"
          >
            ×
          </button>
        </div>
      )}

      <button
        type="button"
        disabled={busy}
        onClick={handleTriggerSos}
        aria-label={t("sos_emergency")}
        title={t("sos_emergency")}
        className="fixed bottom-20 sm:bottom-6 right-4 sm:right-6 z-50 h-16 px-5 rounded-full bg-rose-600 hover:bg-rose-700 text-white font-extrabold text-base border-4 border-white shadow-2xl flex items-center gap-2 transition active:scale-95"
      >
        <span className="h-3 w-3 rounded-full bg-amber-200 animate-ping" />
        <span>{busy ? "..." : t("sos_btn")}</span>
      </button>
    </>
  );
}
