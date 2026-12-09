import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import {
  checkDuplicateSalts,
  confirmPrescription,
  getLlmSettings,
  saveLlmSettings,
  seedDemo,
  uploadPrescription,
} from "../api";
import { useI18n } from "../i18n";
import { DEMO_PATIENT_PROFILE } from "../mock";
import { saveMedicineMetadata } from "../storage";

const FOOD_OPTIONS = [
  { value: "before_food", label: "Before Food" },
  { value: "after_food", label: "After Food" },
  { value: "with_food", label: "With Food" },
  { value: "any", label: "Any Time" },
];

const QUICK_TIMES = ["07:00", "08:00", "09:00", "13:00", "20:00", "21:30"];

const EMPTY_MEDICINE = {
  name: "",
  strength: "",
  dose_per_intake: "1 tablet",
  frequency_per_day: 1,
  timesText: "09:00",
  food_timing: "after_food",
  pill_note: "",
  duration_days: 30,
  quantity_total: 30,
  confidence: 1.0,
};

function parseTimesList(timesText) {
  return String(timesText || "")
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
}

function hasInvalidTime(timesText) {
  const list = parseTimesList(timesText);
  if (list.length === 0) return true;
  return list.some((t) => !/^([01]\d|2[0-3]):[0-5]\d$/.test(t));
}

function toEditableRow(med) {
  return {
    name: med.name || "",
    strength: med.strength || "",
    dose_per_intake: med.dose_per_intake || "1 tablet",
    frequency_per_day: Number(med.frequency_per_day) || 1,
    timesText: Array.isArray(med.times) ? med.times.join(", ") : "09:00",
    food_timing: med.food_timing || "any",
    pill_note: med.pill_note || "",
    duration_days: Number(med.duration_days) || 30,
    quantity_total: Number(med.quantity_total) || 30,
    confidence: typeof med.confidence === "number" ? med.confidence : 0.9,
  };
}

function toContractMedicine(row) {
  const times = parseTimesList(row.timesText);
  const freq = times.length > 0 ? times.length : Math.max(1, Number(row.frequency_per_day) || 1);
  return {
    name: row.name.trim(),
    strength: row.strength.trim(),
    dose_per_intake: row.dose_per_intake.trim() || "1 dose",
    frequency_per_day: freq,
    times: times.length > 0 ? times : ["09:00"],
    food_timing: row.food_timing || "any",
    pill_note: (row.pill_note || "").trim(),
    duration_days: Math.max(1, Number(row.duration_days) || 1),
    quantity_total: Math.max(1, Number(row.quantity_total) || 1),
    confidence: Math.min(1, Math.max(0, Number(row.confidence) || 0)),
  };
}

