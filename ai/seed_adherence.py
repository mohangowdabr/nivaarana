"""One-time seed script to populate 14 days of sample dose_events for the Adherence Dashboard.

Usage:
    python3 -m ai.seed_adherence
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta

from ai.demo_server import get_db_connection


def seed_adherence_data(patient_id: int = 1) -> int:
    """Insert sample medicines and 14 days of dose_events if not already seeded."""
    today = date.today()
    inserted = 0

    with closing(get_db_connection()) as conn:
        existing_count = conn.execute("SELECT COUNT(*) FROM dose_events").fetchone()[0]
        if existing_count >= 20:
            print(f"dose_events already has {existing_count} rows; skipping seed.")
            return 0

        sample_meds = [
            ("Metformin 500mg", "1 tablet", "1-0-1", 2, 60),
            ("Amoxicillin 250mg", "1 capsule", "1-1-1", 3, 21),
        ]
        med_ids: dict[str, int] = {}
        for name, dose, freq, per_day, total_qty in sample_meds:
            row = conn.execute(
                "SELECT id FROM medicines WHERE patient_id = ? AND name = ?",
                (patient_id, name),
            ).fetchone()
            if row is not None:
                med_ids[name] = row["id"]
            else:
                start = (today - timedelta(days=13)).isoformat()
                end = (today + timedelta(days=16 if "Metformin" in name else 3)).isoformat()
                cur = conn.execute(
                    """
                    INSERT INTO medicines (
                        patient_id, name, dose, frequency, per_day,
                        total_qty, start_date, end_date, confirmed_by
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'seed_script')
                    """,
                    (patient_id, name, dose, freq, per_day, total_qty, start, end),
                )
                med_ids[name] = int(cur.lastrowid)

        # Metformin 500mg: high adherence (~86% taken)
        metformin_pattern = [
            "taken", "taken", "taken", "missed", "taken", "taken", "taken",
            "taken", "taken", "skipped", "taken", "taken", "taken", "taken",
        ]
        # Amoxicillin 250mg: moderate adherence (~64% taken)
        amoxicillin_pattern = [
            "taken", "missed", "taken", "taken", "skipped", "taken", "missed",
            "taken", "taken", "missed", "taken", "taken", "missed", "taken",
        ]

        for offset in range(14):
            day_str = (today - timedelta(days=13 - offset)).isoformat()
            for med_name, pattern in (
                ("Metformin 500mg", metformin_pattern),
                ("Amoxicillin 250mg", amoxicillin_pattern),
            ):
                status = pattern[offset]
                reply_text = (
                    "हाँ खा लिया" if status == "taken" else ("Skipped" if status == "skipped" else "")
                )
                conn.execute(
                    """
                    INSERT INTO dose_events (
                        medicine_id, scheduled_at, status, reply_text, reply_lang, created_at
                    )
                    VALUES (?, ?, ?, ?, 'hi', ?)
                    """,
                    (med_ids[med_name], day_str, status, reply_text, f"{day_str} 09:00:00"),
                )
                inserted += 1

        conn.commit()
    print(f"Seeded {inserted} sample dose_events across 14 days.")
    return inserted


if __name__ == "__main__":
    seed_adherence_data()
