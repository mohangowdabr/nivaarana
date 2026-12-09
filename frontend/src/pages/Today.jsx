import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import {
  callPatientForDose,
  getTodayDoses,
  pollTelegramReplies,
  respondToDose,
  seedDemo,
  triggerSos,
} from "../api";
import { PATIENT_LANGUAGES, useI18n } from "../i18n";
import { DEMO_PATIENT_PROFILE } from "../mock";
import { getFoodTimingForDose } from "../storage";
import StatusBadge from "../components/StatusBadge";
import KeypadSimulator, {
  getSpeechRecognitionCtor,
  pickSpeechVoice,
} from "../components/KeypadSimulator";

const FOOD_LABELS = {
  before_food: "Before Food",
  after_food: "After Food",
  with_food: "With Food",
  any: "Any Time",
};

const QUICK_REASONS = {
  later: ["Will take after meal", "Out right now", "Remind in 15 mins"],
  skipped: ["Doctor paused dose", "Out of tablets", "Already took earlier"],
  unwell: ["Feeling dizzy", "Stomach upset", "Not feeling well"],
};

function formatTime(isoString) {
  if (!isoString) return "Scheduled";
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function getDayPeriod(isoString) {
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return { label: "Scheduled", tone: "bg-slate-100 text-slate-800" };
  const h = dt.getHours();
  if (h >= 5 && h < 12) return { label: "Morning", tone: "bg-amber-100 text-amber-950 border-amber-300" };
  if (h >= 12 && h < 17) return { label: "Afternoon", tone: "bg-orange-100 text-orange-950 border-orange-300" };
  if (h >= 17 && h < 21) return { label: "Evening", tone: "bg-indigo-100 text-indigo-950 border-indigo-300" };
  return { label: "Night", tone: "bg-slate-800 text-white border-slate-700" };
}

function playSosTone() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    [0, 0.22, 0.44].forEach((offset) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.value = 0.12;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + offset);
      osc.stop(ctx.currentTime + offset + 0.14);
    });
  } catch {
    // ignore Web Audio restrictions
  }
}

