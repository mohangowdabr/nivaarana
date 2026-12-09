import { mockHandlers } from "./mock.js";

const ENV_API_URL =
  typeof import.meta !== "undefined" && import.meta.env
    ? import.meta.env.VITE_API_URL
    : undefined;

const SAME_ORIGIN_FALLBACK =
  typeof window !== "undefined" &&
  window.location?.origin &&
  window.location.port !== "5173"
    ? window.location.origin
    : "http://localhost:8000";

export const API_BASE_URL = (
  ENV_API_URL || SAME_ORIGIN_FALLBACK
).replace(/\/+$/, "");

// Default true if the backend is unreachable; updates dynamically via getHealth() or network fallback.
export let USE_MOCK = true;

const modeListeners = new Set();

export function subscribeApiMode(listener) {
  modeListeners.add(listener);
  return () => modeListeners.delete(listener);
}

export function setUseMock(nextValue) {
  const next = Boolean(nextValue);
  if (USE_MOCK !== next) {
    USE_MOCK = next;
    modeListeners.forEach((cb) => cb(USE_MOCK));
  }
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 6000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function requestOrMock(path, options, mockFn) {
  if (USE_MOCK) {
    return mockFn();
  }

  let response;
  try {
    response = await fetchWithTimeout(`${API_BASE_URL}${path}`, options);
  } catch {
    // Backend unreachable -> fall back to mock mode automatically
    setUseMock(true);
    return mockFn();
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errData = await response.json();
      if (errData?.detail) {
        detail =
          typeof errData.detail === "string"
            ? errData.detail
            : JSON.stringify(errData.detail);
      } else if (errData?.message) {
        detail = errData.message;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }

  if (response.status === 204) return null;
  return response.json();
}

// 1. GET /health
export async function getHealth() {
  try {
    const res = await fetchWithTimeout(`${API_BASE_URL}/health`, {}, 2500);
    if (!res.ok) {
      setUseMock(true);
      return { status: "mock", reachable: false };
    }
    const data = await res.json();
    setUseMock(false);
    return { ...data, reachable: true };
  } catch {
    setUseMock(true);
    return { status: "mock", reachable: false };
  }
}

// 2. POST /patients
export async function createPatient(payload) {
  return requestOrMock(
    "/patients",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.createPatient(payload)
  );
}

// 3. POST /prescriptions/upload
export async function uploadPrescription(file, patientId) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("patient_id", String(patientId));

  return requestOrMock(
    "/prescriptions/upload",
    {
      method: "POST",
      body: formData,
    },
    () => mockHandlers.uploadPrescription(file, patientId)
  );
}

// 4. POST /prescriptions/confirm
export async function confirmPrescription(patientId, medicines) {
  const payload = { patient_id: Number(patientId), medicines };
  return requestOrMock(
    "/prescriptions/confirm",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.confirmPrescription(payload)
  );
}

// 5. GET /doses/today?patient_id=
export async function getTodayDoses(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/doses/today?${qs}`, {}, () =>
    mockHandlers.getTodayDoses(patientId)
  );
}

// 6. GET /doses/history?patient_id=
export async function getDoseHistory(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/doses/history?${qs}`, {}, () =>
    mockHandlers.getDoseHistory(patientId)
  );
}

// 7. POST /doses/{id}/respond
export async function respondToDose(doseId, status, rawText) {
  const payload = rawText ? { status, raw_text: rawText } : { status };
  return requestOrMock(
    `/doses/${encodeURIComponent(doseId)}/respond`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.respondToDose(doseId, payload)
  );
}

// 8. GET /alerts?patient_id=
export async function getAlerts(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/alerts?${qs}`, {}, () =>
    mockHandlers.getAlerts(patientId)
  );
}

// 9. GET /events?patient_id=
export async function getEvents(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/events?${qs}`, {}, () =>
    mockHandlers.getEvents(patientId)
  );
}

// 10. GET /generic?brand=
export async function findGeneric(brand) {
  const qs = new URLSearchParams({ brand: String(brand || "").trim() }).toString();
  return requestOrMock(`/generic?${qs}`, {}, () =>
    mockHandlers.findGeneric(brand)
  );
}

// 11. POST /demo/seed
export async function seedDemo() {
  return requestOrMock(
    "/demo/seed",
    {
      method: "POST",
    },
    () => mockHandlers.seedDemo()
  );
}

// 12. POST /demo/speed
export async function setDemoSpeed(factor) {
  const payload = { factor: Number(factor) };
  return requestOrMock(
    "/demo/speed",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.setDemoSpeed(factor)
  );
}

// 13. GET /patients
export async function getPatients() {
  return requestOrMock("/patients", {}, () => mockHandlers.getPatients());
}

// 14. GET /medicines?patient_id=
export async function getMedicines(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/medicines?${qs}`, {}, () =>
    mockHandlers.getMedicines(patientId)
  );
}

// 15. POST /medicines/{id}/restock
export async function restockMedicine(medicineId, addQuantity = 30) {
  return requestOrMock(
    `/medicines/${encodeURIComponent(medicineId)}/restock`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ add_quantity: Number(addQuantity) || 30 }),
    },
    () => mockHandlers.restockMedicine(medicineId, addQuantity)
  );
}

// 16. DELETE /medicines/{id}
export async function deleteMedicine(medicineId) {
  return requestOrMock(
    `/medicines/${encodeURIComponent(medicineId)}`,
    { method: "DELETE" },
    () => mockHandlers.deleteMedicine(medicineId)
  );
}

// 17. POST /prescriptions/check-duplicates
export async function checkDuplicateSalts(patientId, names) {
  return requestOrMock(
    "/prescriptions/check-duplicates",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: patientId ? Number(patientId) : null, names }),
    },
    () => mockHandlers.checkDuplicateSalts(patientId, names)
  );
}

// 18. GET / POST / RESOLVE SOS
export async function getSosEvents(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/sos?${qs}`, {}, () => mockHandlers.getSosEvents(patientId));
}

