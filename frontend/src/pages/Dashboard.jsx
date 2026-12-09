import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import {
  callPatientForDose,
  deleteMedicine,
  getAlerts,
  getDoseHistory,
  getEvents,
  getMedicines,
  getMobileAlerts,
  getSosEvents,
  getTodayDoses,
  getWeeklyReportUrl,
  notifyCaretakerMedicineRefill,
  orderMedicine,
  resolveSosEvent,
  respondToDose,
  restockMedicine,
  seedDemo,
  sendTestMobileAlert,
  setDemoSpeed,
} from "../api";
import { useI18n } from "../i18n";
import { advanceMockEscalation, DEMO_PATIENT_PROFILE } from "../mock";
import StatusBadge from "../components/StatusBadge";

const ESCALATION_STEPS = [
  { key: "L0", label: "L0 Call/SMS" },
  { key: "L1", label: "L1 Follow-up" },
  { key: "L2", label: "L2 Voice" },
  { key: "L3", label: "L3 Alert" },
];

function formatDateTime(isoString) {
  if (!isoString) return "";
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return dt.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function getEscalationStageIndex(events, dose) {
  if (dose.status === "missed") return 3;
  const match = events.find((e) =>
    String(e.details || "").includes(`#${dose.id}`)
  );
  if (!match) return dose.status === "sent" ? 0 : -1;
  if (match.type.includes("L3")) return 3;
  if (match.type.includes("L2")) return 2;
  if (match.type.includes("L1")) return 1;
  if (match.type.includes("L0")) return 0;
  return dose.status === "sent" ? 0 : -1;
}

export default function Dashboard({ patientProfile, useMock, onPatientSet }) {
  const { uiLang, t } = useI18n();
  const pageRef = useRef(null);
  const patientId = patientProfile?.patient_id;
  const patientPhone = patientProfile?.phone;

  const [alerts, setAlerts] = useState([]);
  const [events, setEvents] = useState([]);
  const [todayDoses, setTodayDoses] = useState([]);
  const [history, setHistory] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [sosEvents, setSosEvents] = useState([]);
  const [mobileAlertsState, setMobileAlertsState] = useState({
    provider: "simulated",
    alerts: [],
  });
  const [eventFilter, setEventFilter] = useState("all");
  const [loading, setLoading] = useState(false);
  const [actingId, setActingId] = useState(null);
  const [seeding, setSeeding] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [speedFactor, setSpeedFactor] = useState(1);
  const [copiedMsg, setCopiedMsg] = useState("");
  const [error, setError] = useState("");

  const fetchDashboard = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError("");
    try {
      const [
        alertsData,
        eventsData,
        todayData,
        historyData,
        medsData,
        sosData,
        mobileData,
      ] = await Promise.all([
        getAlerts(patientId),
        getEvents(patientId),
        getTodayDoses(patientId),
        getDoseHistory(patientId),
        getMedicines(patientId),
        getSosEvents(patientId),
        getMobileAlerts(patientId).catch(() => ({ provider: "simulated", alerts: [] })),
      ]);
      setAlerts(Array.isArray(alertsData) ? alertsData : []);
      setEvents(Array.isArray(eventsData) ? eventsData : []);
      setTodayDoses(Array.isArray(todayData) ? todayData : []);
      setHistory(Array.isArray(historyData) ? historyData : []);
      setMedicines(Array.isArray(medsData) ? medsData : []);
      setSosEvents(Array.isArray(sosData) ? sosData : []);
      setMobileAlertsState({
        provider: mobileData?.provider || "simulated",
        alerts: Array.isArray(mobileData?.alerts) ? mobileData.alerts : [],
      });
      setLastUpdated(new Date());
    } catch (err) {
      setError(err.message || "Failed to refresh caregiver dashboard.");
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    fetchDashboard();
  }, [fetchDashboard]);

  useEffect(() => {
    if (!patientId || !autoRefresh) return undefined;
    const timer = setInterval(fetchDashboard, 5000);
    return () => clearInterval(timer);
  }, [patientId, autoRefresh, fetchDashboard]);

  useEffect(() => {
    if (!patientId || !useMock || speedFactor <= 1) return undefined;
    const intervalMs = speedFactor >= 60 ? 3000 : 6000;
    const simTimer = setInterval(() => {
      const progressed = advanceMockEscalation(patientId);
      if (progressed) {
        fetchDashboard();
      }
    }, intervalMs);
    return () => clearInterval(simTimer);
  }, [patientId, useMock, speedFactor, fetchDashboard]);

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

  async function handleSpeedChange(factor) {
    setSpeedFactor(factor);
    try {
      await setDemoSpeed(factor);
    } catch (err) {
      setError(err.message || "Could not update demo speed.");
    }
  }

  async function handleSimulateStep() {
    if (!patientId) return;
    advanceMockEscalation(patientId);
    await fetchDashboard();
  }

  async function handleCallOutcome(doseId, status, note) {
    setActingId(doseId);
    setError("");
    try {
      await respondToDose(doseId, status, note);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not record call outcome.");
    } finally {
      setActingId(null);
    }
  }

  async function handleRestock(medicineId, qty = 30) {
    setActingId(`med-${medicineId}`);
    setError("");
    try {
      await restockMedicine(medicineId, qty);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not restock medicine.");
    } finally {
      setActingId(null);
    }
  }

  async function handleDeleteMed(medicineId) {
    setActingId(`med-${medicineId}`);
    setError("");
    try {
      await deleteMedicine(medicineId);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not remove medicine.");
    } finally {
      setActingId(null);
    }
  }

  async function handleOrderMed(medicineId) {
    setActingId(`med-${medicineId}`);
    setError("");
    try {
      await orderMedicine(medicineId);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not mark medicine ordered.");
    } finally {
      setActingId(null);
    }
  }

  async function handleNotifyCaretaker(medicineId) {
    setActingId(`med-${medicineId}`);
    setError("");
    try {
      const res = await notifyCaretakerMedicineRefill(medicineId);
      setCopiedMsg(`Alerted ${res?.caregiver_name || "caretaker"}!`);
      setTimeout(() => setCopiedMsg(""), 3000);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not send refill alert to caretaker.");
    } finally {
      setActingId(null);
    }
  }

  async function handleAgentCall(doseId) {
    setActingId(doseId);
    setError("");
    try {
      await callPatientForDose(doseId);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not place agent call.");
    } finally {
      setActingId(null);
    }
  }

  async function handleResolveSos(sosId) {
    setActingId(`sos-${sosId}`);
    setError("");
    try {
      await resolveSosEvent(sosId);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not resolve SOS alert.");
    } finally {
      setActingId(null);
    }
  }

  async function handleSendTestMobileAlert(recipientRole = "patient") {
    if (!patientId) return;
    setActingId(`mobile-${recipientRole}`);
    setError("");
    try {
      const res = await sendTestMobileAlert(patientId, recipientRole);
      const alertInfo = res?.alert;
      setCopiedMsg(
        `Mobile SMS alert queued for ${alertInfo?.recipient_role || recipientRole} (${alertInfo?.phone_number || "saved number"})`
      );
      setTimeout(() => setCopiedMsg(""), 3500);
      await fetchDashboard();
    } catch (err) {
      setError(err.message || "Could not send test mobile alert.");
    } finally {
      setActingId(null);
    }
  }

  function buildCaregiverSummaryText() {
    const taken = todayDoses.filter((d) => d.status === "taken").length;
    const missed = todayDoses.filter((d) => d.status === "missed").length;
    return [
      `Nivaaran Update — ${patientProfile?.name || `Patient #${patientId}`}`,
      `Today: ${taken}/${todayDoses.length} taken, ${missed} missed`,
      ...alerts.map((a) => `- [${a.type}] ${a.message}`),
      "Not a substitute for a doctor.",
    ].join("\n");
  }

  async function handleCopySummary() {
    try {
      await navigator.clipboard.writeText(buildCaregiverSummaryText());
      setCopiedMsg("Summary copied!");
      setTimeout(() => setCopiedMsg(""), 2500);
    } catch {
      setError("Could not access clipboard.");
    }
  }

  function handleWhatsAppShare() {
    const url = `https://wa.me/?text=${encodeURIComponent(buildCaregiverSummaryText())}`;
    window.open(url, "_blank", "noopener,noreferrer");
  }

  const missedDoses = history.filter((d) => d.status === "missed");
  const missedAlerts = alerts.filter((a) => a.type === "missed_dose");
  const activeSosList = sosEvents.filter((s) => !s.resolved);
  const refillAlerts = alerts.filter((a) => a.type === "refill");
  const followUpDoses = todayDoses.filter(
    (d) => d.status === "sent" || d.status === "missed" || d.status === "pending"
  );

  const totalHistory = history.length;
  const takenHistory = history.filter((d) => d.status === "taken").length;
  const adherencePct =
    totalHistory > 0 ? Math.round((takenHistory / totalHistory) * 100) : 0;

  const perMedicineStats = Object.values(
    history.reduce((acc, dose) => {
      const key = dose.medicine_name || "Medicine";
      if (!acc[key]) acc[key] = { name: key, total: 0, taken: 0 };
      acc[key].total += 1;
      if (dose.status === "taken") acc[key].taken += 1;
      return acc;
    }, {})
  );

  const filteredEvents = events.filter((evt) => {
    if (eventFilter === "escalations") {
      return /^L[0-3]_/.test(evt.type);
    }
    if (eventFilter === "replies") {
      return evt.type.includes("DOSE_") || evt.type.includes("UNWELL");
    }
    return true;
  });

  usePageMotion(pageRef, [uiLang, Boolean(patientId), medicines.length > 0]);
  useMicroInteractions(pageRef, [uiLang, patientId, medicines.length, todayDoses.length]);

  return (
    <section ref={pageRef} className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 data-gsap="hero-title" key={`dash-${uiLang}`} className="text-2xl sm:text-3xl font-extrabold text-care-navy tracking-tight">
            {t("dashboard_title")}
          </h1>
          <p data-gsap="hero-sub" className="text-slate-700 mt-1">
            Monitor agent escalations to the patient&apos;s keypad phone
            {lastUpdated
              ? ` · Synced ${lastUpdated.toLocaleTimeString()}`
              : ""}
          </p>
        </div>

        {patientId && (
          <div data-gsap="hero-actions" className="flex flex-wrap items-center gap-2">
            {patientPhone && (
              <a
                href={`tel:${patientPhone}`}
                data-gsap="magnetic"
                data-cursor="CALL"
                className="px-4 py-2.5 rounded-2xl bg-care-teal hover:bg-care-tealDark text-white font-extrabold text-sm min-h-[44px] inline-flex items-center shadow-tactile"
              >
                Call Patient
              </a>
            )}
            <button
              type="button"
              onClick={() => setAutoRefresh((v) => !v)}
              className={`px-4 py-2.5 rounded-2xl font-bold border-2 text-sm min-h-[44px] inline-flex items-center gap-2 ${
                autoRefresh
                  ? "bg-emerald-100 border-emerald-500 text-emerald-950"
                  : "bg-stone-200 border-stone-400 text-slate-900"
              }`}
            >
              {autoRefresh && (
                <span className="h-2 w-2 rounded-full bg-emerald-600 animate-pulse" />
              )}
              {autoRefresh ? "5s Auto-Refresh ON" : "Auto-Refresh PAUSED"}
            </button>
            <button
              type="button"
              onClick={fetchDashboard}
              disabled={loading}
              className="px-4 py-2.5 rounded-2xl border-2 border-stone-300 bg-white hover:bg-stone-100 font-bold text-sm min-h-[44px]"
            >
              {loading ? "Syncing..." : "Refresh Now"}
            </button>
          </div>
        )}
      </div>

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
            No active patient selected
          </h2>
          <p className="text-slate-700">
            Load demo data or register a patient in Setup to monitor alerts and events.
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
          {/* Active SOS Emergencies Banner */}
          {activeSosList.length > 0 && (
            <div className="bg-rose-100 border-4 border-rose-600 rounded-3xl p-5 space-y-3 shadow-card">
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full bg-rose-600 animate-ping" />
                <h2 className="text-xl font-extrabold text-rose-950">
                  ACTIVE SOS EMERGENCY ({activeSosList.length})
                </h2>
              </div>
              <div className="space-y-2.5">
                {activeSosList.map((sos) => (
                  <div
                    key={sos.id}
                    className="p-4 rounded-2xl bg-white border-2 border-rose-400 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
                  >
                    <div>
                      <p className="font-extrabold text-rose-950">{sos.message}</p>
                      <p className="text-xs font-mono text-rose-800 mt-1">
                        {formatDateTime(sos.created_at)}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2 shrink-0">
                      {patientPhone && (
                        <a
                          href={`tel:${patientPhone}`}
                          className="px-4 py-2 rounded-xl bg-rose-700 hover:bg-rose-800 text-white font-extrabold text-xs"
                        >
                          Call Patient
                        </a>
                      )}
                      <button
                        type="button"
                        disabled={actingId === `sos-${sos.id}`}
                        onClick={() => handleResolveSos(sos.id)}
                        className="px-4 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white font-extrabold text-xs"
                      >
                        Acknowledge &amp; Resolve
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Summary KPI Strip */}
          <div data-gsap="stagger-group" className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-stone-300 border-t-4 border-t-care-navy rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-slate-600">
                Overall Adherence
              </p>
              <p
                data-gsap="countup"
                data-count-to={adherencePct}
                data-count-suffix="%"
                className="text-3xl font-extrabold text-care-navy mt-1 font-mono tabular-nums"
              >
                {adherencePct}%
              </p>
            </div>
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-emerald-400 border-t-4 border-t-emerald-600 rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-emerald-900">
                Taken Today
              </p>
              <p className="text-3xl font-extrabold text-emerald-800 mt-1 font-mono tabular-nums">
                {todayDoses.filter((d) => d.status === "taken").length}/
                {todayDoses.length}
              </p>
            </div>
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-rose-400 border-t-4 border-t-rose-600 rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-rose-900">
                Missed Total
              </p>
              <p
                data-gsap="countup"
                data-count-to={missedDoses.length}
                className="text-3xl font-extrabold text-rose-800 mt-1 font-mono tabular-nums"
              >
                {missedDoses.length}
              </p>
            </div>
            <div data-gsap="stagger-item" className="bg-white border-2 border-stone-300 rounded-2xl p-3 flex flex-col justify-between gap-1.5 shadow-card">
              <button
                type="button"
                onClick={handleCopySummary}
                className="w-full py-1.5 px-2 rounded-xl bg-care-sky hover:bg-teal-100 border border-teal-400 text-xs font-extrabold text-care-navy"
              >
                {copiedMsg || "Copy Summary"}
              </button>
              <button
                type="button"
                onClick={handleWhatsAppShare}
                className="w-full py-1.5 px-2 rounded-xl bg-emerald-100 hover:bg-emerald-200 border border-emerald-400 text-xs font-extrabold text-emerald-950"
              >
                Share on WhatsApp
              </button>
              {useMock ? (
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="w-full py-1.5 px-2 rounded-xl bg-care-canvas hover:bg-stone-200 border border-stone-300 text-xs font-extrabold text-slate-900"
                >
                  Print Doctor Report
                </button>
              ) : (
                <a
                  href={getWeeklyReportUrl(patientId)}
                  target="_blank"
                  rel="noreferrer"
                  className="w-full py-1.5 px-2 rounded-xl bg-care-navy hover:bg-slate-800 text-center text-xs font-extrabold text-white"
                >
                  Download Weekly PDF
                </a>
              )}
            </div>
          </div>

          {/* 14-Day Visual Adherence Calendar */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-4 sm:p-5 shadow-card space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-extrabold text-care-navy">
                14-Day Adherence Trend
              </h2>
              <span className="text-xs text-slate-600 font-semibold">
                Green: All taken · Amber: Partial · Red: Missed · Gray: No logs
              </span>
            </div>
            <div className="grid grid-cols-7 gap-2">
              {Array.from({ length: 14 }, (_, idx) => {
                const d = new Date(Date.now() - (13 - idx) * 86_400_000);
                const iso = d.toISOString().slice(0, 10);
                const dayDoses = history.filter((h) =>
                  String(h.scheduled_at || "").startsWith(iso)
                );
                const takenDay = dayDoses.filter((x) => x.status === "taken").length;
                const missedDay = dayDoses.filter((x) => x.status === "missed").length;
                let cls = "bg-stone-100 border-stone-300 text-slate-500";
                if (dayDoses.length > 0) {
                  if (takenDay === dayDoses.length) {
                    cls = "bg-emerald-500 border-emerald-700 text-white";
                  } else if (missedDay > 0) {
                    cls = "bg-rose-500 border-rose-700 text-white";
                  } else {
                    cls = "bg-amber-400 border-amber-600 text-slate-950";
                  }
                }
                return (
                  <div
                    key={iso}
                    title={`${iso}: ${takenDay}/${dayDoses.length} taken`}
                    className={`rounded-xl border-2 py-1.5 text-center text-[11px] font-mono font-bold ${cls}`}
                  >
                    {d.getDate()}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Demo Escalation Speed Controls */}
          <div className="bg-white border-2 border-stone-300 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 shadow-card">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-extrabold text-care-navy">
                Demo Escalation Speed:
              </span>
              <div className="flex gap-2">
                {[1, 10, 60].map((factor) => (
                  <button
                    key={factor}
                    type="button"
                    onClick={() => handleSpeedChange(factor)}
                    className={`px-4 py-2 rounded-xl font-mono font-bold border-2 text-sm ${
                      speedFactor === factor
                        ? "bg-care-navy text-white border-care-navy"
                        : "bg-care-canvas text-slate-900 border-stone-300 hover:bg-stone-100"
                    }`}
                  >
                    {factor}x
                  </button>
                ))}
              </div>
            </div>

            {useMock && (
              <button
                type="button"
                onClick={handleSimulateStep}
                className="px-4 py-2 rounded-xl bg-amber-200 hover:bg-amber-300 border-2 border-amber-500 text-amber-950 font-extrabold text-sm"
              >
                Simulate Next Step (L0→L3)
              </button>
            )}
          </div>

          {/* Post-Agent-Call Caregiver Follow-Up with Visual L0-L3 Loop Meter */}
          {followUpDoses.length > 0 && (
            <div className="bg-white border-2 border-care-teal rounded-3xl p-5 sm:p-6 space-y-4 shadow-card">
              <div>
                <h2 className="text-xl font-extrabold text-care-navy">
                  After Agent Message / Call — Caregiver Follow-Up
                </h2>
                <p className="text-sm text-slate-700 mt-0.5">
                  See exactly which escalation stage the AI agent reached on the patient&apos;s keypad phone, then call or log the outcome.
                </p>
              </div>
              <div className="space-y-4">
                {followUpDoses.map((dose) => {
                  const stageIdx = getEscalationStageIndex(events, dose);
                  const isBusy = actingId === dose.id;
                  return (
                    <div
                      key={`followup-${dose.id}`}
                      className="p-4 rounded-2xl bg-care-canvas border-2 border-stone-300 space-y-3"
                    >
                      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span className="text-lg font-extrabold text-care-navy">
                            {dose.medicine_name} ({dose.dose_per_intake})
                          </span>
                          <StatusBadge status={dose.status} size="sm" />
                        </div>

                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleAgentCall(dose.id)}
                            className="px-3.5 py-2 rounded-xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white font-bold text-sm"
                          >
                            {t("agent_call_btn")}
                          </button>
                          {patientPhone && (
                            <a
                              href={`tel:${patientPhone}`}
                              className="px-3.5 py-2 rounded-xl bg-care-navy text-white font-bold text-sm hover:bg-slate-800"
                            >
                              Call {patientPhone}
                            </a>
                          )}
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              handleCallOutcome(
                                dose.id,
                                "taken",
                                "Caregiver spoke on phone: patient took dose"
                              )
                            }
                            className="px-3.5 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white font-bold text-sm"
                          >
                            Spoke — Took It
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              handleCallOutcome(
                                dose.id,
                                "later",
                                "Caregiver spoke on phone: will take shortly"
                              )
                            }
                            className="px-3.5 py-2 rounded-xl bg-amber-100 hover:bg-amber-200 border border-amber-400 text-amber-950 font-bold text-sm"
                          >
                            Taking Later
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              handleCallOutcome(
                                dose.id,
                                "unwell",
                                "Caregiver spoke on phone: patient unwell"
                              )
                            }
                            className="px-3.5 py-2 rounded-xl bg-rose-100 hover:bg-rose-200 border border-rose-400 text-rose-950 font-bold text-sm"
                          >
                            Unwell
                          </button>
                        </div>
                      </div>

                      {/* 4-Stage Visual Escalation Meter */}
                      <div className="grid grid-cols-4 gap-2 pt-1">
                        {ESCALATION_STEPS.map((step, idx) => {
                          const reached = stageIdx >= idx;
                          const isL3 = idx === 3 && reached;
                          return (
                            <div
                              key={step.key}
                              className={`rounded-xl px-2.5 py-2 border-2 text-center text-xs font-extrabold transition ${
                                isL3
                                  ? "bg-rose-100 border-rose-500 text-rose-950"
                                  : reached
                                  ? "bg-care-sky border-care-teal text-care-navy"
                                  : "bg-white border-stone-200 text-slate-400"
                              }`}
                            >
                              {step.label}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Missed Doses & Refill Alerts */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="bg-white border-2 border-rose-300 rounded-3xl p-5 space-y-3 shadow-card">
              <h2 className="text-xl font-extrabold text-rose-950">
                Missed Doses ({missedAlerts.length + missedDoses.length})
              </h2>
              {missedAlerts.length === 0 && missedDoses.length === 0 ? (
                <p className="text-slate-700">No missed doses reported.</p>
              ) : (
                <ul className="space-y-3">
                  {missedAlerts.map((alert, i) => (
                    <li
                      key={`alert-missed-${i}`}
                      className="p-3.5 rounded-2xl bg-rose-50 border-2 border-rose-300 text-rose-950"
                    >
                      <p className="font-bold">{alert.message}</p>
                      <p className="text-xs font-mono text-rose-800 mt-1">
                        {formatDateTime(alert.created_at)}
                      </p>
                    </li>
                  ))}
                  {missedDoses.map((dose) => (
                    <li
                      key={`dose-missed-${dose.id}`}
                      className="p-3.5 rounded-2xl bg-rose-50 border-2 border-rose-200 flex items-center justify-between gap-2"
                    >
                      <div>
                        <p className="font-bold text-slate-950">
                          {dose.medicine_name} ({dose.dose_per_intake})
                        </p>
                        <p className="text-xs font-mono text-slate-700">
                          {formatDateTime(dose.scheduled_at)}
                        </p>
                      </div>
                      <StatusBadge status={dose.status} size="sm" />
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="bg-white border-2 border-amber-300 rounded-3xl p-5 space-y-3 shadow-card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xl font-extrabold text-amber-950">
                  {t("refill_title")} ({refillAlerts.length})
                </h2>
                <Link
                  to="/refills"
                  className="text-xs font-extrabold text-care-teal underline"
                >
                  Open Refills Page →
                </Link>
              </div>
              {refillAlerts.length === 0 ? (
                <p className="text-slate-700">No upcoming refill alerts.</p>
              ) : (
                <ul className="space-y-3">
                  {refillAlerts.map((alert, i) => {
                    const matchedMed = medicines.find((m) =>
                      String(alert.message || "").toLowerCase().includes(String(m.name || "").toLowerCase())
                    );
                    const query = encodeURIComponent(matchedMed?.name || "medicine");
                    return (
                      <li
                        key={`alert-refill-${i}`}
                        className="p-3.5 rounded-2xl bg-amber-50 border-2 border-amber-300 text-amber-950 space-y-2"
                      >
                        <p className="font-bold">{alert.message}</p>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-xs font-mono text-amber-900">
                            {formatDateTime(alert.created_at)}
                          </p>
                          <div className="flex flex-wrap gap-1.5">
                            <a
                              href={`https://www.1mg.com/search/all?name=${query}`}
                              target="_blank"
                              rel="noreferrer"
                              className="px-2.5 py-1 rounded-lg bg-white border border-amber-400 text-xs font-extrabold text-care-navy hover:bg-amber-100"
                            >
                              {t("order_1mg")}
                            </a>
                            <a
                              href={`https://pharmeasy.in/search/all?name=${query}`}
                              target="_blank"
                              rel="noreferrer"
                              className="px-2.5 py-1 rounded-lg bg-white border border-amber-400 text-xs font-extrabold text-care-navy hover:bg-amber-100"
                            >
                              {t("order_pharmeasy")}
                            </a>
                            {matchedMed && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => handleNotifyCaretaker(matchedMed.id)}
                                  className="px-2.5 py-1 rounded-lg bg-care-navy text-white text-xs font-extrabold"
                                >
                                  {t("notify_caretaker")}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleRestock(matchedMed.id, 30)}
                                  className="px-2.5 py-1 rounded-lg bg-care-teal text-white text-xs font-extrabold"
                                >
                                  {t("restock_30")}
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>

          {/* Medicine Storage Capacity & Direct Order */}
          {medicines.length > 0 && (
            <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-3 shadow-card">
              <h2 className="text-xl font-extrabold text-care-navy">
                {t("storage_title")} ({medicines.length})
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {medicines.map((med) => {
                  const daysLeft = Number(med.days_left);
                  const urgentOrder = daysLeft <= 3;
                  const lowStock = daysLeft <= 7;
                  const cap = Math.max(1, Number(med.storage_capacity || med.quantity_total || 30));
                  const pct = Math.min(100, Math.round((Number(med.quantity_total) / cap) * 100));
                  const isBusy = actingId === `med-${med.id}`;
                  const medQuery = encodeURIComponent(`${med.name} ${med.strength || ""}`.trim());
                  return (
                    <div
                      key={med.id}
                      className={`p-4 rounded-2xl border-2 space-y-3 ${
                        urgentOrder
                          ? "bg-rose-50 border-rose-400"
                          : lowStock
                          ? "bg-amber-50 border-amber-400"
                          : "bg-care-canvas border-stone-300"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-extrabold text-care-navy">
                              {med.name} {med.strength}
                            </span>
                            {med.rx_required && (
                              <span className="px-2 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-100 text-rose-900 border border-rose-300">
                                Rx
                              </span>
                            )}
                            {urgentOrder && (
                              <span className="px-2 py-0.5 rounded-full text-[11px] font-extrabold bg-rose-600 text-white">
                                Order Alert ({daysLeft}d left)
                              </span>
                            )}
                            {med.order_status === "ordered" && (
                              <span className="px-2 py-0.5 rounded-full text-[11px] font-extrabold bg-sky-200 text-sky-950">
                                Ordered
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-700 font-semibold">
                            Storage: <span className="font-mono font-bold">{med.quantity_total}/{cap}</span> units ({pct}%) · {daysLeft}d left (Runs out {med.refill_date || "—"})
                          </p>
                          {med.pill_note && (
                            <p className="text-xs text-slate-600">{med.pill_note}</p>
                          )}
                        </div>
                      </div>

                      <div className="w-full h-2.5 rounded-full bg-white border border-stone-300 overflow-hidden">
                        <div
                          data-gsap="meter"
                          className={`h-full ${
                            urgentOrder ? "bg-rose-600" : lowStock ? "bg-amber-500" : "bg-care-teal"
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        <a
                          href={`https://www.1mg.com/search/all?name=${medQuery}`}
                          target="_blank"
                          rel="noreferrer"
                          data-cursor="ORDER"
                          className="px-2.5 py-1.5 rounded-xl bg-white border border-stone-300 hover:bg-stone-100 text-care-navy text-xs font-extrabold"
                        >
                          {t("order_1mg")}
                        </a>
                        <a
                          href={`https://pharmeasy.in/search/all?name=${medQuery}`}
                          target="_blank"
                          rel="noreferrer"
                          className="px-2.5 py-1.5 rounded-xl bg-white border border-stone-300 hover:bg-stone-100 text-care-navy text-xs font-extrabold"
                        >
                          {t("order_pharmeasy")}
                        </a>
                        {med.order_status !== "ordered" && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleOrderMed(med.id)}
                            className="px-2.5 py-1.5 rounded-xl bg-amber-200 hover:bg-amber-300 text-amber-950 text-xs font-extrabold"
                          >
                            {t("mark_ordered")}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleRestock(med.id, 30)}
                          className="px-2.5 py-1.5 rounded-xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white text-xs font-extrabold"
                        >
                          {t("restock_30")}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleDeleteMed(med.id)}
                          className="px-2.5 py-1.5 rounded-xl bg-rose-100 hover:bg-rose-200 border border-rose-300 text-rose-900 text-xs font-bold"
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Mobile Phone Alerts (SMS & Direct Phone) */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-4 shadow-card animate-fade-up">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <h2 className="text-xl font-extrabold text-care-navy">
                  {t("mobile_alerts_title")} ({mobileAlertsState.alerts.length})
                </h2>
                <p className="text-xs text-slate-600 mt-1">
                  Provider:{" "}
                  <span className="font-mono font-bold uppercase text-care-navy">
                    {mobileAlertsState.provider}
                  </span>{" "}
                  — Every dose call, missed escalation, low-stock warning, and SOS alert
                  automatically logs an SMS alert here (and sends via Twilio/Fast2SMS/Webhook
                  when configured, or lets you launch your phone&apos;s SMS app directly).
                </p>
              </div>
              <div className="flex flex-wrap gap-2 shrink-0">
                <button
                  type="button"
                  disabled={actingId === "mobile-patient"}
                  onClick={() => handleSendTestMobileAlert("patient")}
                  className="px-3.5 py-2 rounded-xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white font-extrabold text-xs shadow-tactile"
                >
                  {actingId === "mobile-patient" ? "Sending..." : t("send_test_sms")}
                </button>
                <button
                  type="button"
                  disabled={actingId === "mobile-caregiver"}
                  onClick={() => handleSendTestMobileAlert("caregiver")}
                  className="px-3.5 py-2 rounded-xl border-2 border-care-navy text-care-navy hover:bg-stone-100 disabled:opacity-60 font-extrabold text-xs"
                >
                  {actingId === "mobile-caregiver"
                    ? "Sending..."
                    : "Test Caretaker SMS"}
                </button>
              </div>
            </div>

            {mobileAlertsState.alerts.length === 0 ? (
              <p className="text-sm text-slate-600 bg-care-canvas rounded-2xl p-3 border border-stone-200">
                No mobile SMS alerts sent yet. Click &ldquo;{t("send_test_sms")}&rdquo;, trigger
                an Agent Call, or trigger SOS to see mobile phone alerts here.
              </p>
            ) : (
              <ul className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
                {mobileAlertsState.alerts.slice(0, 8).map((item) => (
                  <li
                    key={item.id}
                    className="p-3.5 rounded-2xl bg-care-canvas border-2 border-stone-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-extrabold uppercase bg-care-navy text-white">
                          {item.recipient_role}
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-mono font-bold bg-stone-200 text-slate-800">
                          {item.alert_type}
                        </span>
                        <span className="text-xs font-mono font-bold text-slate-700">
                          {item.phone_number}
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-100 text-emerald-900">
                          {item.status}
                        </span>
                      </div>
                      <p className="text-sm text-slate-900 font-semibold">
                        {item.message}
                      </p>
                      <p className="text-[11px] font-mono text-slate-500">
                        {formatDateTime(item.created_at)}
                      </p>
                    </div>
                    {item.phone_number && (
                      <div className="flex gap-2 shrink-0">
                        <a
                          href={`sms:${item.phone_number}?body=${encodeURIComponent(
                            item.message || ""
                          )}`}
                          className="px-3 py-1.5 rounded-xl bg-white border-2 border-care-teal text-care-teal hover:bg-teal-50 text-xs font-extrabold"
                        >
                          Open SMS App
                        </a>
                        <a
                          href={`tel:${item.phone_number}`}
                          className="px-3 py-1.5 rounded-xl bg-white border-2 border-stone-300 text-care-navy hover:bg-stone-100 text-xs font-extrabold"
                        >
                          Call
                        </a>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Per-Medicine Adherence */}
          {perMedicineStats.length > 0 && (
            <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-3 shadow-card">
              <h2 className="text-xl font-extrabold text-care-navy">
                Medicine Adherence Breakdown
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {perMedicineStats.map((item) => {
                  const pct = Math.round((item.taken / item.total) * 100);
                  return (
                    <div
                      key={item.name}
                      className="p-3.5 rounded-2xl bg-care-canvas border border-stone-300 space-y-1.5"
                    >
                      <div className="flex justify-between text-sm font-bold text-slate-900">
                        <span>{item.name}</span>
                        <span className="font-mono tabular-nums">
                          {item.taken}/{item.total} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 rounded-full bg-stone-200 overflow-hidden">
                        <div
                          className="h-full bg-care-teal"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Event Log Timeline */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-4 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-extrabold text-care-navy">
                Event Log Timeline
              </h2>
              <div className="flex flex-wrap gap-1.5">
                {[
                  { key: "all", label: "All" },
                  { key: "escalations", label: "Escalations (L0–L3)" },
                  { key: "replies", label: "Replies" },
                ].map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setEventFilter(tab.key)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold border-2 ${
                      eventFilter === tab.key
                        ? "bg-care-navy text-white border-care-navy"
                        : "bg-care-canvas text-slate-800 border-stone-300"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {filteredEvents.length === 0 ? (
              <p className="text-slate-700">
                No matching reminder or escalation events yet.
              </p>
            ) : (
              <ol className="relative border-l-4 border-care-teal pl-5 space-y-4">
                {filteredEvents.map((evt, idx) => (
                  <li key={idx} className="space-y-1 relative">
                    <span
                      className="absolute -left-[26px] top-1.5 h-3 w-3 rounded-full bg-care-teal ring-4 ring-white"
                      aria-hidden="true"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="px-2.5 py-0.5 rounded-md bg-care-sky text-care-navy text-xs font-mono font-bold uppercase border border-teal-300">
                        {evt.type}
                      </span>
                      <span className="text-xs font-mono text-slate-600">
                        {formatDateTime(evt.timestamp)}
                      </span>
                    </div>
                    <p className="text-base text-slate-900 font-medium">
                      {evt.details}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </div>

          {/* All Dose History */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-4 shadow-card">
            <h2 className="text-xl font-extrabold text-care-navy">
              All Dose History ({history.length})
            </h2>
            {history.length === 0 ? (
              <p className="text-slate-700">No dose history available yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b-2 border-stone-300 text-sm uppercase text-slate-700">
                      <th className="py-2 pr-4">Medicine</th>
                      <th className="py-2 pr-4">Dose</th>
                      <th className="py-2 pr-4">Scheduled At</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-200">
                    {history.map((dose) => (
                      <tr key={dose.id}>
                        <td className="py-3 pr-4 font-bold text-slate-900">
                          {dose.medicine_name}
                        </td>
                        <td className="py-3 pr-4 text-slate-800">
                          {dose.dose_per_intake}
                        </td>
                        <td className="py-3 pr-4 text-slate-700 text-sm font-mono">
                          {formatDateTime(dose.scheduled_at)}
                        </td>
                        <td className="py-3">
                          <StatusBadge status={dose.status} size="sm" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
