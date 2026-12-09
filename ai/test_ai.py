"""Standalone unit tests for CareLoop AI (Member 1).

Run with:
    python3 -m unittest ai.test_ai -v
"""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from ai.api import extract_prescription, interpret_reply, predict_refill
from ai.extractor import REQUIRED_MEDICINE_KEYS, parse_and_validate_medicines


class TestAIContracts(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_key = os.environ.pop("LLM_API_KEY", None)

    def tearDown(self) -> None:
        if self._orig_key is not None:
            os.environ["LLM_API_KEY"] = self._orig_key
        else:
            os.environ.pop("LLM_API_KEY", None)

    def test_extract_prescription_falls_back_to_mock_without_key(self) -> None:
        result = extract_prescription(b"sample prescription bytes", "image/jpeg")
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)
        for med in result:
            self.assertEqual(set(med.keys()), REQUIRED_MEDICINE_KEYS)
            self.assertIsInstance(med["name"], str)
            self.assertIsInstance(med["frequency_per_day"], int)
            self.assertIsInstance(med["times"], list)
            self.assertGreaterEqual(med["confidence"], 0.0)
            self.assertLessEqual(med["confidence"], 1.0)

    def test_extract_prescription_retries_once_on_bad_json(self) -> None:
        good_json = json.dumps(
            [
                {
                    "name": "Metformin",
                    "strength": "500 mg",
                    "dose_per_intake": "1 tablet",
                    "frequency_per_day": 2,
                    "times": ["8:00", "20:00"],
                    "food_timing": "after_food",
                    "duration_days": 30,
                    "quantity_total": 60,
                    "confidence": 0.93,
                }
            ]
        )
        with (
            patch("ai.extractor.get_llm_api_key", return_value="AIzaFakeKey"),
            patch("ai.extractor.call_llm", side_effect=["not json {{{", good_json]) as mock_call,
        ):
            result = extract_prescription(b"rx", "image/png")

        self.assertEqual(mock_call.call_count, 2)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Metformin")
        self.assertEqual(result[0]["times"], ["08:00", "20:00"])

    def test_extract_prescription_falls_back_to_mock_if_retry_fails(self) -> None:
        with (
            patch("ai.extractor.get_llm_api_key", return_value="AIzaFakeKey"),
            patch("ai.extractor.call_llm", side_effect=["bad1", "bad2"]) as mock_call,
        ):
            result = extract_prescription(b"rx", "image/png")

        self.assertEqual(mock_call.call_count, 2)
        self.assertGreater(len(result), 0)

    def test_unreadable_fields_get_low_confidence_no_guessing(self) -> None:
        raw = json.dumps(
            [
                {
                    "name": "Unknown",
                    "strength": "N/A",
                    "dose_per_intake": "",
                    "frequency_per_day": 0,
                    "times": [],
                    "food_timing": "invalid_value",
                    "duration_days": 0,
                    "quantity_total": 0,
                    "confidence": 0.99,
                }
            ]
        )
        parsed = parse_and_validate_medicines(f"```json\n{raw}\n```")
        self.assertEqual(parsed[0]["name"], "")
        self.assertEqual(parsed[0]["strength"], "")
        self.assertEqual(parsed[0]["food_timing"], "any")
        self.assertLessEqual(parsed[0]["confidence"], 0.25)

    def test_interpret_reply_multilingual_rules(self) -> None:
        cases = [
            # English
            ("Yes I took it", "en", "taken"),
            ("Skipped this morning", "en", "skipped"),
            ("Not taken", "en", "skipped"),
            ("I will take it later after lunch", "en", "later"),
            ("Feeling dizzy and unwell", "en", "unwell"),
            # Hindi Devanagari + Hinglish
            ("हाँ खा लिया", "hi", "taken"),
            ("le liya ji", "hi", "taken"),
            ("नहीं ली", "hi", "skipped"),
            ("nahi liya", "hi", "skipped"),
            ("थोड़ी देर बाद में", "hi", "later"),
            ("abhi nahi, baad mein", "hi", "later"),
            ("चक्कर आ रहा है", "hi", "unwell"),
            ("tabiyat kharab hai", "hi", "unwell"),
            # Kannada script + Kanglish
            ("ತೆಗೆದುಕೊಂಡೆ", "kn", "taken"),
            ("tagonde", "kn", "taken"),
            ("ಬೇಡ", "kn", "skipped"),
            ("tegedukondilla", "kn", "skipped"),
            ("ಆಮೇಲೆ", "kn", "later"),
            ("oota aadmele", "kn", "later"),
            ("ಹುಷಾರಿಲ್ಲ", "kn", "unwell"),
            ("tale suttu", "kn", "unwell"),
            # Unclear
            ("", "en", "unclear"),
            ("blue umbrella", "en", "unclear"),
        ]
        for text, lang, expected in cases:
            with self.subTest(text=text, lang=lang):
                self.assertEqual(interpret_reply(text, lang), expected)

    def test_interpret_reply_llm_fallback_only_when_unclear(self) -> None:
        with (
            patch("ai.interpreter.get_llm_api_key", return_value="AIzaFakeKey"),
            patch("ai.interpreter.call_llm", return_value="later") as mock_call,
        ):
            self.assertEqual(interpret_reply("maybe after tea", "en"), "later")
            self.assertEqual(mock_call.call_count, 1)

            # Rule match should NOT invoke LLM
            self.assertEqual(interpret_reply("took it", "en"), "taken")
            self.assertEqual(mock_call.call_count, 1)

    def test_predict_refill(self) -> None:
        from datetime import date
        from ai.refill import compute_refill_details, parse_frequency_per_day

        med = {"quantity_total": 60, "frequency_per_day": 2, "duration_days": 30}
        self.assertEqual(predict_refill(med, "2026-01-01"), "2026-01-31")

        # Fallback to times length if frequency_per_day is 0
        med_times = {"quantity_total": 14, "frequency_per_day": 0, "times": ["08:00", "20:00"]}
        self.assertEqual(predict_refill(med_times, "2026-02-01"), "2026-02-08")

        # Fallback to duration_days if quantity_total is 0
        med_dur = {"quantity_total": 0, "frequency_per_day": 1, "duration_days": 10}
        self.assertEqual(predict_refill(med_dur, "2026-03-01"), "2026-03-11")

        # Frequency shorthand notations
        self.assertEqual(parse_frequency_per_day({"frequency_per_day": "1-0-1"}), 2)
        self.assertEqual(parse_frequency_per_day({"frequency_per_day": "OD"}), 1)
        self.assertEqual(parse_frequency_per_day({"frequency_per_day": "BD"}), 2)
        self.assertEqual(parse_frequency_per_day({"frequency_per_day": "TID"}), 3)

        details = compute_refill_details(
            {"name": "Amoxicillin", "quantity_total": 12, "frequency_per_day": 3},
            start_date="2026-12-09",
            today=date(2026, 12, 9),
        )
        self.assertEqual(details["refill_date"], "2026-12-13")
        self.assertEqual(details["days_left"], 4)
        self.assertTrue(details["rx_required"])

    def test_demo_server_endpoints(self) -> None:
        import io
        import tempfile
        from datetime import date, timedelta
        from pathlib import Path
        from ai.demo_server import AIDemoHandler

        def invoke_handler(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
            raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
            headers = {"Content-Length": str(len(raw_body)), "Content-Type": "application/json"}
            out = io.BytesIO()
            handler = AIDemoHandler.__new__(AIDemoHandler)
            handler.path = path
            handler.headers = headers
            handler.rfile = io.BytesIO(raw_body)
            handler.wfile = out
            captured: dict = {}

            def send_response(code: int, message: str | None = None) -> None:
                captured["status"] = code

            handler.send_response = send_response  # type: ignore[method-assign]
            handler.send_header = lambda k, v: None  # type: ignore[method-assign]
            handler.end_headers = lambda: None  # type: ignore[method-assign]
            getattr(handler, f"do_{method}")()
            return captured["status"], json.loads(out.getvalue().decode("utf-8"))

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test_refills.db")
            low_stock_meds = [
                {
                    "name": "Amoxicillin",
                    "strength": "500mg",
                    "dose_per_intake": "1 capsule",
                    "frequency_per_day": 3,
                    "times": ["08:00", "14:00", "20:00"],
                    "food_timing": "after_food",
                    "duration_days": 4,
                    "quantity_total": 12,
                    "confidence": 0.95,
                },
                {
                    "name": "Calcium Carbonate",
                    "strength": "500mg",
                    "dose_per_intake": "1 tablet",
                    "frequency_per_day": 1,
                    "times": ["13:30"],
                    "food_timing": "with_food",
                    "duration_days": 30,
                    "quantity_total": 30,
                    "confidence": 0.95,
                },
            ]
            with patch.dict(os.environ, {"AI_DB_PATH": db_path}):
                status, health = invoke_handler("GET", "/health")
                self.assertEqual(status, 200)
                self.assertEqual(health["status"], "ok")

                status, interpreted = invoke_handler(
                    "POST", "/api/interpret", {"text": "हाँ खा लिया", "language": "hi"}
                )
                self.assertEqual(status, 200)
                self.assertEqual(interpreted["label"], "taken")

                with patch("ai.demo_server.extract_prescription", return_value=low_stock_meds):
                    status, extracted = invoke_handler(
                        "POST",
                        "/api/extract",
                        {
                            "text": "Amoxicillin 500mg",
                            "mime_type": "text/plain",
                            "start_date": date.today().isoformat(),
                        },
                    )
                self.assertEqual(status, 200)
                self.assertEqual(len(extracted["medicines"]), 2)

                # Extraction alone must NOT save to refills/medicines
                status, pre_confirm_alerts = invoke_handler("GET", "/api/refill-alerts")
                self.assertEqual(status, 200)
                self.assertEqual(pre_confirm_alerts["alerts"], [])

                # Confirm & Create Schedule saves to medicines + refills
                status, confirmed = invoke_handler(
                    "POST",
                    "/api/confirm-prescription",
                    {
                        "patient_id": 2,
                        "confirmed_by": "caregiver",
                        "medicines": [
                            {
                                "name": "Amoxicillin",
                                "strength": "500mg",
                                "dose": "1 capsule",
                                "frequency": "TID",
                                "total_qty": 12,
                                "start_date": date.today().isoformat(),
                            },
                            {
                                "name": "Calcium Carbonate",
                                "strength": "500mg",
                                "dose": "1 tablet",
                                "frequency": "OD",
                                "total_qty": 30,
                                "start_date": date.today().isoformat(),
                            },
                        ],
                    },
                )
                self.assertEqual(status, 200)
                self.assertTrue(confirmed["ok"])
                self.assertEqual(confirmed["patient_id"], 2)
                self.assertEqual(confirmed["created"], 2)

                status, alerts_resp = invoke_handler("GET", "/api/refill-alerts")
                self.assertEqual(status, 200)
                alerts = alerts_resp["alerts"]
                self.assertEqual(len(alerts), 1)
                self.assertEqual(alerts[0]["medicine_name"], "Amoxicillin 500mg")
                self.assertEqual(alerts[0]["days_left"], 4)
                self.assertEqual(
                    alerts[0]["refill_date"], (date.today() + timedelta(days=4)).isoformat()
                )
                self.assertTrue(alerts[0]["rx_required"])

                status, next_dose = invoke_handler("GET", "/api/next-dose?patient_id=2")
                self.assertEqual(status, 200)
                self.assertTrue(next_dose["found"])
                self.assertEqual(next_dose["medicine"]["name"], "Amoxicillin")

                status, logged = invoke_handler(
                    "POST",
                    "/api/dose-events",
                    {
                        "medicine_id": next_dose["medicine"]["id"],
                        "scheduled_at": next_dose["medicine"]["scheduled_at"],
                        "status": "taken",
                        "reply_text": "ನಾನು ತೆಗೆದುಕೊಂಡೆ",
                        "reply_lang": "kn",
                    },
                )
                self.assertEqual(status, 200)
                self.assertTrue(logged["ok"])
                self.assertEqual(logged["status"], "taken")

                # Next due dose advances to the second medicine for patient 2
                status, next_dose_2 = invoke_handler("GET", "/api/next-dose?patient_id=2")
                self.assertEqual(status, 200)
                self.assertEqual(next_dose_2["medicine"]["name"], "Calcium Carbonate")

                # Adherence endpoint returns overall, per_medicine, and 14-day list
                status, adh = invoke_handler("GET", "/api/adherence")
                self.assertEqual(status, 200)
                self.assertEqual(adh["overall_adherence"], 100.0)
                self.assertEqual(len(adh["last_14_days"]), 14)
                self.assertEqual(adh["per_medicine"][0]["name"], "Amoxicillin")
                self.assertEqual(adh["per_medicine"][0]["adherence_pct"], 100.0)

                # Simulate Missed Dose creates escalation timeline + persists to escalations
                status, missed_resp = invoke_handler(
                    "POST", "/api/simulate-missed-dose", {"patient_id": 2}
                )
                self.assertEqual(status, 200)
                self.assertTrue(missed_resp["ok"])
                self.assertEqual(len(missed_resp["timeline"]), 4)
                self.assertIn("CareLoop: Ramesh missed 9 AM", missed_resp["timeline"][2]["mock_sms"])

                status, esc_resp = invoke_handler("GET", "/api/escalations")
                self.assertEqual(status, 200)
                self.assertEqual(len(esc_resp["history"]), 4)

                # SOS endpoint persists to sos_events and returns caregiver details
                status, sos_resp = invoke_handler(
                    "POST", "/api/sos", {"patient_id": 2, "note": "long_press"}
                )
                self.assertEqual(status, 200)
                self.assertTrue(sos_resp["ok"])
                self.assertEqual(sos_resp["caregiver_name"], "Priya Nair")
                self.assertIn("Location: shared.", sos_resp["message"])

                status, sos_list = invoke_handler("GET", "/api/sos")
                self.assertEqual(status, 200)
                self.assertEqual(len(sos_list["history"]), 1)

                # Weekly PDF report generation (runs when reportlab is installed)
                from ai.demo_server import build_weekly_report_pdf, get_db_connection
                from contextlib import closing

                with closing(get_db_connection()) as conn:
                    pdf_bytes = build_weekly_report_pdf(conn, patient_id=2)
                self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

                # Today doses & All Meds tab endpoints
                status, today_resp = invoke_handler("GET", "/api/today-doses?patient_id=2")
                self.assertEqual(status, 200)
                self.assertEqual(len(today_resp["doses"]), 2)
                self.assertEqual(today_resp["doses"][0]["status"], "taken")

                status, meds_resp = invoke_handler("GET", "/api/medicines?patient_id=2")
                self.assertEqual(status, 200)
                self.assertEqual(len(meds_resp["medicines"]), 2)

                # Patients & Telegram settings endpoints
                tg_cfg = str(Path(tmpdir) / "tg_settings.json")
                with patch.dict(os.environ, {"AI_TELEGRAM_CONFIG_PATH": tg_cfg}):
                    status, pts = invoke_handler("GET", "/api/patients")
                    self.assertEqual(status, 200)
                    self.assertEqual(len(pts["patients"]), 3)

                    status, added = invoke_handler(
                        "POST",
                        "/api/patients",
                        {
                            "name": "Kaveri",
                            "age": 74,
                            "language": "kn",
                            "caregiver_name": "Deepak",
                            "caregiver_phone": "+919900112233",
                        },
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(added["patient"]["name"], "Kaveri")
                    self.assertEqual(len(added["patients"]), 4)

                    status, tg_saved = invoke_handler(
                        "POST",
                        "/api/settings/telegram",
                        {"token": "9293:TESTTOKEN99", "chat_id": "1636959340"},
                    )
                    self.assertEqual(status, 200)
                    self.assertTrue(tg_saved["has_token"])
                    self.assertEqual(tg_saved["token_hint"], "...EN99")

                    status, tg_get = invoke_handler("GET", "/api/settings/telegram")
                    self.assertEqual(status, 200)
                    self.assertEqual(tg_get["chat_id"], "1636959340")

    def test_telegram_helper_send_message(self) -> None:
        import io
        from ai.telegram_helper import send_telegram_message

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

        fake_body = json.dumps({"ok": True, "result": {"message_id": 42}}).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=FakeResp(fake_body)) as mock_open:
            res = send_telegram_message("123456", "Take Metformin", token="999:FAKE")
        self.assertTrue(res["ok"])
        req_sent = mock_open.call_args[0][0]
        self.assertIn("https://api.telegram.org/bot999:FAKE/sendMessage", req_sent.full_url)


if __name__ == "__main__":
    unittest.main()
