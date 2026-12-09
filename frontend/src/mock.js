const todayIsoDate = () => new Date().toISOString().slice(0, 10);

const minutesFromNowIso = (deltaMinutes) => {
  const dt = new Date(Date.now() + deltaMinutes * 60_000);
  return dt.toISOString();
};

const daysAgoIso = (days, hhmm = "08:00") => {
  const dt = new Date(Date.now() - days * 86_400_000);
  const [h, m] = hhmm.split(":").map(Number);
  dt.setHours(h || 8, m || 0, 0, 0);
  return dt.toISOString();
};

export const SAMPLE_EXTRACTED_MEDICINES = [
  {
    name: "Metformin",
    strength: "500 mg",
    dose_per_intake: "1 tablet",
    frequency_per_day: 2,
    times: ["08:00", "20:00"],
    food_timing: "after_food",
    duration_days: 30,
    quantity_total: 60,
    confidence: 0.96,
  },
  {
    name: "Amlodipine",
    strength: "5 mg",
    dose_per_intake: "1 tablet",
    frequency_per_day: 1,
    times: ["09:00"],
    food_timing: "any",
    duration_days: 30,
    quantity_total: 30,
    confidence: 0.91,
  },
  {
    name: "Atorvastatin",
    strength: "10 mg",
    dose_per_intake: "1 tablet",
    frequency_per_day: 1,
    times: ["21:30"],
    food_timing: "after_food",
    duration_days: 15,
    quantity_total: 15,
    confidence: 0.64,
  },
];

export const MOCK_GENERICS = {
  glycomet: {
    generic_name: "Metformin Hydrochloride 500 mg",
    salt: "Metformin HCl",
    approx_savings_percent: 68,
  },
  metformin: {
    generic_name: "Metformin Hydrochloride 500 mg",
    salt: "Metformin HCl",
    approx_savings_percent: 65,
  },
  stamlo: {
    generic_name: "Amlodipine Besylate 5 mg",
    salt: "Amlodipine",
    approx_savings_percent: 72,
  },
  amlodipine: {
    generic_name: "Amlodipine Besylate 5 mg",
    salt: "Amlodipine",
    approx_savings_percent: 70,
  },
  atorva: {
    generic_name: "Atorvastatin Calcium 10 mg",
    salt: "Atorvastatin",
    approx_savings_percent: 74,
  },
  atorvastatin: {
    generic_name: "Atorvastatin Calcium 10 mg",
    salt: "Atorvastatin",
    approx_savings_percent: 72,
  },
  crocin: {
    generic_name: "Paracetamol 500 mg",
    salt: "Acetaminophen / Paracetamol",
    approx_savings_percent: 58,
  },
  ecosprin: {
    generic_name: "Aspirin Gastro-Resistant 75 mg",
    salt: "Acetylsalicylic Acid",
    approx_savings_percent: 62,
  },
};

export const DEMO_PATIENT_PROFILE = {
  patient_id: 1,
  name: "Ramesh Sharma",
  phone: "+91 98100 11223",
  language: "hi",
  keypad_only: true,
  caregiver_name: "Priya Sharma",
  caregiver_phone: "+91 98100 44566",
};

