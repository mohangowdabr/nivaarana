"""Integration tests for CareLoop combined AI + Backend API.

Run:
    python -m unittest backend.test_backend -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

from backend.server import app


class TestCareLoopBackend(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._db_path = str(Path(self._tmpdir.name) / "test_careloop.db")
        self._env_patch = patch.dict(os.environ, {"CARELOOP_DB_PATH": self._db_path})
        self._env_patch.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_health_and_cors(self) -> None:
        res = self.client.get("/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn(body["ai_mode"], {"live", "mock"})
        self.assertEqual(res.headers.get("access-control-allow-origin"), "*")

    def test_demo_seed_and_dashboard_endpoints(self) -> None:
        seed_res = self.client.post("/demo/seed")
        self.assertEqual(seed_res.status_code, 200)
        pid = seed_res.json()["patient_id"]
        self.assertEqual(pid, 1)

        today = self.client.get(f"/doses/today?patient_id={pid}").json()
        self.assertEqual(len(today), 4)

        history = self.client.get(f"/doses/history?patient_id={pid}").json()
        self.assertGreater(len(history), len(today))

        alerts = self.client.get(f"/alerts?patient_id={pid}").json()
        self.assertGreaterEqual(len(alerts), 2)
        self.assertEqual({a["type"] for a in alerts}, {"missed_dose", "refill"})

        events = self.client.get(f"/events?patient_id={pid}").json()
        self.assertTrue(any("L3" in e["type"] for e in events))

        speed = self.client.post("/demo/speed", json={"factor": 1})
        self.assertEqual(speed.json(), {"ok": True})

    def test_patient_upload_confirm_and_ai_reply_flow(self) -> None:
        created = self.client.post(
            "/patients",
            json={
                "name": "Sita Devi",
                "language": "hi",
                "telegram_chat_id": "",
                "phone": "+91 98100 00001",
                "caregiver": {
                    "name": "Rahul",
                    "telegram_chat_id": "",
                    "phone": "+91 98100 00002",
                },
            },
        )
        self.assertEqual(created.status_code, 200)
        pid = created.json()["patient_id"]
        self.assertIsInstance(pid, int)

        uploaded = self.client.post(
            "/prescriptions/upload",
            data={"patient_id": str(pid)},
            files={
                "file": (
                    "rx.txt",
                    b"1. Tab Crocin 500 mg 1-0-1 after food 5 days\n2. Cap Pantoprazole 40 mg OD before food 10 days",
                    "text/plain",
                )
            },
        )
        self.assertEqual(uploaded.status_code, 200)
        up_json = uploaded.json()
        self.assertEqual(up_json["extraction_source"], "text_parser")
        meds = up_json["medicines"]
        self.assertEqual(len(meds), 2)
        self.assertEqual(meds[0]["name"], "Crocin")
        self.assertEqual(meds[0]["frequency_per_day"], 2)
        self.assertEqual(meds[0]["food_timing"], "after_food")
        self.assertEqual(meds[1]["name"], "Pantoprazole")
        self.assertEqual(meds[1]["food_timing"], "before_food")

        # Confirm a short-supply Schedule H medicine to trigger AI refill prediction alert
        confirm_res = self.client.post(
            "/prescriptions/confirm",
            json={
                "patient_id": pid,
                "medicines": [
                    {
                        "name": "Amoxicillin",
                        "strength": "500 mg",
                        "dose_per_intake": "1 capsule",
                        "frequency_per_day": 3,
                        "times": ["08:00", "14:00", "20:00"],
                        "food_timing": "after_food",
                        "duration_days": 4,
                        "quantity_total": 12,
                        "confidence": 0.95,
                    }
                ],
            },
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertEqual(confirm_res.json()["created_doses"], 3)

        alerts = self.client.get(f"/alerts?patient_id={pid}").json()
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "refill")
        self.assertIn("Rx required", alerts[0]["message"])

        doses = self.client.get(f"/doses/today?patient_id={pid}").json()
        self.assertEqual(len(doses), 3)

        # Test direct status + AI natural-language multilingual reply interpretation
        r1 = self.client.post(
            f"/doses/{doses[0]['id']}/respond",
            json={"status": "taken", "raw_text": "Pressed 1 on patient keypad"},
        )
        self.assertEqual(r1.json(), {"ok": True})

        r2 = self.client.post(
            f"/doses/{doses[1]['id']}/respond",
            json={"status": "auto", "raw_text": "tabiyat kharab hai"},
        )
        self.assertEqual(r2.json(), {"ok": True, "interpreted": "unwell"})

        updated = self.client.get(f"/doses/today?patient_id={pid}").json()
        self.assertEqual(updated[0]["status"], "taken")
        self.assertEqual(updated[1]["status"], "skipped")
        self.assertTrue(updated[0]["rx_required"])

        alerts_after = self.client.get(f"/alerts?patient_id={pid}").json()
        self.assertTrue(any(a["type"] == "missed_dose" for a in alerts_after))

        # Verify patients list, duplicate-salt check, restock, delete, SOS, PDF report, and Telegram settings
        patients = self.client.get("/patients").json()
        self.assertEqual(len(patients), 1)
        self.assertEqual(patients[0]["name"], "Sita Devi")

        dup_res = self.client.post(
            "/prescriptions/check-duplicates",
            json={"patient_id": pid, "names": ["Glycomet", "Metformin"]},
        )
        self.assertEqual(dup_res.status_code, 200)
        self.assertGreaterEqual(len(dup_res.json()["duplicates"]), 1)

        meds_list = self.client.get(f"/medicines?patient_id={pid}").json()
        self.assertEqual(len(meds_list), 1)
        self.assertEqual(meds_list[0]["quantity_total"], 11)  # decremented from 12 after 1 taken

        restocked = self.client.post(
            f"/medicines/{meds_list[0]['id']}/restock", json={"add_quantity": 30}
        )
        self.assertEqual(restocked.status_code, 200)
        self.assertEqual(restocked.json()["medicine"]["quantity_total"], 41)

        sos_res = self.client.post("/sos", json={"patient_id": pid, "note": "Need help"})
        self.assertEqual(sos_res.status_code, 200)
        sos_id = sos_res.json()["id"]
        self.assertTrue(sos_res.json()["ok"])

        sos_list = self.client.get(f"/sos?patient_id={pid}").json()
        self.assertEqual(len(sos_list), 1)
        self.assertFalse(sos_list[0]["resolved"])

        sos_resolve = self.client.post(f"/sos/{sos_id}/resolve")
        self.assertEqual(sos_resolve.json(), {"ok": True})
        sos_list_after = self.client.get(f"/sos?patient_id={pid}").json()
        self.assertTrue(sos_list_after[0]["resolved"])

        # Test local Windows OCR image extraction on a generated prescription PNG
        import io
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (700, 180), "white")
        draw = ImageDraw.Draw(img)
        draw.text((20, 20), "Tab Telmisartan 40 mg 1-0-0 15 days\nTab Pantoprazole 40 mg OD before food", fill="black")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_upload = self.client.post(
            "/prescriptions/upload",
            data={"patient_id": str(pid)},
            files={"file": ("slip.png", buf.getvalue(), "image/png")},
        )
        self.assertEqual(img_upload.status_code, 200)
        img_json = img_upload.json()
        self.assertIn(img_json["extraction_source"], {"local_ocr", "local_ocr_unparsed"})
        self.assertTrue(len(img_json["ocr_text"]) > 0)

        pdf_res = self.client.get(f"/report?patient_id={pid}")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers.get("content-type"), "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        tg_cfg = str(Path(self._tmpdir.name) / "tg_settings.json")
        with patch.dict(os.environ, {"AI_TELEGRAM_CONFIG_PATH": tg_cfg}):
            tg_save = self.client.post(
                "/settings/telegram",
                json={"token": "999:TESTTOKEN", "chat_id": "12345"},
            )
            self.assertEqual(tg_save.status_code, 200)
            self.assertTrue(tg_save.json()["has_token"])

        del_res = self.client.delete(f"/medicines/{meds_list[0]['id']}")
        self.assertEqual(del_res.json(), {"ok": True})

    def test_auth_languages_agent_call_order_and_chatbot(self) -> None:
        langs = self.client.get("/languages").json()["languages"]
        self.assertEqual(len(langs), 12)

        reg = self.client.post(
            "/auth/register",
            json={"name": "Ananya", "email": "ananya@careloop.app", "password": "secret123"},
        )
        self.assertEqual(reg.status_code, 200)
        token = reg.json()["token"]
        me = self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["email"], "ananya@careloop.app")

        login = self.client.post(
            "/auth/login",
            json={"email": "ananya@careloop.app", "password": "secret123"},
        )
        self.assertEqual(login.status_code, 200)

        demo = self.client.post("/auth/demo")
        self.assertEqual(demo.status_code, 200)

        # Seed demo & verify 2-3 day order alert + storage capacity + mark ordered + agent call
        seed = self.client.post("/demo/seed").json()
        pid = seed["patient_id"]
        meds = self.client.get(f"/medicines?patient_id={pid}").json()
        low_med = [m for m in meds if m["days_left"] <= 3][0]
        self.assertEqual(low_med["storage_capacity"], 30)

        ordered = self.client.post(f"/medicines/{low_med['id']}/order").json()
        self.assertTrue(ordered["ok"])
        self.assertEqual(ordered["medicine"]["order_status"], "ordered")

        notify_one = self.client.post(f"/medicines/{low_med['id']}/notify-caretaker").json()
        self.assertTrue(notify_one["ok"])
        self.assertIn("caregiver_dashboard_alert", notify_one["delivered_via"])

        notify_all = self.client.post("/refills/notify-caretaker", json={"patient_id": pid}).json()
        self.assertTrue(notify_all["ok"])
        self.assertGreaterEqual(notify_all["count"], 1)

        doses = self.client.get(f"/doses/today?patient_id={pid}").json()
        call_res = self.client.post(f"/doses/{doses[2]['id']}/call-patient").json()
        self.assertTrue(call_res["ok"])
        self.assertIn("agent_voice_script", call_res["delivered_via"])

        # Test Tamil & keypad digit reply interpretation
        r_ta = self.client.post(
            f"/doses/{doses[2]['id']}/respond",
            json={"status": "auto", "raw_text": "saapten"},
        )
        self.assertEqual(r_ta.json(), {"ok": True, "interpreted": "taken"})

        with patch.dict(os.environ, {"CHATBOT_API_KEY": "", "LLM_API_KEY": ""}):
            chat = self.client.post("/chat", json={"message": "Tell me a joke", "patient_id": pid})
            self.assertEqual(chat.status_code, 200)
            self.assertTrue(len(chat.json()["reply"]) > 10)

        # Test Edit & Delete patient
        created_p = self.client.post(
            "/patients",
            json={
                "name": "Temp Patient",
                "phone": "9998887771",
                "language": "en",
                "caregiver": {"name": "Care Temp", "phone": "9998887772"},
            },
        )
        self.assertEqual(created_p.status_code, 200)
        temp_pid = created_p.json()["patient_id"]

        updated_p = self.client.put(
            f"/patients/{temp_pid}",
            json={
                "name": "Updated Patient",
                "phone": "9998887773",
                "language": "hi",
                "caregiver": {"name": "Care Temp", "phone": "9998887772"},
                "preferred_channel": "sms",
                "keypad_only": True,
            },
        )
        self.assertEqual(updated_p.status_code, 200)
        self.assertTrue(updated_p.json()["ok"])
        self.assertEqual(updated_p.json()["patient"]["name"], "Updated Patient")
        self.assertTrue(bool(updated_p.json()["patient"]["keypad_only"]))

        deleted_p = self.client.delete(f"/patients/{temp_pid}")
        self.assertEqual(deleted_p.status_code, 200)
        self.assertTrue(deleted_p.json()["ok"])

        # Test Undo dose response ("pending" restores stock and clears completion)
        doses_before = self.client.get(f"/doses/today?patient_id={pid}").json()
        undo_dose = doses_before[0]
        meds_before = self.client.get(f"/medicines?patient_id={pid}").json()
        med_qty_before = next(m["quantity_total"] for m in meds_before if m["id"] == undo_dose["medicine_id"])

        take_res = self.client.post(f"/doses/{undo_dose['id']}/respond", json={"status": "taken"})
        self.assertEqual(take_res.status_code, 200)
        meds_after_take = self.client.get(f"/medicines?patient_id={pid}").json()
        med_qty_after_take = next(m["quantity_total"] for m in meds_after_take if m["id"] == undo_dose["medicine_id"])
        self.assertEqual(med_qty_after_take, max(0, med_qty_before - 1))

        undo_res = self.client.post(f"/doses/{undo_dose['id']}/respond", json={"status": "pending"})
        self.assertEqual(undo_res.status_code, 200)
        meds_after_undo = self.client.get(f"/medicines?patient_id={pid}").json()
        med_qty_after_undo = next(m["quantity_total"] for m in meds_after_undo if m["id"] == undo_dose["medicine_id"])
        self.assertEqual(med_qty_after_undo, med_qty_before)

        # Test Mobile Alerts list and test SMS dispatch
        test_sms = self.client.post(
            "/mobile-alerts/test",
            json={"patient_id": pid, "recipient_role": "patient"},
        )
        self.assertEqual(test_sms.status_code, 200)
        self.assertTrue(test_sms.json()["ok"])

        mobile_feed = self.client.get(f"/mobile-alerts?patient_id={pid}")
        self.assertEqual(mobile_feed.status_code, 200)
        self.assertGreaterEqual(len(mobile_feed.json()["alerts"]), 1)

    def test_telegram_reply_detection_targets_active_patient_and_dose(self) -> None:
        from contextlib import closing
        from backend import db, notifier

        p1 = self.client.post(
            "/patients",
            json={
                "name": "Patient One",
                "phone": "9000000001",
                "language": "en",
                "caregiver": {"name": "Care One", "phone": "9000000002"},
                "telegram_chat_id": "1636959340",
            },
        ).json()
        p2 = self.client.post(
            "/patients",
            json={
                "name": "Patient Two",
                "phone": "9000000003",
                "language": "kn",
                "caregiver": {"name": "Care Two", "phone": "9000000004"},
                "telegram_chat_id": "1636959340",
            },
        ).json()

        with closing(db.get_connection()) as conn:
            conn.execute(
                "INSERT INTO medicines (patient_id, name, strength, dose_per_intake, frequency_per_day, quantity_total, storage_capacity, created_at) VALUES (?, 'MedOne', '10mg', '1 tablet', 1, 10, 10, datetime('now'))",
                (p1["patient_id"],),
            )
            mid1 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO doses (patient_id, medicine_id, medicine_name, dose_per_intake, scheduled_at, status) VALUES (?, ?, 'MedOne', '1 tablet', datetime('now'), 'sent')",
                (p1["patient_id"], mid1),
            )

            conn.execute(
                "INSERT INTO medicines (patient_id, name, strength, dose_per_intake, frequency_per_day, quantity_total, storage_capacity, created_at) VALUES (?, 'Htmite Soap', '', '1 application', 1, 10, 10, datetime('now'))",
                (p2["patient_id"],),
            )
            mid2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO doses (patient_id, medicine_id, medicine_name, dose_per_intake, scheduled_at, status) VALUES (?, ?, 'Htmite Soap', '1 application', datetime('now'), 'sent')",
                (p2["patient_id"], mid2),
            )
            d2_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            fake_updates = [
                {
                    "update_id": 5001,
                    "message": {
                        "chat": {"id": 1636959340},
                        "text": "2",
                        "reply_to_message": {
                            "text": f"Nivaaran Agent Call & Reminder (Dose #{d2_id})\nPatient: Patient Two"
                        },
                    },
                }
            ]
            with patch.object(notifier, "get_telegram_token", return_value="fake-token"), patch.object(
                notifier, "get_bot_updates", return_value=fake_updates
            ), patch.object(notifier, "send_telegram_message", return_value={"ok": True}):
                applied = notifier.poll_telegram_replies(conn, patient_id=p1["patient_id"])

            self.assertEqual(len(applied), 1)
            self.assertEqual(applied[0]["dose_id"], d2_id)
            self.assertEqual(applied[0]["interpreted"], "later")

            row2 = conn.execute("SELECT last_reply FROM doses WHERE id = ?", (d2_id,)).fetchone()
            self.assertIn("2", row2["last_reply"])

    def test_generic_lookup(self) -> None:
        found = self.client.get("/generic?brand=Glycomet")
        self.assertEqual(found.status_code, 200)
        self.assertEqual(found.json()["salt"], "Metformin HCl")

        missing = self.client.get("/generic?brand=NonExistentBrandXYZ")
        self.assertEqual(missing.status_code, 200)
        self.assertIsNone(missing.json())


if __name__ == "__main__":
    unittest.main()
