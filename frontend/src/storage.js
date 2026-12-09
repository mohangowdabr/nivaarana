const PROFILE_KEY = "careloop_patient_profile";
const MED_META_KEY = "careloop_medicine_meta";
const FONT_SCALE_KEY = "careloop_font_scale";
const AUTH_KEY = "careloop_auth";

function safeStorage() {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
  } catch {
    // ignore storage access issues
  }
  return null;
}

export function getSavedPatientProfile() {
  const store = safeStorage();
  if (!store) return null;
  try {
    const raw = store.getItem(PROFILE_KEY);
    if (raw) return JSON.parse(raw);
    const legacyId = store.getItem("careloop_patient_id");
    if (legacyId) {
      return {
        patient_id: Number(legacyId),
        name: store.getItem("careloop_patient_name") || "",
        phone: "",
        language: "hi",
        keypad_only: true,
        caregiver_name: "",
        caregiver_phone: "",
      };
    }
  } catch {
    // ignore malformed JSON
  }
  return null;
}

export function savePatientProfile(profile) {
  const store = safeStorage();
  if (!store) return;
  if (!profile || !profile.patient_id) {
    store.removeItem(PROFILE_KEY);
    store.removeItem("careloop_patient_id");
    store.removeItem("careloop_patient_name");
    return;
  }
  store.setItem(PROFILE_KEY, JSON.stringify(profile));
  store.setItem("careloop_patient_id", String(profile.patient_id));
  store.setItem("careloop_patient_name", profile.name || "");
}

export function saveMedicineMetadata(patientId, medicines) {
  const store = safeStorage();
  if (!store || !patientId || !Array.isArray(medicines)) return;
  try {
    const existingRaw = store.getItem(MED_META_KEY);
    const existing = existingRaw ? JSON.parse(existingRaw) : {};
    const byPatient = existing[String(patientId)] || {};

    for (const med of medicines) {
      const fullName = `${med.name || ""} ${med.strength || ""}`.trim().toLowerCase();
      const shortName = String(med.name || "").trim().toLowerCase();
      if (fullName) byPatient[fullName] = med.food_timing || "any";
      if (shortName) byPatient[shortName] = med.food_timing || "any";
    }

    existing[String(patientId)] = byPatient;
    store.setItem(MED_META_KEY, JSON.stringify(existing));
  } catch {
    // ignore storage errors
  }
}

export function getFoodTimingForDose(patientId, medicineName) {
  const store = safeStorage();
  if (!store || !patientId || !medicineName) return null;
  try {
    const raw = store.getItem(MED_META_KEY);
    if (!raw) return null;
    const all = JSON.parse(raw);
    const map = all[String(patientId)] || {};
    const key = String(medicineName).trim().toLowerCase();
    if (map[key]) return map[key];
    const match = Object.keys(map).find((k) => key.startsWith(k) || k.startsWith(key));
    return match ? map[match] : null;
  } catch {
    return null;
  }
}

export function getSavedFontScale() {
  const store = safeStorage();
  if (!store) return "normal";
  return store.getItem(FONT_SCALE_KEY) || "normal";
}

export function saveFontScale(scale) {
  const store = safeStorage();
  if (!store) return;
  store.setItem(FONT_SCALE_KEY, scale);
}

export function getSavedAuth() {
  const store = safeStorage();
  if (!store) return null;
  try {
    const raw = store.getItem(AUTH_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveAuth(authData) {
  const store = safeStorage();
  if (!store) return;
  if (!authData || !authData.token) {
    store.removeItem(AUTH_KEY);
    return;
  }
  store.setItem(AUTH_KEY, JSON.stringify(authData));
}

export function clearAuth() {
  const store = safeStorage();
  if (!store) return;
  store.removeItem(AUTH_KEY);
}