function createInitialState() {
  return {
    nextPatientId: 101,
    nextDoseId: 200,
    demoSpeedFactor: 1,
    escalationStageByDose: {
      102: 1, // Amlodipine is currently at L1
    },
    patients: {
      1: {
        id: 1,
        name: "Ramesh Sharma",
        language: "hi",
        telegram_chat_id: "",
        phone: "+91 98100 11223",
        caregiver: {
          id: 1,
          patient_id: 1,
          name: "Priya Sharma",
          telegram_chat_id: "900445566",
          phone: "+91 98100 44566",
        },
      },
    },
    todayDosesByPatient: {
      1: [
        {
          id: 101,
          medicine_name: "Metformin 500 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: `${todayIsoDate()}T08:00:00`,
          status: "taken",
        },
        {
          id: 102,
          medicine_name: "Amlodipine 5 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: minutesFromNowIso(1),
          status: "sent",
        },
        {
          id: 103,
          medicine_name: "Atorvastatin 10 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: minutesFromNowIso(3),
          status: "pending",
        },
        {
          id: 104,
          medicine_name: "Metformin 500 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: `${todayIsoDate()}T07:30:00`,
          status: "missed",
        },
      ],
    },
    historyByPatient: {
      1: [
        {
          id: 91,
          medicine_name: "Metformin 500 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: daysAgoIso(1, "08:00"),
          status: "taken",
        },
        {
          id: 92,
          medicine_name: "Amlodipine 5 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: daysAgoIso(1, "09:00"),
          status: "taken",
        },
        {
          id: 93,
          medicine_name: "Atorvastatin 10 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: daysAgoIso(1, "21:30"),
          status: "skipped",
        },
        {
          id: 94,
          medicine_name: "Metformin 500 mg",
          dose_per_intake: "1 tablet",
          scheduled_at: daysAgoIso(2, "20:00"),
          status: "missed",
        },
      ],
    },
    alertsByPatient: {
      1: [
        {
          type: "missed_dose",
          message:
            "Missed morning Metformin 500 mg dose after L3 escalation. Caregiver notified.",
          created_at: minutesFromNowIso(-25),
        },
        {
          type: "refill",
          message:
            "Atorvastatin 10 mg is projected to run out in 3 days. Please arrange a refill.",
          created_at: minutesFromNowIso(-90),
        },
      ],
    },
    eventsByPatient: {
      1: [
        {
          timestamp: minutesFromNowIso(-1),
          type: "L0_REMINDER",
          details:
            "Agent sent Hindi voice/SMS reminder to keypad phone for Amlodipine 5 mg (dose #102).",
        },
        {
          timestamp: minutesFromNowIso(-5),
          type: "DOSE_TAKEN",
          details: "Patient confirmed Metformin 500 mg (dose #101) as taken.",
        },
        {
          timestamp: minutesFromNowIso(-25),
          type: "L3_CAREGIVER_ALERT",
          details:
            "Marked dose #104 missed and alerted caregiver Priya Sharma.",
        },
        {
          timestamp: minutesFromNowIso(-30),
          type: "L2_VOICE_NOTE",
          details: "Agent sent Hindi voice reminder for dose #104.",
        },
        {
          timestamp: minutesFromNowIso(-35),
          type: "L1_FOLLOWUP",
          details: "No keypad reply for dose #104; sent L1 follow-up.",
        },
        {
          timestamp: minutesFromNowIso(-45),
          type: "L0_REMINDER",
          details: "Sent initial reminder for Metformin 500 mg (dose #104).",
        },
      ],
    },
  };
}

let state = createInitialState();

export function resetMockState() {
  state = createInitialState();
}

export function advanceMockEscalation(patientId) {
  const pid = Number(patientId);
  const doses = state.todayDosesByPatient[pid] || [];
  const activeDose = doses.find(
    (d) => d.status === "sent" || d.status === "pending"
  );
  if (!activeDose) return false;

  const currentStage = state.escalationStageByDose[activeDose.id] ?? 0;
  const nextStage = currentStage + 1;
  state.escalationStageByDose[activeDose.id] = nextStage;
  state.eventsByPatient[pid] = state.eventsByPatient[pid] || [];
  state.alertsByPatient[pid] = state.alertsByPatient[pid] || [];

  const now = new Date().toISOString();

  if (nextStage === 1) {
    activeDose.status = "sent";
    state.eventsByPatient[pid].unshift({
      timestamp: now,
      type: "L0_REMINDER",
      details: `Agent called/messaged patient keypad phone for ${activeDose.medicine_name} (dose #${activeDose.id}).`,
    });
  } else if (nextStage === 2) {
    activeDose.status = "sent";
    state.eventsByPatient[pid].unshift({
      timestamp: now,
      type: "L1_FOLLOWUP",
      details: `No reply yet for ${activeDose.medicine_name} (dose #${activeDose.id}); agent sent L1 follow-up.`,
    });
  } else if (nextStage === 3) {
    activeDose.status = "sent";
    state.eventsByPatient[pid].unshift({
      timestamp: now,
      type: "L2_VOICE_NOTE",
      details: `Agent sent L2 repeat voice call reminder for ${activeDose.medicine_name} (dose #${activeDose.id}).`,
    });
  } else {
    activeDose.status = "missed";
    state.eventsByPatient[pid].unshift({
      timestamp: now,
      type: "L3_CAREGIVER_ALERT",
      details: `No keypad reply after L2 for ${activeDose.medicine_name} (dose #${activeDose.id}). Caregiver alerted!`,
    });
    state.alertsByPatient[pid].unshift({
      type: "missed_dose",
      message: `Missed ${activeDose.medicine_name} (${activeDose.dose_per_intake}) after L3 escalation. Please call patient.`,
      created_at: now,
    });
  }

  return true;
}

