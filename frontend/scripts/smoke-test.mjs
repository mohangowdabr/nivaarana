import assert from "node:assert/strict";
import {
  API_BASE_URL,
  confirmPrescription,
  createPatient,
  findGeneric,
  getAlerts,
  getDoseHistory,
  getEvents,
  getHealth,
  getTodayDoses,
  respondToDose,
  seedDemo,
  setDemoSpeed,
  setUseMock,
  uploadPrescription,
  USE_MOCK,
} from "../src/api.js";
import { advanceMockEscalation, resetMockState } from "../src/mock.js";
import {
  getFoodTimingForDose,
  getSavedPatientProfile,
  saveMedicineMetadata,
} from "../src/storage.js";

const VALID_FOOD_TIMINGS = new Set([
  "before_food",
  "after_food",
  "with_food",
  "any",
]);
const VALID_DOSE_STATUSES = new Set([
  "pending",
  "sent",
  "taken",
  "skipped",
  "missed",
]);

function assertMedicineShape(med) {
  assert.equal(typeof med.name, "string");
  assert.equal(typeof med.strength, "string");
  assert.equal(typeof med.dose_per_intake, "string");
  assert.equal(typeof med.frequency_per_day, "number");
  assert.ok(Array.isArray(med.times));
  assert.ok(VALID_FOOD_TIMINGS.has(med.food_timing));
  assert.equal(typeof med.duration_days, "number");
  assert.equal(typeof med.quantity_total, "number");
  assert.equal(typeof med.confidence, "number");
  assert.ok(med.confidence >= 0 && med.confidence <= 1);
}

async function run() {
  resetMockState();
  setUseMock(true);
  assert.equal(USE_MOCK, true);
  assert.equal(API_BASE_URL, "http://localhost:8000");

  // Storage helpers degrade gracefully in Node (no window/localStorage)
  assert.equal(getSavedPatientProfile(), null);
  saveMedicineMetadata(1, []);
  assert.equal(getFoodTimingForDose(1, "Metformin"), null);

  // 1. Health check in offline environment keeps USE_MOCK = true
  const health = await getHealth();
  assert.equal(typeof health.status, "string");
  setUseMock(true);

  // 2. Demo seed
  const seeded = await seedDemo();
  assert.equal(typeof seeded.patient_id, "number");

  // 3. Today doses & history shapes
  const todayDoses = await getTodayDoses(seeded.patient_id);
  assert.ok(todayDoses.length >= 1);
  for (const dose of todayDoses) {
    assert.equal(typeof dose.id, "number");
    assert.equal(typeof dose.medicine_name, "string");
    assert.equal(typeof dose.dose_per_intake, "string");
    assert.equal(typeof dose.scheduled_at, "string");
    assert.ok(VALID_DOSE_STATUSES.has(dose.status));
  }

  const history = await getDoseHistory(seeded.patient_id);
  assert.ok(history.length >= todayDoses.length);

  // 4. Respond to doses with taken, later, and unwell + raw_text
  const actionable = todayDoses.filter(
    (d) => d.status === "pending" || d.status === "sent"
  );
  assert.ok(actionable.length >= 2);

  const takenRes = await respondToDose(
    actionable[0].id,
    "taken",
    "Pressed 1 on patient keypad"
  );
  assert.deepEqual(takenRes, { ok: true });

  const laterRes = await respondToDose(
    actionable[1].id,
    "later",
    "Caregiver spoke on phone: will take shortly"
  );
  assert.deepEqual(laterRes, { ok: true });

  // Escalation simulation steps pending/sent dose through L0->L3
  const stepped = advanceMockEscalation(seeded.patient_id);
  assert.equal(stepped, true);

  const unwellRes = await respondToDose(
    actionable[1].id,
    "unwell",
    "Pressed 9 on patient keypad (Unwell)"
  );
  assert.deepEqual(unwellRes, { ok: true });

  const updatedToday = await getTodayDoses(seeded.patient_id);
  assert.equal(
    updatedToday.find((d) => d.id === actionable[0].id).status,
    "taken"
  );
  assert.equal(
    updatedToday.find((d) => d.id === actionable[1].id).status,
    "skipped"
  );

  // 5. Alerts and events shapes
  const alerts = await getAlerts(seeded.patient_id);
  assert.ok(alerts.length >= 1);
  for (const a of alerts) {
    assert.ok(a.type === "missed_dose" || a.type === "refill");
    assert.equal(typeof a.message, "string");
    assert.equal(typeof a.created_at, "string");
  }

  const events = await getEvents(seeded.patient_id);
  assert.ok(events.length >= 1);
  for (const e of events) {
    assert.equal(typeof e.timestamp, "string");
    assert.equal(typeof e.type, "string");
    assert.equal(typeof e.details, "string");
  }

  // 6. Create patient + upload prescription + confirm prescription
  const created = await createPatient({
    name: "Test Keypad Patient",
    language: "hi",
    telegram_chat_id: "",
    phone: "+91 98100 00001",
    caregiver: {
      name: "Test Caregiver",
      telegram_chat_id: "222",
      phone: "+91 98100 00002",
    },
  });
  assert.equal(typeof created.patient_id, "number");

  const fakeFile = new Blob(["rx"], { type: "text/plain" });
  const uploaded = await uploadPrescription(fakeFile, created.patient_id);
  assert.ok(Array.isArray(uploaded.medicines) && uploaded.medicines.length >= 1);
  uploaded.medicines.forEach(assertMedicineShape);

  const confirmed = await confirmPrescription(
    created.patient_id,
    uploaded.medicines
  );
  assert.ok(confirmed.created_doses >= uploaded.medicines.length);

  // 7. Generic lookup & demo speed
  const generic = await findGeneric("Glycomet");
  assert.ok(generic);
  assert.equal(typeof generic.generic_name, "string");
  assert.equal(typeof generic.salt, "string");
  assert.equal(typeof generic.approx_savings_percent, "number");

  const missingGeneric = await findGeneric("NonExistentBrandXYZ");
  assert.equal(missingGeneric, null);

  const speedRes = await setDemoSpeed(10);
  assert.deepEqual(speedRes, { ok: true });

  console.log("All CareLoop frontend contract & mock-mode smoke tests passed!");
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