export default function Today({ patientProfile, onPatientSet }) {
  const { uiLang, t } = useI18n();
  const pageRef = useRef(null);
  const patientId = patientProfile?.patient_id;
  const patientPhone = patientProfile?.phone;
  const language = patientProfile?.language || "hi";
  const [doses, setDoses] = useState([]);
  const [filter, setFilter] = useState("all");
  const [showKeypadSim, setShowKeypadSim] = useState(false);
  const [loading, setLoading] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [actingId, setActingId] = useState(null);
  const [noteModal, setNoteModal] = useState(null);
  const [noteText, setNoteText] = useState("");
  const [sosAlert, setSosAlert] = useState(null);
  const [agentNotice, setAgentNotice] = useState("");
  const [undoToast, setUndoToast] = useState(null);
  const [voiceListening, setVoiceListening] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState("");
  const [error, setError] = useState("");
  const recognitionRef = useRef(null);

  const loadDoses = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError("");
    try {
      const data = await getTodayDoses(patientId);
      const sorted = (Array.isArray(data) ? data : []).sort((a, b) =>
        String(a.scheduled_at).localeCompare(String(b.scheduled_at))
      );
      setDoses(sorted);
    } catch (err) {
      setError(err.message || "Could not load today's doses.");
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadDoses();
  }, [loadDoses]);

  useEffect(() => {
    if (!patientId) return undefined;
    const timer = setInterval(() => {
      pollTelegramReplies(patientId)
        .then((res) => {
          const applied = res?.applied || [];
          if (applied.length > 0) {
            const summary = applied
              .map((a) => `${a.medicine}: "${a.text}" → ${a.interpreted.toUpperCase()}`)
              .join(", ");
            setAgentNotice(`Telegram reply detected! ${summary}`);
            loadDoses();
          }
        })
        .catch(() => {});
    }, 5000);
    return () => clearInterval(timer);
  }, [patientId, loadDoses]);

  async function handleDemoSeed() {
    setSeeding(true);
    setError("");
    try {
      const res = await seedDemo();
      onPatientSet?.({ ...DEMO_PATIENT_PROFILE, patient_id: res.patient_id });
    } catch (err) {
      setError(err.message || "Failed to load demo data.");
    } finally {
      setSeeding(false);
    }
  }

  async function handleRespond(doseId, status, rawText) {
    setActingId(doseId);
    setError("");
    try {
      const targetDose = doses.find((d) => d.id === doseId);
      const res = await respondToDose(doseId, status, rawText);
      const finalLabel = res?.interpreted || status;
      if (
        (status === "taken" || res?.interpreted === "taken") &&
        typeof navigator !== "undefined" &&
        navigator.vibrate
      ) {
        navigator.vibrate(40);
      }
      if (status !== "pending" && status !== "undo") {
        setUndoToast({
          doseId,
          medName: targetDose?.medicine_name || `Dose #${doseId}`,
          label: finalLabel,
        });
        setTimeout(() => {
          setUndoToast((cur) => (cur?.doseId === doseId ? null : cur));
        }, 8000);
      } else {
        setUndoToast(null);
      }
      await loadDoses();
      return res;
    } catch (err) {
      setError(err.message || "Could not update dose status.");
      return null;
    } finally {
      setActingId(null);
    }
  }

  async function handleUndo(doseId) {
    await handleRespond(doseId, "pending", "Caregiver undid action");
    setAgentNotice(`Restored Dose #${doseId} back to Pending.`);
  }

  async function handleSos(note = "Caregiver triggered SOS") {
    if (!patientId) return;
    setError("");
    try {
      const res = await triggerSos(patientId, note);
      playSosTone();
      setSosAlert({
        message: res?.message || "Emergency SOS sent to caregiver!",
        caregiver_name: res?.caregiver_name || patientProfile?.caregiver_name || "Caregiver",
        caregiver_phone: res?.caregiver_phone || patientProfile?.caregiver_phone || "",
      });
    } catch (err) {
      setError(err.message || "Could not trigger SOS.");
    }
  }

  async function handleAgentCall(doseId) {
    setActingId(doseId);
    setError("");
    setAgentNotice("");
    try {
      const res = await callPatientForDose(doseId);
      const via = Array.isArray(res?.delivered_via) ? res.delivered_via.join(", ") : "agent_voice";
      setAgentNotice(
        `Agent call & alert sent (${via}): "${res?.script || "Reminder delivered"}"`
      );
      if (res?.script && typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(res.script);
        const locale =
          PATIENT_LANGUAGES.find((l) => l.code === (res.language || language))?.locale || "en-IN";
        const voice = pickSpeechVoice(locale);
        if (voice) {
          utter.voice = voice;
          utter.lang = voice.lang;
        }
        utter.rate = 0.94;
        window.speechSynthesis.speak(utter);
      }
      await loadDoses();
    } catch (err) {
      setError(err.message || "Could not place agent call.");
    } finally {
      setActingId(null);
    }
  }

  async function handleSyncTelegram() {
    setError("");
    setAgentNotice("");
    try {
      const res = await pollTelegramReplies(patientId);
      const applied = res?.applied || [];
      setAgentNotice(
        applied.length > 0
          ? `Synced ${applied.length} Telegram reply(ies): ` +
              applied.map((a) => `${a.medicine} → ${a.interpreted.toUpperCase()}`).join(", ")
          : "Checked Telegram — no new replies since last sync."
      );
      if (applied.length > 0) await loadDoses();
    } catch (err) {
      setAgentNotice(err.message || "Telegram bot not connected yet (configure in Setup).");
    }
  }

  function toggleVoiceCommand() {
    if (voiceListening && recognitionRef.current) {
      recognitionRef.current.stop();
      setVoiceListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceStatus(
        "Voice recognition requires Chrome/Edge mic access. Opening Keypad & AI Reply Handset instead."
      );
      setShowKeypadSim(true);
      return;
    }

    const recognition = new Ctor();
    recognition.lang =
      PATIENT_LANGUAGES.find((l) => l.code === language)?.locale || "en-IN";
    recognition.interimResults = false;
    recognition.onstart = () => {
      setVoiceListening(true);
      setVoiceStatus('Listening... say "taken", "later", "skip", "unwell", "read", or "SOS".');
    };
    recognition.onresult = async (event) => {
      const transcript = (event.results?.[0]?.[0]?.transcript || "").trim();
      setVoiceListening(false);
      const low = transcript.toLowerCase();
      if (!transcript) return;

      if (/\b(sos|emergency|help me|bachao|madad)\b/i.test(low)) {
        setVoiceStatus(`Heard "${transcript}" → Triggered Emergency SOS!`);
        await handleSos(`Voice command: ${transcript}`);
        return;
      }
      if (/\b(read|speak|repeat|sunao)\b/i.test(low)) {
        if (nextDose && typeof window !== "undefined" && "speechSynthesis" in window) {
          window.speechSynthesis.cancel();
          const msg = `Next dose is ${nextDose.medicine_name}, ${nextDose.dose_per_intake}.`;
          const utter = new SpeechSynthesisUtterance(msg);
          const v = pickSpeechVoice("en-IN");
          if (v) utter.voice = v;
          window.speechSynthesis.speak(utter);
          setVoiceStatus(`Reading aloud: ${msg}`);
        }
        return;
      }
      if (!nextDose) {
        setVoiceStatus(`Heard "${transcript}", but all doses today are already handled.`);
        return;
      }
      const res = await handleRespond(nextDose.id, "auto", transcript);
      setVoiceStatus(
        `Heard "${transcript}"${res?.interpreted ? ` → Marked ${nextDose.medicine_name}: ${res.interpreted}` : ""}`
      );
    };
    recognition.onerror = (ev) => {
      setVoiceListening(false);
      setVoiceStatus(
        ev?.error === "not-allowed"
          ? "Microphone permission denied. Allow mic in browser address bar or use Keypad & AI Reply below."
          : `Voice command ended (${ev?.error || "error"}).`
      );
    };
    recognition.onend = () => setVoiceListening(false);
    recognitionRef.current = recognition;
    recognition.start();
  }

  function openReasonModal(dose, status) {
    setNoteModal({ dose, status });
    setNoteText("");
  }

  async function submitReasonModal(reason) {
    if (!noteModal) return;
    const text = reason || noteText.trim() || `Caregiver logged ${noteModal.status}`;
    const target = noteModal;
    setNoteModal(null);
    await handleRespond(target.dose.id, target.status, text);
  }

  const takenCount = doses.filter((d) => d.status === "taken").length;
  const nextDose = doses.find((d) => d.status === "sent" || d.status === "pending");
  const actionNeededCount = doses.filter(
    (d) => d.status === "pending" || d.status === "sent"
  ).length;

  const visibleDoses = doses.filter((d) => {
    if (filter === "due") return d.status === "pending" || d.status === "sent";
    if (filter === "done")
      return d.status === "taken" || d.status === "skipped" || d.status === "missed";
    return true;
  });

  usePageMotion(pageRef, [uiLang, Boolean(patientId), filter]);
  useMicroInteractions(pageRef, [uiLang, patientId, visibleDoses.length, filter]);

  return (
    <section ref={pageRef} className="space-y-6">
      {undoToast && (
        <div
          role="status"
          className="fixed top-20 left-1/2 z-50 px-4 py-3 rounded-2xl bg-care-navy text-white border-2 border-teal-300 shadow-2xl flex items-center gap-3 animate-toast"
        >
          <span className="text-sm font-bold">
            Updated <strong>{undoToast.medName}</strong> →{" "}
            <span className="uppercase text-amber-300">{undoToast.label}</span>
          </span>
          <button
            type="button"
            onClick={() => handleUndo(undoToast.doseId)}
            className="px-3 py-1 rounded-xl bg-amber-300 hover:bg-amber-200 text-slate-950 font-extrabold text-xs"
          >
            {t("undo")}
          </button>
          <button
            type="button"
            onClick={() => setUndoToast(null)}
            className="text-xs text-slate-300 hover:text-white font-bold"
          >
            ✕
          </button>
        </div>
      )}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 data-gsap="hero-title" key={`today-${uiLang}`} className="text-2xl sm:text-3xl font-extrabold text-care-navy tracking-tight">
            {t("today_title")}
          </h1>
          <p data-gsap="hero-sub" className="text-slate-700 mt-1">
            {t("today_subtitle")}
          </p>
        </div>

        {patientId && (
          <div data-gsap="hero-actions" className="flex flex-wrap gap-2">
            {patientPhone && (
              <a
                href={`tel:${patientPhone}`}
                data-gsap="magnetic"
                data-cursor="CALL"
                className="px-4 py-3 rounded-2xl bg-care-teal hover:bg-care-tealDark text-white font-extrabold inline-flex items-center min-h-[48px] shadow-tactile"
              >
                {t("call_patient")}
              </a>
            )}
            <button
              type="button"
              onClick={handleSyncTelegram}
              data-gsap="magnetic"
              data-cursor="SYNC"
              className="px-4 py-3 rounded-2xl bg-sky-100 hover:bg-sky-200 border-2 border-sky-400 text-sky-950 font-bold text-sm min-h-[48px]"
            >
              {t("sync_tg_btn")}
            </button>
            <button
              type="button"
              onClick={toggleVoiceCommand}
              data-gsap="magnetic"
              data-cursor="VOICE"
              className={`px-4 py-3 rounded-2xl font-extrabold min-h-[48px] border-2 transition ${
                voiceListening
                  ? "bg-amber-300 border-amber-500 text-slate-950 animate-pulse"
                  : "bg-care-navy hover:bg-slate-800 border-care-navy text-white"
              }`}
            >
              {voiceListening ? "Listening..." : t("voice_cmd")}
            </button>
            <button
              type="button"
              onClick={loadDoses}
              disabled={loading}
              className="px-4 py-3 rounded-2xl border-2 border-stone-300 bg-white hover:bg-stone-100 font-bold text-slate-900 min-h-[48px]"
            >
              {loading ? "..." : t("refresh")}
            </button>
            <button
              type="button"
              onClick={() => handleSos("Emergency SOS button on Today view")}
              className="px-4 py-3 rounded-2xl bg-rose-700 hover:bg-rose-800 text-white font-extrabold min-h-[48px] shadow-tactile"
            >
              SOS Alert
            </button>
          </div>
        )}
      </div>

      {agentNotice && (
        <div
          role="status"
          className="p-3.5 rounded-2xl bg-emerald-50 border-2 border-emerald-400 text-emerald-950 font-bold text-sm flex items-center justify-between gap-2"
        >
          <span>{agentNotice}</span>
          <button
            type="button"
            onClick={() => setAgentNotice("")}
            className="text-xs underline font-extrabold"
          >
            Dismiss
          </button>
        </div>
      )}

      {voiceStatus && (
        <div
          role="status"
          className="p-3.5 rounded-2xl bg-care-sky border-2 border-care-teal text-care-navy font-bold text-sm flex items-center justify-between gap-2"
        >
          <span>{voiceStatus}</span>
          <button
            type="button"
            onClick={() => setVoiceStatus("")}
            className="text-xs underline font-extrabold"
          >
            Dismiss
          </button>
        </div>
      )}

      {sosAlert && (
        <div
          role="alert"
          className="p-4 rounded-2xl bg-rose-100 border-2 border-rose-600 text-rose-950 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 shadow-card"
        >
          <div className="space-y-0.5">
            <p className="font-extrabold text-base">{sosAlert.message}</p>
            <p className="text-xs font-semibold text-rose-900">
              Logged to Caregiver Dashboard alerts.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            {sosAlert.caregiver_phone && (
              <a
                href={`tel:${sosAlert.caregiver_phone}`}
                className="px-3.5 py-2 rounded-xl bg-rose-700 hover:bg-rose-800 text-white font-extrabold text-xs"
              >
                Call {sosAlert.caregiver_name} ({sosAlert.caregiver_phone})
              </a>
            )}
            <Link
              to="/dashboard"
              className="px-3.5 py-2 rounded-xl bg-white border-2 border-rose-500 text-rose-950 font-extrabold text-xs"
            >
              Open Dashboard
            </Link>
            <button
              type="button"
              onClick={() => setSosAlert(null)}
              className="px-3 py-2 rounded-xl text-xs font-bold underline"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-4 rounded-2xl bg-rose-100 border-2 border-rose-500 text-rose-950 font-semibold"
        >
          {error}
        </div>
      )}

      {!patientId ? (
        <div className="bg-white border-2 border-stone-300 rounded-3xl p-8 text-center space-y-4 shadow-card">
          <h2 className="text-2xl font-extrabold text-care-navy">
            No patient profile loaded yet
          </h2>
          <p className="text-slate-700 max-w-lg mx-auto">
            Set up your loved one&apos;s keypad phone in Setup, or load instant demo data to preview today&apos;s reminders.
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={handleDemoSeed}
              disabled={seeding}
              className="px-6 py-3.5 rounded-2xl bg-care-teal hover:bg-care-tealDark text-white font-extrabold text-lg shadow-tactile"
            >
              {seeding ? "Loading Demo..." : "Load Instant Demo"}
            </button>
            <Link
              to="/setup"
              className="px-6 py-3.5 rounded-2xl border-2 border-care-navy text-care-navy hover:bg-stone-100 font-extrabold text-lg"
            >
              Go to Setup
            </Link>
          </div>
        </div>
      ) : (
        <>
          {/* Next Due Spotlight Card */}
          {nextDose && (
            <div className="rounded-3xl bg-gradient-to-r from-care-navy to-care-teal text-white p-5 sm:p-6 shadow-card border-2 border-care-navy flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-300 animate-pulse" />
                  <span className="text-xs font-mono font-bold uppercase tracking-wider text-amber-200">
                    {nextDose.status === "sent"
                      ? "Awaiting Keypad Reply"
                      : "Next Scheduled Dose"}
                  </span>
                </div>
                <p className="text-2xl font-extrabold">
                  {nextDose.medicine_name}{" "}
                  <span className="text-teal-200 font-bold text-lg">
                    ({nextDose.dose_per_intake})
                  </span>
                </p>
                <p className="text-sm text-slate-200 font-mono">
                  Scheduled at {formatTime(nextDose.scheduled_at)}
                </p>
              </div>
              <button
                type="button"
                disabled={actingId === nextDose.id}
                onClick={() =>
                  handleRespond(
                    nextDose.id,
                    "taken",
                    "Caregiver confirmed next due dose taken"
                  )
                }
                className="px-6 py-3.5 rounded-2xl bg-amber-300 hover:bg-amber-200 text-slate-950 font-extrabold text-base shadow-tactile shrink-0"
              >
                Mark Taken Now
              </button>
            </div>
          )}

          {/* Progress Summary + Keypad Demo Toggle */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-3.5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="font-extrabold text-lg text-care-navy tabular-nums">
                  {takenCount} of {doses.length} doses taken today
                </p>
                <p className="text-sm text-slate-600">
                  {actionNeededCount > 0
                    ? `${actionNeededCount} dose(s) awaiting patient reply on keypad phone.`
                    : "All scheduled doses for today are handled."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowKeypadSim((v) => !v)}
                className={`px-4 py-2.5 rounded-2xl font-extrabold border-2 text-sm min-h-[44px] transition ${
                  showKeypadSim
                    ? "bg-care-navy text-white border-care-navy shadow-tactile"
                    : "bg-care-sky text-care-navy border-teal-600 hover:bg-teal-100"
                }`}
              >
                {showKeypadSim
                  ? "Hide Patient Keypad Handset"
                  : "Open Patient Keypad Handset (Demo)"}
              </button>
            </div>

            {doses.length > 0 && (
              <div className="w-full h-3.5 rounded-full bg-stone-200 overflow-hidden border border-stone-300">
                <div
                  data-gsap="meter"
                  className="h-full bg-gradient-to-r from-care-teal to-emerald-500"
                  style={{
                    width: `${Math.round((takenCount / doses.length) * 100)}%`,
                  }}
                />
              </div>
            )}

            <div className="flex flex-wrap gap-2 pt-1">
              {[
                { key: "all", label: `All (${doses.length})` },
                { key: "due", label: `Waiting (${actionNeededCount})` },
                {
                  key: "done",
                  label: `Completed (${doses.length - actionNeededCount})`,
                },
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setFilter(tab.key)}
                  className={`px-4 py-2 rounded-xl text-sm font-bold border-2 ${
                    filter === tab.key
                      ? "bg-care-navy text-white border-care-navy"
                      : "bg-care-canvas text-slate-800 border-stone-300 hover:bg-stone-100"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {showKeypadSim && (
            <KeypadSimulator
              doses={doses}
              patientName={patientProfile?.name}
              language={patientProfile?.language || "hi"}
              busy={actingId !== null}
              onRespond={handleRespond}
              onSos={handleSos}
            />
          )}

          {loading && doses.length === 0 ? (
            <div className="bg-white border-2 border-stone-200 rounded-3xl p-8 text-center text-lg font-semibold text-slate-700">
              Loading today&apos;s medicines...
            </div>
          ) : visibleDoses.length === 0 ? (
            <div className="bg-white border-2 border-stone-300 rounded-3xl p-6 text-center space-y-4 shadow-card">
              <p className="text-xl font-bold text-slate-900">
                {doses.length === 0
                  ? "No doses scheduled for today."
                  : "No doses match this filter."}
              </p>
              {doses.length === 0 && (
                <div className="flex flex-wrap justify-center gap-3">
                  <Link
                    to="/upload"
                    className="inline-block px-6 py-3 rounded-2xl bg-care-navy text-white font-bold hover:bg-slate-800"
                  >
                    Upload a Prescription
                  </Link>
                  <button
                    type="button"
                    onClick={handleDemoSeed}
                    disabled={seeding}
                    className="px-6 py-3 rounded-2xl border-2 border-care-teal text-care-teal hover:bg-care-sky font-bold"
                  >
                    {seeding ? "Loading Demo..." : "Load Demo Data"}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <ul data-gsap="stagger-group" className="space-y-4">
              {visibleDoses.map((dose) => {
                const canAct =
                  dose.status === "pending" || dose.status === "sent";
                const isBusy = actingId === dose.id;
                const foodTiming =
                  dose.food_timing && dose.food_timing !== "any"
                    ? dose.food_timing
                    : getFoodTimingForDose(patientId, dose.medicine_name) ||
                      dose.food_timing;
                const period = getDayPeriod(dose.scheduled_at);

                return (
                  <li
                    key={dose.id}
                    data-gsap="stagger-item tilt-card"
                    data-tilt-max="2.5"
                    className="bg-white border-2 border-stone-300 rounded-3xl p-5 shadow-card card-hover-lift space-y-4"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span
                            className={`px-2.5 py-0.5 rounded-lg text-xs font-extrabold border ${period.tone}`}
                          >
                            {period.label}
                          </span>
                          <span className="text-xl sm:text-2xl font-extrabold text-care-navy">
                            {dose.medicine_name}
                          </span>
                          <StatusBadge status={dose.status} />
                          {dose.rx_required && (
                            <span className="px-2.5 py-0.5 rounded-full text-xs font-mono font-extrabold bg-rose-100 text-rose-900 border border-rose-300">
                              Rx Required
                            </span>
                          )}
                          {foodTiming && FOOD_LABELS[foodTiming] && (
                            <span className="px-3 py-1 rounded-full text-xs font-bold bg-care-sky text-care-navy border border-teal-400">
                              {FOOD_LABELS[foodTiming]}
                            </span>
                          )}
                        </div>
                        <p className="text-lg text-slate-800 font-medium">
                          Dose: <strong>{dose.dose_per_intake}</strong> · Time:{" "}
                          <strong className="font-mono">
                            {formatTime(dose.scheduled_at)}
                          </strong>
                          {dose.pill_note && (
                            <span className="ml-2 text-sm text-slate-600 font-semibold">
                              · {dose.pill_note}
                            </span>
                          )}
                        </p>
                        {dose.status === "sent" && (
                          <p className="text-sm font-semibold text-sky-900">
                            Agent reminder sent to patient&apos;s keypad phone — awaiting reply.
                          </p>
                        )}
                        {dose.last_reply && (
                          <p className="inline-block px-2.5 py-1 rounded-lg bg-amber-100 border border-amber-300 text-xs font-bold text-amber-950">
                            Latest Reply: {dose.last_reply}
                          </p>
                        )}
                      </div>

                      {(!canAct || dose.last_reply) && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleUndo(dose.id)}
                          className="px-3.5 py-2 rounded-xl border-2 border-stone-300 bg-care-canvas hover:bg-stone-200 text-xs font-extrabold text-slate-800 shrink-0"
                        >
                          ↺ {t("undo")}
                        </button>
                      )}
                    </div>

                    {canAct && (
                      <div className="pt-3 border-t border-stone-200 space-y-2">
                        <p className="text-xs font-bold uppercase tracking-wider text-slate-500">
                          Caregiver Log (After Phone Call / Manual)
                        </p>
                        <div className="grid grid-cols-2 sm:flex sm:flex-wrap gap-2.5">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              handleRespond(
                                dose.id,
                                "taken",
                                "Caregiver confirmed patient took dose"
                              )
                            }
                            className="px-5 py-3.5 rounded-2xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white font-extrabold text-base shadow-tactile min-h-[50px]"
                          >
                            {isBusy ? "Saving..." : "✓ Taken"}
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => openReasonModal(dose, "later")}
                            className="px-4 py-3.5 rounded-2xl bg-amber-100 hover:bg-amber-200 border-2 border-amber-400 text-amber-950 font-bold text-base min-h-[50px]"
                          >
                            Later
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => openReasonModal(dose, "skipped")}
                            className="px-4 py-3.5 rounded-2xl border-2 border-stone-300 bg-care-canvas hover:bg-stone-200 text-slate-900 font-bold text-base min-h-[50px]"
                          >
                            Skip
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleAgentCall(dose.id)}
                            className="px-4 py-3.5 rounded-2xl bg-care-navy hover:bg-slate-800 disabled:opacity-60 text-white font-bold text-sm min-h-[50px]"
                          >
                            {t("agent_call_btn")}
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => openReasonModal(dose, "unwell")}
                            className="px-4 py-3.5 rounded-2xl bg-rose-100 hover:bg-rose-200 border-2 border-rose-400 text-rose-950 font-bold text-base min-h-[50px]"
                          >
                            Unwell
                          </button>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}

      {noteModal && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 bg-slate-950/60 flex items-end sm:items-center justify-center p-4"
        >
          <div className="bg-white rounded-3xl border-2 border-stone-300 max-w-md w-full p-6 space-y-4 shadow-2xl">
            <h2 className="text-xl font-extrabold text-care-navy">
              Log &ldquo;{noteModal.status}&rdquo; for{" "}
              {noteModal.dose.medicine_name}
            </h2>
            <p className="text-sm text-slate-700">
              Tap a quick reason or add a short note from your call:
            </p>
            <div className="flex flex-wrap gap-2">
              {(QUICK_REASONS[noteModal.status] || []).map((reason) => (
                <button
                  key={reason}
                  type="button"
                  onClick={() => submitReasonModal(reason)}
                  className="px-3.5 py-2 rounded-xl bg-care-sky border border-teal-400 text-care-navy font-bold text-sm hover:bg-teal-100"
                >
                  {reason}
                </button>
              ))}
            </div>
            <input
              type="text"
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Optional note..."
              className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setNoteModal(null)}
                className="px-4 py-2.5 rounded-xl border-2 border-stone-300 font-bold text-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => submitReasonModal("")}
                className="px-5 py-2.5 rounded-xl bg-care-navy text-white font-bold"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
