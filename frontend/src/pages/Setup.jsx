import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import {
  createPatient,
  deletePatient,
  detectTelegramChat,
  getPatients,
  getTelegramSettings,
  saveTelegramSettings,
  seedDemo,
  testTelegramMessage,
  updatePatient,
} from "../api";
import { DEMO_PATIENT_PROFILE } from "../mock";
import { PATIENT_LANGUAGES, useI18n } from "../i18n";

const INITIAL_FORM = {
  name: "",
  language: "hi",
  keypad_only: true,
  telegram_chat_id: "",
  phone: "",
  caregiver_name: "",
  caregiver_telegram_chat_id: "",
  caregiver_phone: "",
  backup_caregiver_name: "",
  backup_caregiver_phone: "",
  breakfast_time: "08:00",
  lunch_time: "13:00",
  dinner_time: "20:00",
  bedtime: "22:00",
};

export default function Setup({ patientProfile, onPatientSet }) {
  const { uiLang, t } = useI18n();
  const pageRef = useRef(null);
  const [form, setForm] = useState(INITIAL_FORM);
  const [editingId, setEditingId] = useState(null);
  const [patientsList, setPatientsList] = useState([]);
  const [showTelegram, setShowTelegram] = useState(true);
  const [tgToken, setTgToken] = useState("");
  const [tgChatId, setTgChatId] = useState("");
  const [tgStatus, setTgStatus] = useState({ has_token: false, token_hint: "" });
  const [tgMsg, setTgMsg] = useState("");
  const [tgBusy, setTgBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [toastMsg, setToastMsg] = useState("");
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  const patientId = patientProfile?.patient_id;

  usePageMotion(pageRef, [uiLang]);
  useMicroInteractions(pageRef, [uiLang, patientsList.length]);

  function showToast(msg) {
    setToastMsg(msg);
    setTimeout(() => {
      setToastMsg((cur) => (cur === msg ? "" : cur));
    }, 4000);
  }

  function refreshPatients() {
    getPatients()
      .then((list) => {
        if (Array.isArray(list)) setPatientsList(list);
      })
      .catch(() => {});
  }

  useEffect(() => {
    refreshPatients();
    getTelegramSettings()
      .then((cfg) => {
        if (cfg) {
          setTgStatus({ has_token: Boolean(cfg.has_token), token_hint: cfg.token_hint || "" });
          if (cfg.chat_id) setTgChatId(cfg.chat_id);
        }
      })
      .catch(() => {});
  }, [patientId]);

  function updateField(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }));
  }

  async function handleDemoSeed() {
    setError("");
    setSuccessMsg("");
    setSeeding(true);
    try {
      const res = await seedDemo();
      onPatientSet({
        ...DEMO_PATIENT_PROFILE,
        patient_id: res.patient_id,
      });
      setSuccessMsg(
        `Demo loaded! Ramesh Sharma (Patient #${res.patient_id}, Keypad Phone) with caregiver Priya Sharma.`
      );
      showToast("Demo Patient #1 loaded!");
      refreshPatients();
    } catch (err) {
      setError(err.message || "Could not load demo data.");
    } finally {
      setSeeding(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    setError("");
    setSuccessMsg("");

    if (!form.name.trim()) {
      setError("Please enter the patient's name.");
      return;
    }
    if (form.keypad_only && !form.phone.trim()) {
      setError(
        "Please enter the patient's keypad phone number so calls/messages can reach them."
      );
      return;
    }
    if (!form.caregiver_name.trim()) {
      setError("Please enter the caregiver's name.");
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        name: form.name.trim(),
        language: form.language,
        telegram_chat_id: form.telegram_chat_id.trim(),
        phone: form.phone.trim(),
        caregiver: {
          name: form.caregiver_name.trim(),
          telegram_chat_id: form.caregiver_telegram_chat_id.trim(),
          phone: form.caregiver_phone.trim(),
        },
        backup_caregiver_name: form.backup_caregiver_name.trim(),
        backup_caregiver_phone: form.backup_caregiver_phone.trim(),
        meal_routine: {
          breakfast_time: form.breakfast_time,
          lunch_time: form.lunch_time,
          dinner_time: form.dinner_time,
          bedtime: form.bedtime,
        },
      };

      if (editingId) {
        await updatePatient(editingId, payload);
        onPatientSet({
          patient_id: editingId,
          name: payload.name,
          phone: payload.phone,
          language: payload.language,
          keypad_only: form.keypad_only,
          caregiver_name: payload.caregiver.name,
          caregiver_phone: payload.caregiver.phone,
          meal_routine: payload.meal_routine,
        });
        setSuccessMsg(`Updated ${payload.name} (Patient #${editingId}).`);
        showToast(`Updated ${payload.name}!`);
        setEditingId(null);
        setForm(INITIAL_FORM);
      } else {
        const res = await createPatient(payload);
        onPatientSet({
          patient_id: res.patient_id,
          name: payload.name,
          phone: payload.phone,
          language: payload.language,
          keypad_only: form.keypad_only,
          caregiver_name: payload.caregiver.name,
          caregiver_phone: payload.caregiver.phone,
          meal_routine: payload.meal_routine,
        });
        setSuccessMsg(
          `Saved ${payload.name} (Patient #${res.patient_id}). Next, upload their prescription or check Today's doses.`
        );
        showToast(`Saved ${payload.name} (#${res.patient_id})!`);
        setForm(INITIAL_FORM);
      }
      refreshPatients();
    } catch (err) {
      setError(err.message || "Failed to save patient profile.");
    } finally {
      setSubmitting(false);
    }
  }

  function startEditPatient(p) {
    setEditingId(p.patient_id);
    setForm({
      name: p.name || "",
      language: p.language || "hi",
      keypad_only: p.keypad_only !== false,
      telegram_chat_id: p.telegram_chat_id || "",
      phone: p.phone || "",
      caregiver_name: p.caregiver_name || "",
      caregiver_telegram_chat_id: p.caregiver_telegram_chat_id || "",
      caregiver_phone: p.caregiver_phone || "",
      backup_caregiver_name: p.backup_caregiver_name || "",
      backup_caregiver_phone: p.backup_caregiver_phone || "",
      breakfast_time: p.breakfast_time || "08:00",
      lunch_time: p.lunch_time || "13:00",
      dinner_time: p.dinner_time || "20:00",
      bedtime: p.bedtime || "22:00",
    });
    setError("");
    setSuccessMsg("");
    showToast(`Editing #${p.patient_id} ${p.name} — scroll down to Update`);
  }

  async function handleDeletePatient(p) {
    setError("");
    try {
      await deletePatient(p.patient_id);
      const remaining = patientsList.filter((item) => item.patient_id !== p.patient_id);
      setPatientsList(remaining);
      if (Number(patientId) === Number(p.patient_id)) {
        onPatientSet(remaining[0] || null);
      }
      if (Number(editingId) === Number(p.patient_id)) {
        setEditingId(null);
        setForm(INITIAL_FORM);
      }
      showToast(`Deleted #${p.patient_id} ${p.name}`);
    } catch (err) {
      setError(err.message || "Could not delete patient.");
    }
  }

  return (
    <section ref={pageRef} className="space-y-6">
      {toastMsg && (
        <div
          role="status"
          className="fixed top-20 left-1/2 z-50 px-5 py-3 rounded-2xl bg-emerald-700 text-white font-extrabold text-sm shadow-2xl border-2 border-emerald-300 animate-toast"
        >
          ✓ {toastMsg}
        </div>
      )}
      {/* Distinctive Hero Banner showing Caregiver <-> Agent <-> Keypad Phone Loop */}
      <div className="bg-care-navy text-white rounded-3xl p-6 border-2 border-care-navy shadow-card relative overflow-hidden">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
          <div className="space-y-2 max-w-xl">
            <span className="inline-block px-3 py-1 rounded-full bg-teal-400/20 border border-teal-300/40 text-teal-200 text-xs font-extrabold uppercase tracking-wider">
              Caregiver Setup · Step 1
            </span>
            <h1 data-gsap="hero-title" key={`setup-${uiLang}`} className="text-2xl sm:text-3xl font-extrabold tracking-tight">
              {t("setup_title")}
            </h1>
            <p data-gsap="hero-sub" className="text-slate-200 text-base">
              You manage prescriptions here. The elderly patient simply answers calls or keypad prompts—and you get alerted if a dose is missed.
            </p>
          </div>

          <div data-gsap="hero-actions" className="flex flex-col sm:flex-row lg:flex-col items-stretch sm:items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={handleDemoSeed}
              disabled={seeding || submitting}
              data-gsap="magnetic"
              data-cursor="DEMO"
              className="px-6 py-4 rounded-2xl bg-amber-300 hover:bg-amber-200 disabled:opacity-60 text-slate-950 font-extrabold text-lg shadow-tactile whitespace-nowrap min-h-[54px]"
            >
              {seeding ? "Loading Demo..." : "Load Instant Demo"}
            </button>
            <span className="text-xs text-slate-300 text-center">
              Seeds Ramesh (#1) + 3 medicines
            </span>
          </div>
        </div>

        {/* Visual 3-Step Loop Strip */}
        <div data-gsap="stagger-group" className="mt-5 pt-4 border-t border-white/15 grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
          <div data-gsap="stagger-item" className="rounded-xl bg-white/10 px-3.5 py-2.5 flex items-center gap-2.5">
            <span className="font-mono font-bold text-amber-300">01</span>
            <span>Caregiver uploads Rx here</span>
          </div>
          <div data-gsap="stagger-item" className="rounded-xl bg-white/10 px-3.5 py-2.5 flex items-center gap-2.5">
            <span className="font-mono font-bold text-teal-300">02</span>
            <span>Agent calls/texts patient&apos;s keypad phone</span>
          </div>
          <div data-gsap="stagger-item" className="rounded-xl bg-white/10 px-3.5 py-2.5 flex items-center gap-2.5">
            <span className="font-mono font-bold text-emerald-300">03</span>
            <span>No reply? Caregiver alerted at L3</span>
          </div>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="p-4 rounded-2xl bg-rose-100 border-2 border-rose-500 text-rose-950 font-semibold"
        >
          {error}
        </div>
      )}

      {successMsg && (
        <div
          role="status"
          className="p-5 rounded-2xl bg-emerald-100 border-2 border-emerald-500 text-emerald-950 space-y-3 shadow-card"
        >
          <p className="font-extrabold text-lg">{successMsg}</p>
          <div className="flex flex-wrap gap-3">
            <Link
              to="/upload"
              className="px-4 py-2.5 rounded-xl bg-emerald-800 text-white font-bold hover:bg-emerald-900"
            >
              1. Upload Prescription
            </Link>
            <Link
              to="/today"
              className="px-4 py-2.5 rounded-xl bg-white border-2 border-emerald-700 text-emerald-900 font-bold hover:bg-emerald-50"
            >
              2. Today&apos;s Doses &amp; Keypad Sim
            </Link>
            <Link
              to="/dashboard"
              className="px-4 py-2.5 rounded-xl bg-white border-2 border-emerald-700 text-emerald-900 font-bold hover:bg-emerald-50"
            >
              3. Caregiver Alerts
            </Link>
          </div>
        </div>
      )}

      {patientsList.length > 0 && (
        <div className="p-4 rounded-2xl bg-white border-2 border-stone-300 shadow-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-extrabold text-care-navy text-sm uppercase tracking-wider">
              Saved Patients ({patientsList.length})
            </span>
            {patientId && (
              <Link
                to="/today"
                className="text-sm font-extrabold text-care-teal underline hover:text-care-tealDark"
              >
                Open Today&apos;s Schedule →
              </Link>
            )}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {patientsList.map((p) => {
              const active = Number(p.patient_id) === Number(patientId);
              return (
                <div
                  key={p.patient_id}
                  className={`p-3 rounded-2xl border-2 flex items-center justify-between gap-2 transition ${
                    active
                      ? "bg-care-sky/60 border-care-teal"
                      : "bg-care-canvas border-stone-300"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      onPatientSet(p);
                      showToast(`Switched to #${p.patient_id} ${p.name}`);
                    }}
                    className="text-left min-w-0 flex-1"
                  >
                    <p className="font-extrabold text-care-navy text-sm truncate">
                      #{p.patient_id} · {p.name} ({String(p.language || "hi").toUpperCase()})
                    </p>
                    <p className="text-xs text-slate-600 font-mono truncate">
                      {p.phone || "No phone"} {active ? "· ACTIVE" : ""}
                    </p>
                  </button>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => startEditPatient(p)}
                      className="px-2.5 py-1.5 rounded-xl bg-white border border-stone-300 hover:bg-stone-100 text-xs font-extrabold text-care-navy"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeletePatient(p)}
                      className="px-2.5 py-1.5 rounded-xl bg-rose-100 hover:bg-rose-200 border border-rose-300 text-xs font-extrabold text-rose-900"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="bg-white border-2 border-stone-300 rounded-3xl p-5 sm:p-7 shadow-card space-y-6"
      >
        <div>
          <h2 className="text-xl font-extrabold text-care-navy border-b-2 border-stone-200 pb-2 mb-4">
            1. Patient Details (Elderly User)
          </h2>

          <label className="mb-4 flex items-start gap-3 p-4 rounded-2xl bg-care-sky/70 border-2 border-teal-600/40 cursor-pointer">
            <input
              type="checkbox"
              checked={form.keypad_only}
              onChange={(e) => updateField("keypad_only", e.target.checked)}
              className="mt-1 h-5 w-5 accent-teal-700"
            />
            <div>
              <span className="font-extrabold text-care-navy block">
                Patient uses a basic keypad phone (Calls / SMS / Keypad replies only)
              </span>
              <span className="text-sm text-slate-700">
                Patient does not need Telegram or this web app — Nivaaran reaches their phone and alerts you if they miss a dose.
              </span>
            </div>
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Patient Full Name *
              </span>
              <input
                type="text"
                required
                value={form.name}
                onChange={(e) => updateField("name", e.target.value)}
                placeholder="e.g., Ramesh Sharma"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Voice / Message Language
              </span>
              <select
                value={form.language}
                onChange={(e) => updateField("language", e.target.value)}
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white"
              >
                {PATIENT_LANGUAGES.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Patient Keypad Phone Number {form.keypad_only ? "*" : ""}
              </span>
              <input
                type="tel"
                inputMode="tel"
                required={form.keypad_only}
                value={form.phone}
                onChange={(e) => updateField("phone", e.target.value)}
                placeholder="e.g., +91 98100 11223"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white font-mono"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Patient Telegram Chat ID{" "}
                <span className="text-sm font-normal text-slate-600">
                  ({form.keypad_only ? "Optional" : "Recommended"})
                </span>
              </span>
              <input
                type="text"
                inputMode="numeric"
                value={form.telegram_chat_id}
                onChange={(e) => updateField("telegram_chat_id", e.target.value)}
                placeholder="Optional (e.g., 900112233)"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white font-mono"
              />
            </label>
          </div>
        </div>

        <div>
          <h2 className="text-xl font-extrabold text-care-navy border-b-2 border-stone-200 pb-2 mb-4">
            2. Caregiver Details (Receives Escalation Alerts)
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block sm:col-span-2">
              <span className="block font-bold text-slate-900 mb-1">
                Caregiver Full Name *
              </span>
              <input
                type="text"
                required
                value={form.caregiver_name}
                onChange={(e) => updateField("caregiver_name", e.target.value)}
                placeholder="e.g., Priya Sharma"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Caregiver Telegram Chat ID
              </span>
              <input
                type="text"
                inputMode="numeric"
                value={form.caregiver_telegram_chat_id}
                onChange={(e) =>
                  updateField("caregiver_telegram_chat_id", e.target.value)
                }
                placeholder="e.g., 900445566"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white font-mono"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Caregiver Phone
              </span>
              <input
                type="tel"
                inputMode="tel"
                value={form.caregiver_phone}
                onChange={(e) => updateField("caregiver_phone", e.target.value)}
                placeholder="e.g., +91 98100 44566"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white font-mono"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Backup Caregiver Name{" "}
                <span className="text-sm font-normal text-slate-600">(L4 fallback)</span>
              </span>
              <input
                type="text"
                value={form.backup_caregiver_name}
                onChange={(e) => updateField("backup_caregiver_name", e.target.value)}
                placeholder="Optional family member"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white"
              />
            </label>

            <label className="block">
              <span className="block font-bold text-slate-900 mb-1">
                Backup Caregiver Phone
              </span>
              <input
                type="tel"
                inputMode="tel"
                value={form.backup_caregiver_phone}
                onChange={(e) => updateField("backup_caregiver_phone", e.target.value)}
                placeholder="Optional phone"
                className="w-full rounded-xl border-2 border-stone-300 px-4 py-3 text-lg text-slate-900 bg-white font-mono"
              />
            </label>
          </div>
        </div>

        <div>
          <h2 className="text-xl font-extrabold text-care-navy border-b-2 border-stone-200 pb-2 mb-4">
            3. Daily Meal Routine (For Before/After Food Scheduling)
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { key: "breakfast_time", label: "Breakfast" },
              { key: "lunch_time", label: "Lunch" },
              { key: "dinner_time", label: "Dinner" },
              { key: "bedtime", label: "Bedtime" },
            ].map((slot) => (
              <label key={slot.key} className="block">
                <span className="block font-bold text-slate-900 mb-1 text-sm">
                  {slot.label}
                </span>
                <input
                  type="time"
                  value={form[slot.key]}
                  onChange={(e) => updateField(slot.key, e.target.value)}
                  className="w-full rounded-xl border-2 border-stone-300 px-3 py-2.5 text-base font-mono bg-white"
                />
              </label>
            ))}
          </div>
        </div>

        <div className="pt-2 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2.5 w-full sm:w-auto">
            <button
              type="submit"
              disabled={submitting || seeding}
              className="w-full sm:w-auto px-8 py-4 rounded-2xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white font-extrabold text-lg shadow-tactile min-h-[54px]"
            >
              {submitting
                ? "Saving..."
                : editingId
                ? `Update Patient #${editingId}`
                : "Save Patient & Caregiver"}
            </button>

            {editingId && (
              <button
                type="button"
                onClick={() => {
                  setEditingId(null);
                  setForm(INITIAL_FORM);
                  showToast("Cancelled edit");
                }}
                className="px-5 py-3 rounded-2xl border-2 border-stone-300 bg-white hover:bg-stone-100 font-bold text-slate-800"
              >
                Cancel Edit
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setShowTelegram((v) => !v)}
            className="px-4 py-3 rounded-2xl border-2 border-stone-300 bg-care-canvas hover:bg-stone-100 text-sm font-bold text-care-navy"
          >
            {showTelegram ? "Hide Telegram Bot Settings" : "Configure Telegram Alerts"}
          </button>
        </div>
      </form>

      {showTelegram && (
        <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 sm:p-6 shadow-card space-y-4">
          <div className="space-y-1.5">
            <h2 className="text-xl font-extrabold text-care-navy">
              Telegram phone alerts
            </h2>
            <ol className="text-sm text-slate-700 space-y-1 list-decimal list-inside">
              <li>
                In Telegram search <strong>@BotFather</strong> →{" "}
                <span className="font-mono font-bold">/newbot</span> (or{" "}
                <span className="font-mono font-bold">/revoke</span> for a new token of your old bot) → copy the{" "}
                <strong>token</strong>.
              </li>
              <li>
                Open your bot, press <strong>Start</strong> and send any message.
              </li>
              <li>
                Paste the token below → <strong>Save</strong> →{" "}
                <strong>Detect my chat ID</strong> → <strong>Send test</strong>.
              </li>
            </ol>
          </div>

          <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 text-sm font-medium">
            The token is a password for your bot. It is saved only in a file on your computer. Never paste it into a chat.
          </div>

          {tgMsg && (
            <p className="p-3 rounded-xl bg-care-sky border border-teal-400 text-care-navy font-semibold text-sm">
              {tgMsg}
            </p>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="block font-bold text-slate-900 mb-1 text-sm">
                Bot token{" "}
                {tgStatus.has_token && (
                  <span className="font-normal text-slate-500">
                    (saved {tgStatus.token_hint})
                  </span>
                )}
              </span>
              <input
                type="password"
                value={tgToken}
                onChange={(e) => setTgToken(e.target.value)}
                placeholder="paste new token here"
                className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base font-mono bg-white"
              />
            </label>
            <label className="block">
              <span className="block font-bold text-slate-900 mb-1 text-sm">
                Chat ID
              </span>
              <input
                type="text"
                value={tgChatId}
                onChange={(e) => setTgChatId(e.target.value)}
                placeholder="e.g., 1636959340"
                className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base font-mono bg-white"
              />
            </label>
          </div>

          <div className="flex flex-wrap gap-2.5">
            <button
              type="button"
              disabled={tgBusy}
              onClick={async () => {
                setTgBusy(true);
                setTgMsg("");
                try {
                  const res = await saveTelegramSettings({
                    token: tgToken.trim() || undefined,
                    chat_id: tgChatId.trim(),
                  });
                  setTgStatus({ has_token: res.has_token, token_hint: res.token_hint });
                  setTgMsg("Saved Telegram settings locally.");
                } catch (err) {
                  setTgMsg(err.message || "Could not save Telegram settings.");
                } finally {
                  setTgBusy(false);
                }
              }}
              className="px-5 py-2.5 rounded-full bg-care-navy hover:bg-slate-800 text-white font-bold text-sm"
            >
              Save
            </button>
            <button
              type="button"
              disabled={tgBusy}
              onClick={async () => {
                setTgBusy(true);
                setTgMsg("");
                try {
                  const res = await detectTelegramChat(tgToken.trim());
                  setTgChatId(res.chat_id || "");
                  setTgMsg(`Detected chat ID ${res.chat_id} (${res.name || "User"}).`);
                } catch (err) {
                  setTgMsg(err.message || "Could not detect chat ID.");
                } finally {
                  setTgBusy(false);
                }
              }}
              className="px-5 py-2.5 rounded-full border-2 border-stone-300 bg-white hover:bg-stone-100 text-slate-900 font-bold text-sm"
            >
              Detect my chat ID
            </button>
            <button
              type="button"
              disabled={tgBusy}
              onClick={async () => {
                setTgBusy(true);
                setTgMsg("");
                try {
                  await testTelegramMessage({
                    token: tgToken.trim() || undefined,
                    chat_id: tgChatId.trim() || undefined,
                  });
                  setTgMsg("Test Telegram alert sent!");
                } catch (err) {
                  setTgMsg(err.message || "Test send failed.");
                } finally {
                  setTgBusy(false);
                }
              }}
              className="px-5 py-2.5 rounded-full border-2 border-stone-300 bg-white hover:bg-stone-100 text-slate-900 font-bold text-sm"
            >
              Send test message
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
