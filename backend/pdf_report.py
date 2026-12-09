"""Weekly Adherence & Refill PDF Report builder for CareLoop backend.

Uses ReportLab when installed and falls back to a clean stdlib pure-Python PDF
writer so PDF downloads work in zero-dependency environments as well.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import date


def _escape_pdf_text(text: str) -> str:
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF 1.4 document using standard Helvetica font."""
    content_ops = ["BT", "/F1 11 Tf", "50 770 Td", "15 TL"]
    for idx, line in enumerate(lines[:45]):
        escaped = _escape_pdf_text(line[:92])
        if idx == 0:
            content_ops.append("/F2 15 Tf")
            content_ops.append(f"({escaped}) Tj")
            content_ops.append("/F1 10 Tf")
        else:
            content_ops.append("T*")
            content_ops.append(f"({escaped}) Tj")
    content_ops.append("ET")
    stream_data = "\n".join(content_ops).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n",
        f"6 0 obj << /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
        + stream_data
        + b"\nendstream endobj\n",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return buf.getvalue()


def build_patient_weekly_pdf(conn: sqlite3.Connection, patient_id: int) -> bytes:
    """Build a weekly adherence & refill summary PDF for patient_id."""
    patient = conn.execute(
        "SELECT name, phone, language, caregiver_name, caregiver_phone FROM patients WHERE id = ?",
        (patient_id,),
    ).fetchone()
    patient_name = patient["name"] if patient else f"Patient #{patient_id}"
    caregiver_name = patient["caregiver_name"] if patient else "N/A"
    phone = patient["phone"] if patient else ""

    doses = conn.execute(
        "SELECT medicine_name, dose_per_intake, scheduled_at, status FROM doses WHERE patient_id = ? ORDER BY scheduled_at DESC LIMIT 30",
        (patient_id,),
    ).fetchall()
    total = len(doses)
    taken = sum(1 for d in doses if d["status"] == "taken")
    missed = sum(1 for d in doses if d["status"] == "missed")
    skipped = sum(1 for d in doses if d["status"] == "skipped")
    adherence = round((taken / total) * 100, 1) if total else 0.0

    medicines = conn.execute(
        "SELECT name, strength, dose_per_intake, frequency_per_day, quantity_total, refill_date, days_left, rx_required FROM medicines WHERE patient_id = ? ORDER BY id ASC",
        (patient_id,),
    ).fetchall()

    alerts = conn.execute(
        "SELECT type, message, created_at FROM alerts WHERE patient_id = ? ORDER BY id DESC LIMIT 6",
        (patient_id,),
    ).fetchall()

    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, title=f"Nivaaran Report - {patient_name}")
        styles = getSampleStyleSheet()
        story = [
            Paragraph("Nivaaran Weekly Medicine & Adherence Report", styles["Title"]),
            Paragraph(
                f"Generated: {date.today().isoformat()} | Patient: {patient_name} ({phone or 'Keypad Phone'}) | Caregiver: {caregiver_name}",
                styles["Normal"],
            ),
            Spacer(1, 10),
            Paragraph(
                f"Adherence: <b>{adherence}%</b> ({taken} taken, {missed} missed, {skipped} skipped out of {total} recent doses)",
                styles["Normal"],
            ),
            Spacer(1, 12),
            Paragraph("Active Medicines & Refill Status", styles["Heading2"]),
        ]
        med_rows = [["Medicine", "Dose", "Freq/day", "Stock", "Refill Date"]]
        for m in medicines:
            rx = " [Rx]" if m["rx_required"] else ""
            med_rows.append(
                [
                    f"{m['name']} {m['strength']}{rx}".strip(),
                    m["dose_per_intake"],
                    str(m["frequency_per_day"]),
                    str(m["quantity_total"]),
                    f"{m['refill_date'] or '-'} ({m['days_left']}d)",
                ]
            )
        if len(med_rows) == 1:
            med_rows.append(["No active medicines", "-", "-", "-", "-"])
        tbl = Table(med_rows, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B6E6E")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 12))
        story.append(Paragraph("Recent Caregiver Alerts", styles["Heading2"]))
        if alerts:
            for a in alerts:
                story.append(Paragraph(f"• [{a['type']}] {a['message']}", styles["Normal"]))
        else:
            story.append(Paragraph("No active alerts.", styles["Normal"]))
        story.append(Spacer(1, 14))
        story.append(Paragraph("Disclaimer: Not a substitute for a doctor.", styles["Italic"]))
        doc.build(story)
        return buf.getvalue()
    except ModuleNotFoundError:
        lines = [
            f"Nivaaran Weekly Report - {patient_name} ({date.today().isoformat()})",
            f"Caregiver: {caregiver_name} | Patient Phone: {phone or 'Keypad Phone'}",
            f"Adherence: {adherence}% ({taken} taken, {missed} missed, {skipped} skipped / {total} doses)",
            "",
            "Active Medicines & Refill Forecast:",
        ]
        for m in medicines:
            rx = " [Rx required]" if m["rx_required"] else ""
            lines.append(
                f" - {m['name']} {m['strength']}{rx} | {m['dose_per_intake']} x{m['frequency_per_day']}/day | Stock: {m['quantity_total']} | Refill: {m['refill_date'] or '-'} ({m['days_left']}d left)"
            )
        if not medicines:
            lines.append(" - No active medicines recorded.")
        lines.append("")
        lines.append("Recent Alerts:")
        for a in alerts:
            lines.append(f" - [{a['type']}] {a['message']}")
        if not alerts:
            lines.append(" - No active alerts.")
        lines.append("")
        lines.append("Disclaimer: Not a substitute for a doctor.")
        return _build_minimal_pdf(lines)
