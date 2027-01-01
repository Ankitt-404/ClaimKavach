from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text

from app.assessment import load_latest_assessment
from app.claim_details import load_current_details

FINAL_DECISIONS = ("approved", "partially_approved", "rejected")
DECISION_LABELS = {
    "approved": "Approved",
    "partially_approved": "Partially approved",
    "rejected": "Rejected",
}


class ReportNotAvailableError(Exception):
    """The claim has no final decision yet. The message is safe to show."""


@dataclass(frozen=True)
class DecisionReportData:
    claim_id: str
    policy_id: str
    decision: str
    reason: str
    decided_by: str
    decided_by_role: str
    decided_at: datetime
    details: dict[str, str]
    report: dict | None
    assessment: dict | None
    calculated_payable: str | None
    failed_checks: tuple = ()


def load_decision_report_data(database_session, claim_id: str) -> DecisionReportData | None:
    """Reads stored records only. Returns None if the claim does not exist."""
    claim_row = database_session.execute(
        text("SELECT id, policy_id, state FROM claims WHERE id = :claim_id"),
        {"claim_id": claim_id},
    ).one_or_none()
    if claim_row is None:
        return None
    if claim_row.state not in FINAL_DECISIONS:
        raise ReportNotAvailableError("The claim has no final decision yet.")
    decision_row = database_session.execute(
        text(
            "SELECT d.reason, d.decided_by_role, d.decided_at, u.email AS decided_by_email "
            "FROM decisions d LEFT JOIN users u ON u.id = d.decided_by "
            "WHERE d.claim_id = :claim_id AND d.decision = :decision "
            "ORDER BY d.id DESC LIMIT 1"
        ),
        {"claim_id": claim_id, "decision": claim_row.state},
    ).one_or_none()
    if decision_row is None:
        raise ReportNotAvailableError("No decision record was found for this claim.")
    report_payload = database_session.execute(
        text(
            "SELECT payload FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'report_compiled' "
            "ORDER BY id DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).scalar_one_or_none()
    calculated_payable = database_session.execute(
        text(
            "SELECT payload->>'payable_amount' FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'calculation_completed' "
            "ORDER BY id DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).scalar_one_or_none()
    verification_payload = database_session.execute(
        text(
            "SELECT payload FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'claim_verified' "
            "ORDER BY id DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).scalar_one_or_none()
    failed_checks = tuple((verification_payload or {}).get("failed", []))
    current_details = load_current_details(database_session, claim_id)
    return DecisionReportData(
        claim_id=str(claim_row.id),
        policy_id=claim_row.policy_id,
        decision=claim_row.state,
        reason=decision_row.reason or "",
        decided_by=decision_row.decided_by_email or "unknown",
        decided_by_role=decision_row.decided_by_role,
        decided_at=decision_row.decided_at,
        details={name: str(detail.field_value) for name, detail in current_details.items()},
        report=report_payload,
        assessment=load_latest_assessment(database_session, claim_id),
        calculated_payable=calculated_payable,
        failed_checks=failed_checks,
    )


def format_money(raw_amount) -> str:
    return f"INR {Decimal(str(raw_amount)):,.2f}"


def safe_text(raw_text) -> str:
    return escape(str(raw_text)).replace("\n", "<br/>")


def build_decision_report_pdf(report_data: DecisionReportData) -> bytes:
    styles = getSampleStyleSheet()
    body_style = styles["BodyText"]
    story = []

    def add_heading(heading_text: str) -> None:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph(safe_text(heading_text), styles["Heading2"]))

    def add_table(rows: list[list[str]], column_widths: list[float], header: bool = False) -> None:
        cell_rows = [[Paragraph(safe_text(cell), body_style) for cell in row] for row in rows]
        table = Table(cell_rows, colWidths=column_widths, repeatRows=1 if header else 0)
        table_style = [
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        if header:
            table_style.append(("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey))
        table.setStyle(TableStyle(table_style))
        story.append(table)

    story.append(Paragraph("Claim Decision Report", styles["Title"]))
    decided_on = report_data.decided_at.astimezone(timezone.utc).strftime("%d %B %Y, %H:%M UTC")
    add_table(
        [
            ["Claim", report_data.claim_id],
            ["Policy", report_data.policy_id],
            ["Decision", DECISION_LABELS[report_data.decision]],
            ["Decided by", f"{report_data.decided_by} ({report_data.decided_by_role})"],
            ["Decided on", decided_on],
        ],
        [40 * mm, 130 * mm],
    )
    if report_data.decision == "rejected":
        add_heading("Grounds for rejection")
        if report_data.failed_checks:
            add_table(
                [["Check", "Result"]]
                + [
                    [check["name"].replace("_", " "), check["reason"]]
                    for check in report_data.failed_checks
                ],
                [60 * mm, 110 * mm],
                header=True,
            )
        else:
            story.append(Paragraph(
                "No automated check failed. The decision rests on the adjuster's reason above.",
                body_style,
            ))

    add_heading("Reason for the decision")
    story.append(Paragraph(safe_text(report_data.reason), body_style))

    add_heading("Payable amount")
    if report_data.decision == "rejected":
        story.append(Paragraph("No amount is payable: the claim was rejected.", body_style))
    elif report_data.assessment is not None:
        story.append(Paragraph(
            safe_text(f"{format_money(report_data.assessment['payable_amount'])} "
                      "(from the adjuster's assessment)"),
            body_style,
        ))
        step_rows = [["Step", "Amount", "Rule", "Clause"]] + [
            [
                step["label"],
                format_money(step["amount"]),
                step["rule"],
                step["clause_reference"] or "-",
            ]
            for step in report_data.assessment["steps"]
        ]
        add_table(step_rows, [45 * mm, 30 * mm, 70 * mm, 25 * mm], header=True)
    elif report_data.calculated_payable is not None:
        story.append(Paragraph(
            safe_text(f"{format_money(report_data.calculated_payable)} "
                      "(calculated at submission; see the findings below)"),
            body_style,
        ))
    else:
        story.append(Paragraph("No payable amount was calculated for this claim.", body_style))

    add_heading("Claim details")
    if report_data.details:
        add_table(
            [[name, value] for name, value in sorted(report_data.details.items())],
            [55 * mm, 115 * mm],
        )
    else:
        story.append(Paragraph("No details were recorded.", body_style))

    add_heading("Findings")
    if report_data.report is None:
        story.append(Paragraph("No findings report was compiled.", body_style))
    else:
        hidden_source_prefixes = ("D",)  # claim details are already in the table above
        outdated_source_ids = {"N1", "N2"} if report_data.assessment is not None else set()
        hidden_table_prefixes = ("D", "P")  # clause quotes are already in the finding lines
        hidden_table_prefixes = ("D", "P")  # clause quotes are already in the finding lines
        # the submission report predates the adjuster's assessment, so its notes about
        # the estimate are out of date once an assessment exists

        def is_shown(source_ids: list[str]) -> bool:
            if outdated_source_ids & set(source_ids):
                return False
            return not (source_ids and all(
                source_id.startswith(hidden_table_prefixes) for source_id in source_ids
            ))

        for line in report_data.report["lines"]:
            if not is_shown(line["source_ids"]):
                continue
            source_note = f" [{', '.join(line['source_ids'])}]" if line["source_ids"] else ""
            story.append(Paragraph(safe_text(f"{line['text']}{source_note}"), body_style))
        shown_sources = [
            (source_id, source_text)
            for source_id, source_text in sorted(report_data.report["sources"].items())
            if source_id not in outdated_source_ids
            and not source_id.startswith(hidden_source_prefixes)
        ]
        if shown_sources:
            story.append(Spacer(1, 3 * mm))
            add_table(
                [[source_id, source_text] for source_id, source_text in shown_sources],
                [20 * mm, 150 * mm],
            )
        if report_data.report["failure_reason"]:
            story.append(Paragraph(
                safe_text(f"Report note: {report_data.report['failure_reason']}"), body_style
            ))

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(
        "Generated from stored claim records. Every amount was calculated by code, "
        "not by a language model.",
        styles["Italic"],
    ))
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title="Claim Decision Report").build(story)
    return buffer.getvalue()