export const mockHandlers = {
  async health() {
    return { status: "ok" };
  },

  async createPatient(body) {
    const id = state.nextPatientId++;
    state.patients[id] = {
      id,
      name: body.name,
      language: body.language || "hi",
      telegram_chat_id: body.telegram_chat_id || "",
      phone: body.phone || "",
      caregiver: body.caregiver || {},
    };
    state.todayDosesByPatient[id] = [];
    state.historyByPatient[id] = [];
    state.alertsByPatient[id] = [];
    state.eventsByPatient[id] = [
      {
        timestamp: new Date().toISOString(),
        type: "PATIENT_CREATED",
        details: `Caregiver ${body.caregiver?.name || "N/A"} registered ${body.name} (${body.phone || "keypad phone"}).`,
      },
    ];
    return { patient_id: id };
  },

  async seedDemo() {
    resetMockState();
    return { patient_id: 1 };
  },

  async setDemoSpeed(factor) {
    state.demoSpeedFactor = Number(factor) || 1;
    return { ok: true };
  },

  async uploadPrescription() {
    return {
      medicines: SAMPLE_EXTRACTED_MEDICINES.map((m) => ({
        ...m,
        times: [...m.times],
      })),
    };
  },

  async confirmPrescription({ patient_id, medicines }) {
    const pid = Number(patient_id);
    if (!state.todayDosesByPatient[pid]) {
      state.todayDosesByPatient[pid] = [];
    }
    if (!state.eventsByPatient[pid]) {
      state.eventsByPatient[pid] = [];
    }

    let created = 0;
    const today = todayIsoDate();
    for (const med of medicines) {
      const times =
        Array.isArray(med.times) && med.times.length > 0 ? med.times : ["09:00"];
      for (const time of times) {
        const cleanTime = /^\d{2}:\d{2}$/.test(time) ? time : "09:00";
        state.todayDosesByPatient[pid].push({
          id: state.nextDoseId++,
          medicine_name: `${med.name}${med.strength ? ` ${med.strength}` : ""}`.trim(),
          dose_per_intake: med.dose_per_intake || "1 dose",
          scheduled_at: `${today}T${cleanTime}:00`,
          status: "pending",
        });
        created += 1;
      }
    }

    state.eventsByPatient[pid].unshift({
      timestamp: new Date().toISOString(),
      type: "PRESCRIPTION_CONFIRMED",
      details: `Caregiver confirmed ${medicines.length} medicines (${created} doses scheduled for today).`,
    });

    return { created_doses: created };
  },

  async getTodayDoses(patientId) {
    const pid = Number(patientId);
    const list = state.todayDosesByPatient[pid] || [];
    return list.map((d) => ({ ...d }));
  },

  async getDoseHistory(patientId) {
    const pid = Number(patientId);
    const todayList = state.todayDosesByPatient[pid] || [];
    const pastList = state.historyByPatient[pid] || [];
    return [...todayList, ...pastList].map((d) => ({ ...d }));
  },

  async respondToDose(doseId, body) {
    const id = Number(doseId);
    const nextStatus =
      body.status === "later"
        ? "pending"
        : body.status === "unwell"
        ? "skipped"
        : body.status || "taken";

    for (const pid of Object.keys(state.todayDosesByPatient)) {
      const found = state.todayDosesByPatient[pid].find((d) => d.id === id);
      if (found) {
        found.status = nextStatus;
        delete state.escalationStageByDose[id];
        state.eventsByPatient[pid] = state.eventsByPatient[pid] || [];
        state.alertsByPatient[pid] = state.alertsByPatient[pid] || [];

        const eventType =
          body.status === "unwell"
            ? "PATIENT_UNWELL"
            : body.status === "later"
            ? "DOSE_LATER"
            : `DOSE_${nextStatus.toUpperCase()}`;

        state.eventsByPatient[pid].unshift({
          timestamp: new Date().toISOString(),
          type: eventType,
          details: `Dose #${id} (${found.medicine_name}) updated to ${body.status}${
            body.raw_text ? ` — ${body.raw_text}` : "."
          }`,
        });

        if (body.status === "unwell") {
          state.alertsByPatient[pid].unshift({
            type: "missed_dose",
            message: `Patient reported feeling unwell for ${found.medicine_name}${
              body.raw_text ? ` (${body.raw_text})` : ""
            }. Please call patient.`,
            created_at: new Date().toISOString(),
          });
        }
        return { ok: true };
      }
    }

    return { ok: true };
  },

  async getAlerts(patientId) {
    const pid = Number(patientId);
    return (state.alertsByPatient[pid] || []).map((a) => ({ ...a }));
  },

  async getEvents(patientId) {
    const pid = Number(patientId);
    return (state.eventsByPatient[pid] || []).map((e) => ({ ...e }));
  },

  async findGeneric(brand) {
    const query = String(brand || "").trim().toLowerCase();
    if (!query) return null;

    if (MOCK_GENERICS[query]) {
      return { ...MOCK_GENERICS[query] };
    }

    const matchKey = Object.keys(MOCK_GENERICS).find(
      (k) => k.includes(query) || query.includes(k)
    );
    return matchKey ? { ...MOCK_GENERICS[matchKey] } : null;
  },

  async getPatients() {
    return Object.values(state.patients).map((p) => ({
      patient_id: p.id,
      name: p.name,
      language: p.language,
      phone: p.phone,
      keypad_only: !p.telegram_chat_id,
      caregiver_name: p.caregiver?.name || "",
      caregiver_phone: p.caregiver?.phone || "",
    }));
  },

  async getMedicines(patientId) {
    const pid = Number(patientId);
    const doses = state.todayDosesByPatient[pid] || [];
    const seen = new Map();
    let idx = 1;
    for (const d of doses) {
      if (!seen.has(d.medicine_name)) {
        seen.set(d.medicine_name, {
          id: idx++,
          patient_id: pid,
          name: d.medicine_name,
          strength: "",
          dose_per_intake: d.dose_per_intake,
          frequency_per_day: 1,
          times: ["09:00"],
          food_timing: d.food_timing || "any",
          pill_note: d.pill_note || "",
          quantity_total: d.medicine_name.includes("Atorvastatin") ? 3 : 30,
          days_left: d.medicine_name.includes("Atorvastatin") ? 3 : 30,
          refill_date: todayIsoDate(),
          rx_required: false,
        });
      }
    }
    return Array.from(seen.values());
  },

  async restockMedicine(medicineId, addQuantity = 30) {
    return { ok: true, medicine: { id: Number(medicineId), quantity_total: 30 + Number(addQuantity), days_left: 30 } };
  },

  async deleteMedicine() {
    return { ok: true };
  },

  async checkDuplicateSalts(_patientId, names = []) {
    const seen = new Map();
    const duplicates = [];
    for (const raw of names) {
      const clean = String(raw || "").trim();
      if (!clean) continue;
      const key = clean.split(/\s+/)[0].toLowerCase();
      const generic = MOCK_GENERICS[key];
      const salt = (generic?.salt || key).toLowerCase();
      if (seen.has(salt)) {
        duplicates.push({
          medicine: clean,
          conflicts_with: seen.get(salt),
          salt,
          source: "uploaded",
          message: `${clean} shares active salt '${salt}' with ${seen.get(salt)}. Please confirm with your doctor.`,
        });
      } else {
        seen.set(salt, clean);
      }
    }
    return { duplicates };
  },

  async getSosEvents() {
    return [];
  },

  async resolveSosEvent() {
    return { ok: true };
  },

  async triggerSos(patientId, note = "") {
    const pid = Number(patientId);
    const patient = state.patients[pid];
    const name = patient?.name || `Patient #${pid}`;
    const msg = `SOS EMERGENCY: ${name} requested immediate help.${note ? ` Note: ${note}` : ""}`;
    state.alertsByPatient[pid] = state.alertsByPatient[pid] || [];
    state.eventsByPatient[pid] = state.eventsByPatient[pid] || [];
    const now = new Date().toISOString();
    state.alertsByPatient[pid].unshift({ type: "sos", message: msg, created_at: now });
    state.eventsByPatient[pid].unshift({ timestamp: now, type: "SOS_EMERGENCY", details: msg });
    return { ok: true, id: Date.now(), message: msg, caregiver_phone: patient?.caregiver?.phone || "" };
  },

  async getLlmSettings() {
    return { configured: false, provider: "none", key_hint: "" };
  },

  async saveLlmSettings(apiKey = "") {
    const clean = String(apiKey).trim();
    return { ok: true, configured: Boolean(clean), provider: clean.startsWith("sk-") ? "openai" : "gemini", key_hint: clean ? "****" : "" };
  },

  async getTelegramSettings() {
    return { has_token: false, token_hint: "", chat_id: "" };
  },

  async saveTelegramSettings(payload = {}) {
    return { ok: true, has_token: Boolean(payload.token), token_hint: payload.token ? "****" : "", chat_id: payload.chat_id || "" };
  },

  async detectTelegramChat() {
    return { ok: true, chat_id: "900445566", name: "Demo Caregiver" };
  },

  async testTelegramMessage() {
    return { ok: true };
  },

  async loginUser(email = "caregiver@careloop.app") {
    return { token: "mock-token", user: { id: 1, name: "Caregiver", email, role: "caregiver" } };
  },

  async registerUser(name = "Caregiver", email = "caregiver@careloop.app") {
    return { token: "mock-token", user: { id: 1, name, email, role: "caregiver" } };
  },

  async loginDemoUser() {
    return { token: "mock-token", user: { id: 1, name: "Priya Sharma (Demo Caregiver)", email: "caregiver@careloop.app", role: "caregiver" } };
  },

  async orderMedicine(medicineId) {
    return { ok: true, medicine: { id: Number(medicineId), order_status: "ordered" } };
  },

  async notifyCaretakerMedicineRefill(medicineId) {
    return {
      ok: true,
      caregiver_name: "Priya Sharma",
      caregiver_phone: "+91 98100 44566",
      medicine_name: `Medicine #${medicineId}`,
      message: "Refill alert sent to caretaker!",
      delivered_via: ["caregiver_dashboard_alert"],
    };
  },

  async notifyCaretakerAllRefills(patientId) {
    return { ok: true, count: 1, patient_id: Number(patientId), alerts: [] };
  },

  async callPatientForDose(doseId) {
    return {
      ok: true,
      dose_id: Number(doseId),
      script: "Hello! Time to take your medicine. Press 1 if taken, 2 for later, 3 to skip, or 9 if unwell.",
      language: "hi",
      delivered_via: ["agent_voice_script"],
    };
  },

  async pollTelegramReplies() {
    return { ok: true, applied: [] };
  },

  async updatePatient(patientId, payload) {
    const pid = Number(patientId);
    if (state.patients[pid]) {
      state.patients[pid] = { ...state.patients[pid], ...payload, id: pid };
    }
    return { ok: true, patient: { patient_id: pid, ...payload } };
  },

  async deletePatient(patientId) {
    const pid = Number(patientId);
    delete state.patients[pid];
    delete state.todayDosesByPatient[pid];
    return { ok: true };
  },

  async getMobileAlerts() {
    return { provider: "simulated", alerts: [] };
  },

  async sendTestMobileAlert(patientId, recipientRole = "patient") {
    return {
      ok: true,
      alert: {
        id: Date.now(),
        patient_id: Number(patientId),
        recipient_role: recipientRole,
        phone_number: "+91 98100 11223",
        alert_type: "test",
        message: "Nivaaran test mobile alert!",
        provider: "simulated",
        status: "simulated",
      },
    };
  },

  async sendChatMessage(message = "") {
    return {
      reply: `Beep boop! About "${message}": remember, staring at the pill strip doesn't count as taking it—grab a glass of water! (Not a substitute for a doctor.)`,
      mode: "mock_comedy",
    };
  },
};
