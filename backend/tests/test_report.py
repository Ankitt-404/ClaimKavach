from types import SimpleNamespace

import pytest

from app.agents import report
from app.llm.client import LlmUnavailableError

SOURCES = [
    report.ReportSource("D1", "claimed_amount: 45000.00"),
    report.ReportSource("F2", "Flag repeat_claims: 2 earlier claims", True),
]


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    monkeypatch.setattr(report, "record_event", lambda *args: None)


def run_with_line(text, source_ids):
    response = report.ReportResponse(
        lines=[report.ReportLine(text=text, source_ids=source_ids)]
    )
    return report.run_report(None, "claim-1", SOURCES, lambda messages: response)


def test_sourced_line_is_accepted():
    result = run_with_line("The claimed amount is 45,000.", ["D1"])
    assert result.lines[0].text == "The claimed amount is 45,000."
    assert not result.used_fallback


def test_omitted_flag_is_added_by_code():
    result = run_with_line("The claimed amount is 45,000.", ["D1"])
    assert result.lines[-1].source_ids == ["F2"]


@pytest.mark.parametrize(
    "text, source_ids, expected_reason",
    [
        ("An accident happened.", [], "no_source"),
        ("An accident happened.", ["Z9"], "unknown_source"),
        ("The claimed amount is 54000.", ["D1"], "number_not_in_source"),
        ("I recommend approval.", ["D1"], "recommendation"),
    ],
)
def test_bad_line_is_rejected(text, source_ids, expected_reason):
    result = run_with_line(text, source_ids)
    assert result.rejected_lines[0]["rejection_reason"] == expected_reason
    assert result.used_fallback


def test_outage_returns_all_sources():
    def unavailable_model(messages):
        raise LlmUnavailableError("down")

    result = report.run_report(None, "claim-1", SOURCES, unavailable_model)
    assert [line.source_ids for line in result.lines] == [["D1"], ["F2"]]


def test_build_sources_marks_failed_checks_mandatory():
    failed_check = SimpleNamespace(name="licence", passed=False, reason="not valid")
    verification_report = SimpleNamespace(checks=(failed_check,))
    sources = report.build_sources({}, verification_report, ())
    assert sources[0].mandatory