export default function Upload({ patientId, onPatientSet }) {
  const { uiLang, t } = useI18n();
  const pageRef = useRef(null);
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [rows, setRows] = useState([]);
  const [duplicateWarnings, setDuplicateWarnings] = useState([]);
  const [extractionInfo, setExtractionInfo] = useState({ source: "", ocrText: "" });
  const [llmStatus, setLlmStatus] = useState({ configured: false, provider: "none", key_hint: "" });
  const [llmKeyInput, setLlmKeyInput] = useState("");
  const [showLlmSetup, setShowLlmSetup] = useState(false);
  const [savingKey, setSavingKey] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const [confirmResult, setConfirmResult] = useState(null);

  useEffect(() => {
    getLlmSettings()
      .then((s) => {
        if (s) setLlmStatus(s);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!file || !file.type?.startsWith("image/")) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    const names = rows.map((r) => r.name.trim()).filter(Boolean);
    if (names.length === 0) {
      setDuplicateWarnings([]);
      return undefined;
    }
    const timer = setTimeout(() => {
      checkDuplicateSalts(patientId, names)
        .then((res) => setDuplicateWarnings(Array.isArray(res?.duplicates) ? res.duplicates : []))
        .catch(() => setDuplicateWarnings([]));
    }, 250);
    return () => clearTimeout(timer);
  }, [rows, patientId]);

  async function ensurePatientId() {
    if (patientId) return patientId;
    const seeded = await seedDemo();
    onPatientSet?.({ ...DEMO_PATIENT_PROFILE, patient_id: seeded.patient_id });
    return seeded.patient_id;
  }

  function handleFilePicked(pickedFile) {
    setFile(pickedFile || null);
    setError("");
  }

  async function handleExtract(useSample = false) {
    setError("");
    setConfirmResult(null);

    if (!useSample && !file) {
      setError("Please select or photograph a prescription first.");
      return;
    }

    setExtracting(true);
    setExtractionInfo({ source: "", ocrText: "" });
    try {
      const activeId = await ensurePatientId();
      const targetFile =
        !useSample && file
          ? file
          : new File(
              [
                "Rx\n1. Tab Metformin 500 mg 1-0-1 after food 30 days\n2. Tab Amlodipine 5 mg OD 30 days\n3. Tab Atorvastatin 10 mg HS after food 15 days\n",
              ],
              "sample-prescription.txt",
              { type: "text/plain" }
            );
      const res = await uploadPrescription(targetFile, activeId);
      const list = Array.isArray(res?.medicines) ? res.medicines : [];
      const source = res?.extraction_source || "";
      const ocrText = res?.ocr_text || "";
      setExtractionInfo({ source, ocrText });
      if (list.length === 0) {
        setError(
          source === "local_ocr_unparsed"
            ? "OCR read text from the slip, but couldn't match medicine lines automatically (common for handwritten slips). Add rows manually below or set a Gemini/OpenAI Vision key above."
            : "No medicines could be detected. You can add rows manually below."
        );
      }
      setRows(list.map(toEditableRow));
    } catch (err) {
      setError(err.message || "Failed to extract prescription.");
    } finally {
      setExtracting(false);
    }
  }

  function updateRow(index, field, value) {
    setRows((prev) =>
      prev.map((row, idx) => {
        if (idx !== index) return row;
        const updated = { ...row, [field]: value };
        if (field === "timesText") {
          const count = parseTimesList(value).length;
          if (count > 0) updated.frequency_per_day = count;
        }
        return updated;
      })
    );
  }

  function toggleQuickTime(index, slot) {
    setRows((prev) =>
      prev.map((row, idx) => {
        if (idx !== index) return row;
        const current = parseTimesList(row.timesText);
        const exists = current.includes(slot);
        const next = exists
          ? current.filter((t) => t !== slot)
          : [...current, slot].sort();
        const finalList = next.length > 0 ? next : [slot];
        return {
          ...row,
          timesText: finalList.join(", "),
          frequency_per_day: finalList.length,
        };
      })
    );
  }

  function stepNumber(index, field, delta) {
    setRows((prev) =>
      prev.map((row, idx) =>
        idx === index
          ? { ...row, [field]: Math.max(1, (Number(row[field]) || 1) + delta) }
          : row
      )
    );
  }

  function removeRow(index) {
    setRows((prev) => prev.filter((_, idx) => idx !== index));
  }

  function addRow() {
    setRows((prev) => [...prev, { ...EMPTY_MEDICINE }]);
  }

  async function handleConfirm() {
    setError("");
    setConfirmResult(null);

    if (rows.length === 0) {
      setError("Add at least one medicine before confirming.");
      return;
    }

    const missingName = rows.find((r) => !r.name.trim());
    if (missingName) {
      setError("Every medicine row must have a Medicine Name.");
      return;
    }

    const badTime = rows.find((r) => hasInvalidTime(r.timesText));
    if (badTime) {
      setError(
        `Please enter valid 24-hour HH:MM times (e.g., 08:00, 20:00) for ${badTime.name}.`
      );
      return;
    }

    setConfirming(true);
    try {
      const activeId = await ensurePatientId();
      const medicines = rows.map(toContractMedicine);
      const res = await confirmPrescription(activeId, medicines);
      saveMedicineMetadata(activeId, medicines);
      setConfirmResult(res.created_doses);
    } catch (err) {
      setError(err.message || "Failed to confirm prescription schedule.");
    } finally {
      setConfirming(false);
    }
  }

  const lowConfidenceCount = rows.filter((r) => Number(r.confidence) < 0.8).length;

  usePageMotion(pageRef, [uiLang, Boolean(previewUrl)]);
  useMicroInteractions(pageRef, [uiLang, rows.length]);

  return (
    <section ref={pageRef} className="space-y-6">
      <div>
        <h1 data-gsap="hero-title" key={`upload-${uiLang}`} className="text-2xl sm:text-3xl font-extrabold text-care-navy tracking-tight">
          {t("upload_title")}
        </h1>
        <p data-gsap="hero-sub" className="text-slate-700 mt-1">
          Caregiver step: snap or upload the prescription, check yellow low-confidence items, and confirm reminders.
        </p>
      </div>

      {!patientId && (
        <div className="p-4 rounded-2xl bg-amber-100 border-2 border-amber-500 text-amber-950 font-semibold flex flex-wrap items-center justify-between gap-2">
          <span>
            No active patient selected yet. Extracting will auto-load Demo Patient #1, or you can register one in Setup.
          </span>
          <Link to="/setup" className="underline font-bold">
            Go to Setup →
          </Link>
        </div>
      )}

      <div className="bg-white border-2 border-stone-300 rounded-3xl p-5 sm:p-6 shadow-card space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-end">
          <label className="block">
            <span className="block font-bold text-slate-900 mb-2">
              Choose Prescription File (Image or PDF)
            </span>
            <input
              type="file"
              accept="image/*,.pdf"
              onChange={(e) => handleFilePicked(e.target.files?.[0])}
              className="block w-full text-base text-slate-900 file:mr-3 file:py-3 file:px-4 file:rounded-xl file:border-0 file:font-bold file:bg-care-sky file:text-care-navy hover:file:bg-teal-100 border-2 border-dashed border-slate-400 rounded-xl p-2"
            />
          </label>

          <div className="flex flex-wrap gap-3">
            <label className="px-4 py-3.5 rounded-xl bg-slate-100 hover:bg-slate-200 border-2 border-slate-400 text-slate-900 font-bold text-base cursor-pointer min-h-[52px] inline-flex items-center">
              Take Photo
              <input
                type="file"
                accept="image/*"
                capture="environment"
                className="sr-only"
                onChange={(e) => handleFilePicked(e.target.files?.[0])}
              />
            </label>

            <button
              type="button"
              onClick={() => handleExtract(false)}
              disabled={extracting}
              data-gsap="magnetic"
              data-cursor="SCAN"
              className="px-6 py-3.5 rounded-xl bg-care-navy hover:bg-slate-800 disabled:opacity-60 text-white font-bold text-lg min-h-[52px]"
            >
              {extracting ? "Extracting..." : "Extract Medicines"}
            </button>

            <button
              type="button"
              onClick={() => handleExtract(true)}
              disabled={extracting}
              data-gsap="magnetic"
              className="px-4 py-3.5 rounded-xl bg-white border-2 border-care-teal text-care-teal hover:bg-care-sky disabled:opacity-60 font-bold text-base min-h-[52px]"
            >
              Try Sample Rx
            </button>
          </div>
        </div>

        {file && (
          <p className="text-sm text-slate-700">
            Selected file: <strong>{file.name}</strong>
          </p>
        )}

        {previewUrl && (
          <div className="border-2 border-slate-200 rounded-xl p-3 bg-slate-50">
            <p className="text-xs font-bold uppercase text-slate-600 mb-2">
              Uploaded Prescription Photo (Compare while reviewing)
            </p>
            <div
              data-gsap="image-reveal"
              data-cursor="VIEW"
              className="overflow-hidden rounded-lg inline-block group border border-slate-300 bg-white"
            >
              <img
                src={previewUrl}
                alt="Uploaded prescription preview"
                className="max-h-64 object-contain transition-transform duration-500 ease-out group-hover:scale-[1.03]"
              />
            </div>
          </div>
        )}

        <div className="pt-2 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-semibold text-slate-700">
            OCR Engine:{" "}
            <strong className="text-care-navy">
              {llmStatus.configured
                ? `Live AI Vision (${llmStatus.provider.toUpperCase()} ${llmStatus.key_hint})`
                : "Local Windows OCR + Text Parser (set Gemini/OpenAI key for handwritten slips)"}
            </strong>
          </span>
          <button
            type="button"
            onClick={() => setShowLlmSetup((v) => !v)}
            className="font-extrabold text-care-teal underline"
          >
            {showLlmSetup ? "Hide AI Vision Key" : "Set AI Vision API Key"}
          </button>
        </div>

        {showLlmSetup && (
          <div className="p-3.5 rounded-xl bg-care-sky/60 border border-teal-400 space-y-2">
            <p className="text-xs font-bold text-care-navy">
              Paste a Google Gemini (`AIza...`) or OpenAI (`sk-...`) API key for handwritten prescription vision extraction:
            </p>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="password"
                value={llmKeyInput}
                onChange={(e) => setLlmKeyInput(e.target.value)}
                placeholder="AIza... or sk-..."
                className="flex-1 rounded-xl border-2 border-slate-300 px-3 py-2 text-sm bg-white font-mono"
              />
              <button
                type="button"
                disabled={savingKey || !llmKeyInput.trim()}
                onClick={async () => {
                  setSavingKey(true);
                  setError("");
                  try {
                    const saved = await saveLlmSettings(llmKeyInput.trim());
                    setLlmStatus(saved);
                    setLlmKeyInput("");
                    setShowLlmSetup(false);
                    if (file) {
                      await handleExtract(false);
                    }
                  } catch (err) {
                    setError(err.message || "Could not save AI Vision key.");
                  } finally {
                    setSavingKey(false);
                  }
                }}
                className="px-4 py-2 rounded-xl bg-care-teal text-white font-extrabold text-xs"
              >
                {savingKey ? "Saving..." : file ? "Save & Re-Extract Slip" : "Save API Key"}
              </button>
            </div>
          </div>
        )}
      </div>

      {extractionInfo.source && (
        <div
          className={`p-3.5 rounded-xl border-2 text-sm space-y-1.5 ${
            extractionInfo.source === "llm_vision"
              ? "bg-emerald-50 border-emerald-400 text-emerald-950"
              : extractionInfo.source === "local_ocr" || extractionInfo.source === "text_parser"
              ? "bg-care-sky border-care-teal text-care-navy"
              : "bg-amber-50 border-amber-400 text-amber-950"
          }`}
        >
          <p className="font-bold">
            {extractionInfo.source === "llm_vision" && "Extracted using Live AI Vision."}
            {extractionInfo.source === "local_ocr" &&
              "Extracted from your image using Local Windows OCR. Verify names/times below."}
            {extractionInfo.source === "text_parser" &&
              "Parsed medicines directly from the uploaded prescription text."}
            {extractionInfo.source === "local_ocr_unparsed" &&
              "Local OCR ran on your image, but handwritten/unclear lines could not be parsed automatically."}
            {extractionInfo.source === "mock" &&
              "Showing sample demo medicines because no AI Vision API key is set and no readable printed text was detected."}
          </p>
          {extractionInfo.ocrText && (
            <details className="text-xs">
              <summary className="cursor-pointer font-extrabold underline">
                View raw OCR text read from slip
              </summary>
              <pre className="mt-1.5 p-2 rounded-lg bg-white/80 border border-stone-300 whitespace-pre-wrap font-mono text-slate-900">
                {extractionInfo.ocrText}
              </pre>
            </details>
          )}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-rose-100 border-2 border-rose-500 text-rose-950 font-semibold"
        >
          {error}
        </div>
      )}

      {confirmResult !== null && (
        <div
          role="status"
          className="p-4 rounded-xl bg-emerald-100 border-2 border-emerald-500 text-emerald-950 flex flex-wrap items-center justify-between gap-3"
        >
          <p className="font-bold text-lg">
            Schedule confirmed! Created {confirmResult} reminders for the patient&apos;s keypad phone.
          </p>
          <Link
            to="/today"
            className="px-5 py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold"
          >
            View Today&apos;s Doses →
          </Link>
        </div>
      )}

      {rows.length > 0 && (
        <div className="bg-white border-2 border-slate-300 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-xl font-extrabold text-slate-900">
                Extracted Medicines ({rows.length})
              </h2>
              {lowConfidenceCount > 0 && (
                <p className="text-sm font-bold text-amber-900 mt-0.5">
                  {lowConfidenceCount} item(s) highlighted in yellow have lower confidence (&lt; 80%) — please verify before confirming.
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={addRow}
              className="px-4 py-2.5 rounded-xl border-2 border-slate-400 hover:bg-slate-100 font-bold text-slate-900"
            >
              + Add Medicine
            </button>
          </div>

          {duplicateWarnings.length > 0 && (
            <div
              role="alert"
              className="p-4 rounded-xl bg-amber-100 border-2 border-amber-500 text-amber-950 space-y-1"
            >
              <p className="font-extrabold text-sm uppercase tracking-wider">
                Duplicate Active Ingredient Check
              </p>
              {duplicateWarnings.map((w, idx) => (
                <p key={idx} className="text-sm font-semibold">
                  • {w.message}
                </p>
              ))}
            </div>
          )}

          {/* Mobile Stacked Card Editor */}
          <div className="md:hidden space-y-4">
            {rows.map((row, idx) => {
              const pct = Math.round(Number(row.confidence) * 100);
              const isLow = Number(row.confidence) < 0.8;
              const selectedTimes = parseTimesList(row.timesText);
              const invalidTime = hasInvalidTime(row.timesText);

              return (
                <div
                  key={`mobile-${idx}`}
                  className={`rounded-2xl border-2 p-4 space-y-3 ${
                    isLow
                      ? "bg-amber-50 border-amber-500"
                      : "bg-slate-50 border-slate-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`inline-block px-3 py-1 rounded-full text-sm font-bold border ${
                        isLow
                          ? "bg-amber-200 text-amber-950 border-amber-500"
                          : "bg-emerald-100 text-emerald-950 border-emerald-400"
                      }`}
                    >
                      {isLow ? `Check ${pct}%` : `Confidence ${pct}%`}
                    </span>
                    <button
                      type="button"
                      onClick={() => removeRow(idx)}
                      className="px-3 py-1.5 rounded-lg text-sm font-bold text-rose-800 bg-rose-100 border border-rose-300"
                    >
                      Remove
                    </button>
                  </div>

                  <div className="grid grid-cols-1 gap-3">
                    <label className="block">
                      <span className="text-sm font-bold text-slate-800">
                        Medicine Name
                      </span>
                      <input
                        type="text"
                        value={row.name}
                        onChange={(e) => updateRow(idx, "name", e.target.value)}
                        className="mt-1 w-full rounded-xl border-2 border-slate-300 px-3 py-2.5 text-lg font-bold bg-white"
                      />
                    </label>

                    <div className="grid grid-cols-2 gap-3">
                      <label className="block">
                        <span className="text-sm font-bold text-slate-800">
                          Strength
                        </span>
                        <input
                          type="text"
                          value={row.strength}
                          onChange={(e) =>
                            updateRow(idx, "strength", e.target.value)
                          }
                          className="mt-1 w-full rounded-xl border-2 border-slate-300 px-3 py-2.5 text-base bg-white"
                        />
                      </label>
                      <label className="block">
                        <span className="text-sm font-bold text-slate-800">
                          Dose
                        </span>
                        <input
                          type="text"
                          value={row.dose_per_intake}
                          onChange={(e) =>
                            updateRow(idx, "dose_per_intake", e.target.value)
                          }
                          className="mt-1 w-full rounded-xl border-2 border-slate-300 px-3 py-2.5 text-base bg-white"
                        />
                      </label>
                    </div>

                    <div>
                      <span className="text-sm font-bold text-slate-800 block mb-1.5">
                        Reminder Times (Tap presets or edit HH:MM)
                      </span>
                      <div className="flex flex-wrap gap-1.5 mb-2">
                        {QUICK_TIMES.map((slot) => {
                          const active = selectedTimes.includes(slot);
                          return (
                            <button
                              key={slot}
                              type="button"
                              onClick={() => toggleQuickTime(idx, slot)}
                              className={`px-3 py-1.5 rounded-lg text-sm font-bold border-2 ${
                                active
                                  ? "bg-care-navy text-white border-care-navy"
                                  : "bg-white text-slate-800 border-slate-300"
                              }`}
                            >
                              {slot}
                            </button>
                          );
                        })}
                      </div>
                      <input
                        type="text"
                        value={row.timesText}
                        onChange={(e) =>
                          updateRow(idx, "timesText", e.target.value)
                        }
                        placeholder="08:00, 20:00"
                        className={`w-full rounded-xl border-2 px-3 py-2.5 text-base bg-white ${
                          invalidTime ? "border-rose-500" : "border-slate-300"
                        }`}
                      />
                    </div>

                    <div>
                      <span className="text-sm font-bold text-slate-800 block mb-1.5">
                        Food Timing
                      </span>
                      <div className="grid grid-cols-2 gap-2">
                        {FOOD_OPTIONS.map((opt) => (
                          <button
                            key={opt.value}
                            type="button"
                            onClick={() =>
                              updateRow(idx, "food_timing", opt.value)
                            }
                            className={`py-2.5 px-3 rounded-xl text-sm font-bold border-2 ${
                              row.food_timing === opt.value
                                ? "bg-care-teal text-white border-care-teal"
                                : "bg-white text-slate-900 border-slate-300"
                            }`}
                          >
                            {opt.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <span className="text-sm font-bold text-slate-800 block mb-1">
                          Days
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => stepNumber(idx, "duration_days", -1)}
                            className="h-11 w-11 rounded-xl border-2 border-slate-400 bg-white font-extrabold text-xl"
                          >
                            −
                          </button>
                          <input
                            type="number"
                            inputMode="numeric"
                            min="1"
                            value={row.duration_days}
                            onChange={(e) =>
                              updateRow(idx, "duration_days", e.target.value)
                            }
                            className="w-full text-center rounded-xl border-2 border-slate-300 py-2 text-base font-bold bg-white"
                          />
                          <button
                            type="button"
                            onClick={() => stepNumber(idx, "duration_days", 1)}
                            className="h-11 w-11 rounded-xl border-2 border-slate-400 bg-white font-extrabold text-xl"
                          >
                            +
                          </button>
                        </div>
                      </div>

                      <div>
                        <span className="text-sm font-bold text-slate-800 block mb-1">
                          Total Qty
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() =>
                              stepNumber(idx, "quantity_total", -1)
                            }
                            className="h-11 w-11 rounded-xl border-2 border-slate-400 bg-white font-extrabold text-xl"
                          >
                            −
                          </button>
                          <input
                            type="number"
                            inputMode="numeric"
                            min="1"
                            value={row.quantity_total}
                            onChange={(e) =>
                              updateRow(idx, "quantity_total", e.target.value)
                            }
                            className="w-full text-center rounded-xl border-2 border-slate-300 py-2 text-base font-bold bg-white"
                          />
                          <button
                            type="button"
                            onClick={() => stepNumber(idx, "quantity_total", 1)}
                            className="h-11 w-11 rounded-xl border-2 border-slate-400 bg-white font-extrabold text-xl"
                          >
                            +
                          </button>
                        </div>
                      </div>
                    </div>

                    <label className="block">
                      <span className="text-sm font-bold text-slate-800">
                        Pill Appearance Note (optional for elderly patient)
                      </span>
                      <input
                        type="text"
                        value={row.pill_note || ""}
                        onChange={(e) =>
                          updateRow(idx, "pill_note", e.target.value)
                        }
                        placeholder="e.g., Small white round tablet"
                        className="mt-1 w-full rounded-xl border-2 border-slate-300 px-3 py-2 text-sm bg-white"
                      />
                    </label>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Desktop Editable Table */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[820px]">
              <thead>
                <tr className="border-b-2 border-slate-300 text-sm uppercase text-slate-700">
                  <th className="py-2.5 pr-3">Medicine</th>
                  <th className="py-2.5 pr-3">Strength</th>
                  <th className="py-2.5 pr-3">Dose</th>
                  <th className="py-2.5 pr-3">Times (HH:MM)</th>
                  <th className="py-2.5 pr-3">Food</th>
                  <th className="py-2.5 pr-3">Pill Note</th>
                  <th className="py-2.5 pr-3">Days</th>
                  <th className="py-2.5 pr-3">Total Qty</th>
                  <th className="py-2.5 pr-3">Confidence</th>
                  <th className="py-2.5">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rows.map((row, idx) => {
                  const pct = Math.round(Number(row.confidence) * 100);
                  const isLow = Number(row.confidence) < 0.8;
                  const invalidTime = hasInvalidTime(row.timesText);
                  return (
                    <tr
                      key={`desktop-${idx}`}
                      className={
                        isLow
                          ? "bg-amber-50 border-l-4 border-amber-500"
                          : "bg-white"
                      }
                    >
                      <td className="py-3 pr-2">
                        <input
                          type="text"
                          aria-label="Medicine name"
                          value={row.name}
                          onChange={(e) =>
                            updateRow(idx, "name", e.target.value)
                          }
                          className="w-36 rounded-lg border-2 border-slate-300 px-2.5 py-2 text-base font-semibold bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="text"
                          aria-label="Strength"
                          value={row.strength}
                          onChange={(e) =>
                            updateRow(idx, "strength", e.target.value)
                          }
                          className="w-24 rounded-lg border-2 border-slate-300 px-2.5 py-2 text-base bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="text"
                          aria-label="Dose per intake"
                          value={row.dose_per_intake}
                          onChange={(e) =>
                            updateRow(idx, "dose_per_intake", e.target.value)
                          }
                          className="w-28 rounded-lg border-2 border-slate-300 px-2.5 py-2 text-base bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="text"
                          aria-label="Times"
                          value={row.timesText}
                          onChange={(e) =>
                            updateRow(idx, "timesText", e.target.value)
                          }
                          placeholder="08:00, 20:00"
                          className={`w-32 rounded-lg border-2 px-2.5 py-2 text-base bg-white ${
                            invalidTime ? "border-rose-500" : "border-slate-300"
                          }`}
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <select
                          aria-label="Food timing"
                          value={row.food_timing}
                          onChange={(e) =>
                            updateRow(idx, "food_timing", e.target.value)
                          }
                          className="rounded-lg border-2 border-slate-300 px-2.5 py-2 text-base bg-white"
                        >
                          {FOOD_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="text"
                          aria-label="Pill appearance note"
                          value={row.pill_note || ""}
                          onChange={(e) =>
                            updateRow(idx, "pill_note", e.target.value)
                          }
                          placeholder="White tablet"
                          className="w-28 rounded-lg border-2 border-slate-300 px-2 py-2 text-sm bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="number"
                          inputMode="numeric"
                          min="1"
                          aria-label="Duration days"
                          value={row.duration_days}
                          onChange={(e) =>
                            updateRow(idx, "duration_days", e.target.value)
                          }
                          className="w-16 rounded-lg border-2 border-slate-300 px-2 py-2 text-base bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <input
                          type="number"
                          inputMode="numeric"
                          min="1"
                          aria-label="Total quantity"
                          value={row.quantity_total}
                          onChange={(e) =>
                            updateRow(idx, "quantity_total", e.target.value)
                          }
                          className="w-16 rounded-lg border-2 border-slate-300 px-2 py-2 text-base bg-white"
                        />
                      </td>
                      <td className="py-3 pr-2">
                        <span
                          className={`inline-block px-2.5 py-1 rounded-full text-sm font-bold border ${
                            isLow
                              ? "bg-amber-200 text-amber-950 border-amber-500"
                              : "bg-emerald-100 text-emerald-950 border-emerald-400"
                          }`}
                        >
                          {isLow ? `Check ${pct}%` : `${pct}%`}
                        </span>
                      </td>
                      <td className="py-3">
                        <button
                          type="button"
                          onClick={() => removeRow(idx)}
                          className="px-3 py-1.5 rounded-lg text-sm font-bold text-rose-800 bg-rose-100 hover:bg-rose-200 border border-rose-300"
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="pt-2 flex flex-wrap items-center justify-end gap-3">
            <button
              type="button"
              onClick={handleConfirm}
              disabled={confirming}
              className="w-full sm:w-auto px-8 py-4 rounded-xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white font-extrabold text-lg shadow-sm min-h-[54px]"
            >
              {confirming ? "Confirming..." : "Confirm & Schedule Doses"}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