export async function triggerSos(patientId, note = "") {
  return requestOrMock(
    "/sos",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: Number(patientId), note }),
    },
    () => mockHandlers.triggerSos(patientId, note)
  );
}

export async function resolveSosEvent(sosId) {
  return requestOrMock(
    `/sos/${encodeURIComponent(sosId)}/resolve`,
    { method: "POST" },
    () => mockHandlers.resolveSosEvent(sosId)
  );
}

// 20. LLM Vision API Key settings
export async function getLlmSettings() {
  return requestOrMock("/settings/llm", {}, () => mockHandlers.getLlmSettings());
}

export async function saveLlmSettings(apiKey) {
  return requestOrMock(
    "/settings/llm",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: String(apiKey || "").trim() }),
    },
    () => mockHandlers.saveLlmSettings(apiKey)
  );
}

// 21. Auth helpers
export async function loginUser(email, password) {
  return requestOrMock(
    "/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
    () => mockHandlers.loginUser(email, password)
  );
}

export async function registerUser(name, email, password) {
  return requestOrMock(
    "/auth/register",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password }),
    },
    () => mockHandlers.registerUser(name, email, password)
  );
}

export async function loginDemoUser() {
  return requestOrMock(
    "/auth/demo",
    { method: "POST" },
    () => mockHandlers.loginDemoUser()
  );
}

// 22. Medicine ordering, Agent call & Telegram reply sync, Funny Chatbot
export async function orderMedicine(medicineId) {
  return requestOrMock(
    `/medicines/${encodeURIComponent(medicineId)}/order`,
    { method: "POST" },
    () => mockHandlers.orderMedicine(medicineId)
  );
}

export async function notifyCaretakerMedicineRefill(medicineId) {
  return requestOrMock(
    `/medicines/${encodeURIComponent(medicineId)}/notify-caretaker`,
    { method: "POST" },
    () => mockHandlers.notifyCaretakerMedicineRefill(medicineId)
  );
}

export async function notifyCaretakerAllRefills(patientId) {
  return requestOrMock(
    "/refills/notify-caretaker",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: Number(patientId) }),
    },
    () => mockHandlers.notifyCaretakerAllRefills(patientId)
  );
}

export async function callPatientForDose(doseId) {
  return requestOrMock(
    `/doses/${encodeURIComponent(doseId)}/call-patient`,
    { method: "POST" },
    () => mockHandlers.callPatientForDose(doseId)
  );
}

export async function pollTelegramReplies(patientId = null) {
  const qs = patientId ? `?patient_id=${encodeURIComponent(patientId)}` : "";
  return requestOrMock(
    `/telegram/poll-replies${qs}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: patientId ? Number(patientId) : null }),
    },
    () => mockHandlers.pollTelegramReplies()
  );
}

export async function updatePatient(patientId, payload) {
  return requestOrMock(
    `/patients/${encodeURIComponent(patientId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.updatePatient(patientId, payload)
  );
}

export async function deletePatient(patientId) {
  return requestOrMock(
    `/patients/${encodeURIComponent(patientId)}`,
    { method: "DELETE" },
    () => mockHandlers.deletePatient(patientId)
  );
}

export async function getMobileAlerts(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return requestOrMock(`/mobile-alerts?${qs}`, {}, () =>
    mockHandlers.getMobileAlerts(patientId)
  );
}

export async function sendTestMobileAlert(patientId, recipientRole = "patient") {
  return requestOrMock(
    "/mobile-alerts/test",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id: Number(patientId), recipient_role: recipientRole }),
    },
    () => mockHandlers.sendTestMobileAlert(patientId, recipientRole)
  );
}

export async function sendChatMessage(message, patientId = null, history = []) {
  return requestOrMock(
    "/chat",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        patient_id: patientId ? Number(patientId) : null,
        history,
      }),
    },
    () => mockHandlers.sendChatMessage(message)
  );
}

// 19. Telegram settings helpers
export async function getTelegramSettings() {
  return requestOrMock("/settings/telegram", {}, () =>
    mockHandlers.getTelegramSettings()
  );
}

export async function saveTelegramSettings(payload) {
  return requestOrMock(
    "/settings/telegram",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.saveTelegramSettings(payload)
  );
}

export async function detectTelegramChat(token = "") {
  return requestOrMock(
    "/settings/telegram/detect",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    },
    () => mockHandlers.detectTelegramChat()
  );
}

export async function testTelegramMessage(payload = {}) {
  return requestOrMock(
    "/settings/telegram/test",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    () => mockHandlers.testTelegramMessage()
  );
}

export function getWeeklyReportUrl(patientId) {
  const qs = new URLSearchParams({ patient_id: String(patientId) }).toString();
  return `${API_BASE_URL}/report?${qs}`;
}
