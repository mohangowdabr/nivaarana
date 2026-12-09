import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import {
  getAlerts,
  getEvents,
  getMedicines,
  notifyCaretakerAllRefills,
  notifyCaretakerMedicineRefill,
  orderMedicine,
  restockMedicine,
  seedDemo,
} from "../api";
import { useI18n } from "../i18n";
import { DEMO_PATIENT_PROFILE } from "../mock";

export default function Refills({ patientProfile, onPatientSet }) {
  const { uiLang, t } = useI18n();
  const pageRef = useRef(null);
  const patientId = patientProfile?.patient_id;
  const caregiverName = patientProfile?.caregiver_name || "Caregiver";
  const caregiverPhone = patientProfile?.caregiver_phone || "";

  const [medicines, setMedicines] = useState([]);
  const [refillAlerts, setRefillAlerts] = useState([]);
  const [refillEvents, setRefillEvents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [seeding, setSeeding] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const loadRefills = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError("");
    try {
      const [medsData, alertsData, eventsData] = await Promise.all([
        getMedicines(patientId),
        getAlerts(patientId),
        getEvents(patientId),
      ]);
      setMedicines(Array.isArray(medsData) ? medsData : []);
      setRefillAlerts(
        (Array.isArray(alertsData) ? alertsData : []).filter((a) => a.type === "refill")
      );
      setRefillEvents(
        (Array.isArray(eventsData) ? eventsData : []).filter((e) =>
          /REFILL|ORDERED|RESTOCKED/.test(e.type)
        )
      );
    } catch (err) {
      setError(err.message || "Could not load medicine refill alerts.");
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadRefills();
  }, [loadRefills]);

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

  async function handleNotifyOne(medId) {
    setBusyId(`notify-${medId}`);
    setError("");
    setNotice("");
    try {
      const res = await notifyCaretakerMedicineRefill(medId);
      const via = Array.isArray(res?.delivered_via) ? res.delivered_via.join(", ") : "alert";
      setNotice(
        `Refill message sent to caretaker ${res?.caregiver_name || caregiverName} (${via})!`
      );
      await loadRefills();
    } catch (err) {
      setError(err.message || "Could not notify caretaker.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleNotifyAll() {
    if (!patientId) return;
    setBusyId("notify-all");
    setError("");
    setNotice("");
    try {
      const res = await notifyCaretakerAllRefills(patientId);
      setNotice(
        `Sent ${res?.count || 0} refill alert message(s) to caretaker ${caregiverName}!`
      );
      await loadRefills();
    } catch (err) {
      setError(err.message || "Could not send refill alerts.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleOrder(medId) {
    setBusyId(`order-${medId}`);
    setError("");
    try {
      await orderMedicine(medId);
      setNotice("Marked medicine as Ordered.");
      await loadRefills();
    } catch (err) {
      setError(err.message || "Could not mark ordered.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRestock(medId) {
    setBusyId(`restock-${medId}`);
    setError("");
    try {
      await restockMedicine(medId, 30);
      setNotice("Restocked +30 units and updated refill date.");
      await loadRefills();
    } catch (err) {
      setError(err.message || "Could not restock medicine.");
    } finally {
      setBusyId(null);
    }
  }

  const urgentMeds = medicines.filter((m) => Number(m.days_left) <= 3);
  const lowMeds = medicines.filter((m) => Number(m.days_left) <= 7);

  usePageMotion(pageRef, [uiLang, Boolean(patientId), medicines.length > 0]);
  useMicroInteractions(pageRef, [uiLang, patientId, medicines.length]);

  return (
    <section ref={pageRef} className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 data-gsap="hero-title" key={`refills-${uiLang}`} className="text-2xl sm:text-3xl font-extrabold text-care-navy tracking-tight">
            {t("refills_title")}
          </h1>
          <p data-gsap="hero-sub" className="text-slate-700 mt-1">
            Automatic 2–3 day low-stock warnings go straight to caretaker{" "}
            <strong>{caregiverName}</strong>
            {caregiverPhone ? ` (${caregiverPhone})` : ""} via Telegram/SMS so you can order immediately.
          </p>
        </div>

        {patientId && (
          <div data-gsap="hero-actions" className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busyId === "notify-all" || medicines.length === 0}
              onClick={handleNotifyAll}
              data-gsap="magnetic"
              data-cursor="ALERT"
              className="px-4 py-3 rounded-2xl bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-slate-950 font-extrabold text-sm shadow-tactile"
            >
              {busyId === "notify-all" ? "Sending..." : t("notify_all_caretaker")}
            </button>
            <button
              type="button"
              onClick={loadRefills}
              disabled={loading}
              className="px-4 py-3 rounded-2xl border-2 border-stone-300 bg-white hover:bg-stone-100 font-bold text-sm"
            >
              {loading ? "..." : t("refresh")}
            </button>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="p-4 rounded-2xl bg-rose-100 border-2 border-rose-500 text-rose-950 font-semibold">
          {error}
        </div>
      )}

      {notice && (
        <div role="status" className="p-4 rounded-2xl bg-emerald-100 border-2 border-emerald-500 text-emerald-950 font-bold">
          {notice}
        </div>
      )}

      {!patientId ? (
        <div className="bg-white border-2 border-stone-300 rounded-3xl p-8 text-center space-y-4 shadow-card">
          <h2 className="text-2xl font-extrabold text-care-navy">No patient loaded yet</h2>
          <p className="text-slate-700">Load demo data or set up a patient to track medicine storage and refill alerts.</p>
          <div className="flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={handleDemoSeed}
              disabled={seeding}
              className="px-6 py-3.5 rounded-2xl bg-care-teal hover:bg-care-tealDark text-white font-extrabold"
            >
              {seeding ? "Loading Demo..." : "Load Instant Demo"}
            </button>
            <Link to="/setup" className="px-6 py-3.5 rounded-2xl border-2 border-care-navy text-care-navy font-extrabold">
              Go to Setup
            </Link>
          </div>
        </div>
      ) : (
        <>
          {/* Summary Strip */}
          <div data-gsap="stagger-group" className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-rose-300 border-t-4 border-t-rose-600 rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-rose-900">Urgent (≤ 3 Days Left)</p>
              <p data-gsap="countup" data-count-to={urgentMeds.length} className="text-3xl font-extrabold text-rose-700 mt-1 font-mono">{urgentMeds.length}</p>
            </div>
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-amber-300 border-t-4 border-t-amber-500 rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-amber-900">Upcoming Refills (≤ 7 Days)</p>
              <p data-gsap="countup" data-count-to={lowMeds.length} className="text-3xl font-extrabold text-amber-700 mt-1 font-mono">{lowMeds.length}</p>
            </div>
            <div data-gsap="stagger-item tilt-card" className="bg-white border-2 border-stone-300 border-t-4 border-t-care-teal rounded-2xl p-4 shadow-card card-hover-lift">
              <p className="text-xs font-bold uppercase text-slate-600">Total Medicines Tracked</p>
              <p data-gsap="countup" data-count-to={medicines.length} className="text-3xl font-extrabold text-care-navy mt-1 font-mono">{medicines.length}</p>
            </div>
          </div>

          {/* Active Refill Alerts */}
          <div className="bg-white border-2 border-amber-300 rounded-3xl p-5 space-y-3 shadow-card">
            <h2 className="text-xl font-extrabold text-amber-950">
              {t("refill_title")} ({refillAlerts.length})
            </h2>
            {refillAlerts.length === 0 ? (
              <p className="text-slate-700">All medicines currently have healthy storage stock.</p>
            ) : (
              <ul className="space-y-3">
                {refillAlerts.map((alert, i) => (
                  <li
                    key={i}
                    className="p-4 rounded-2xl bg-amber-50 border-2 border-amber-300 text-amber-950 font-bold"
                  >
                    {alert.message}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Medicine Storage & Direct Order Cards */}
          <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-4 shadow-card">
            <h2 className="text-xl font-extrabold text-care-navy">
              {t("storage_title")} ({medicines.length})
            </h2>

            {medicines.length === 0 ? (
              <p className="text-slate-700">
                No medicines tracked yet.{" "}
                <Link to="/upload" className="text-care-teal font-bold underline">
                  Upload a prescription →
                </Link>
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {medicines.map((med) => {
                  const daysLeft = Number(med.days_left);
                  const urgent = daysLeft <= 3;
                  const low = daysLeft <= 7;
                  const cap = Math.max(1, Number(med.storage_capacity || med.quantity_total || 30));
                  const pct = Math.min(100, Math.round((Number(med.quantity_total) / cap) * 100));
                  const q = encodeURIComponent(`${med.name} ${med.strength || ""}`.trim());
                  return (
                    <div
                      key={med.id}
                      className={`p-4 rounded-2xl border-2 space-y-3 ${
                        urgent
                          ? "bg-rose-50 border-rose-400"
                          : low
                          ? "bg-amber-50 border-amber-400"
                          : "bg-care-canvas border-stone-300"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-lg font-extrabold text-care-navy">
                            {med.name} {med.strength}
                          </span>
                          {med.rx_required && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-100 text-rose-900 border border-rose-300">
                              Rx
                            </span>
                          )}
                          {urgent && (
                            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-rose-600 text-white">
                              Order Now ({daysLeft}d)
                            </span>
                          )}
                          {med.order_status === "ordered" && (
                            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-sky-200 text-sky-950">
                              Ordered
                            </span>
                          )}
                        </div>
                      </div>

                      <p className="text-xs font-semibold text-slate-700">
                        Storage: <span className="font-mono font-bold">{med.quantity_total}/{cap}</span> units ({pct}%) ·{" "}
                        <strong>{daysLeft} days left</strong> (Refill by {med.refill_date || "—"})
                      </p>

                      <div className="w-full h-3 rounded-full bg-white border border-stone-300 overflow-hidden">
                        <div
                          data-gsap="meter"
                          className={`h-full ${urgent ? "bg-rose-600" : low ? "bg-amber-500" : "bg-care-teal"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>

                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busyId === `notify-${med.id}`}
                          onClick={() => handleNotifyOne(med.id)}
                          className="px-3 py-1.5 rounded-xl bg-care-navy hover:bg-slate-800 text-white text-xs font-extrabold"
                        >
                          {busyId === `notify-${med.id}` ? "Sending..." : t("notify_caretaker")}
                        </button>
                        <a
                          href={`https://www.1mg.com/search/all?name=${q}`}
                          target="_blank"
                          rel="noreferrer"
                          className="px-3 py-1.5 rounded-xl bg-white border border-stone-300 hover:bg-stone-100 text-care-navy text-xs font-extrabold"
                        >
                          {t("order_1mg")}
                        </a>
                        <a
                          href={`https://pharmeasy.in/search/all?name=${q}`}
                          target="_blank"
                          rel="noreferrer"
                          className="px-3 py-1.5 rounded-xl bg-white border border-stone-300 hover:bg-stone-100 text-care-navy text-xs font-extrabold"
                        >
                          {t("order_pharmeasy")}
                        </a>
                        {med.order_status !== "ordered" && (
                          <button
                            type="button"
                            disabled={busyId === `order-${med.id}`}
                            onClick={() => handleOrder(med.id)}
                            className="px-3 py-1.5 rounded-xl bg-amber-200 hover:bg-amber-300 text-amber-950 text-xs font-extrabold"
                          >
                            {t("mark_ordered")}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busyId === `restock-${med.id}`}
                          onClick={() => handleRestock(med.id)}
                          className="px-3 py-1.5 rounded-xl bg-care-teal hover:bg-care-tealDark text-white text-xs font-extrabold"
                        >
                          {t("restock_30")}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Caretaker Refill Notification Log */}
          {refillEvents.length > 0 && (
            <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 space-y-3 shadow-card">
              <h2 className="text-lg font-extrabold text-care-navy">
                Caretaker Refill Notification Log
              </h2>
              <ul className="space-y-2 text-sm">
                {refillEvents.map((e, i) => (
                  <li key={i} className="p-3 rounded-xl bg-care-canvas border border-stone-200">
                    <span className="font-mono text-xs font-bold text-care-teal mr-2">{e.type}</span>
                    <span className="text-slate-900 font-medium">{e.details}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
