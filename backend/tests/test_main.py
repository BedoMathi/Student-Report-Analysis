import pytest

from app.main import ExtractedData, parse_by_meaning, report_from_extraction


REPORT_TEXT = """Student: Aarav Sharma
Session: 2025-26
English 68 B Reads well
Mathematics 62 C+ Understands basics
Science 70 B Good in practicals
Social Science 66 B- Needs analytical answers
Hindi 72 B+ Strong comprehension
Computer Science 75 B+ Shows interest
Overall 413 / 600
"""


def test_extracts_marks_from_narrative_rows():
    data = parse_by_meaning(REPORT_TEXT)
    report = report_from_extraction(REPORT_TEXT, data)
    assert report.academic_year == "2025-2026"
    assert report.scores["Mathematics"] == 62
    assert len(report.scores) == 6


def test_matches_aliases_and_stacked_cells():
    text = "Academic Year: 2025-2026\nEng\n68\nMaths\n70\nSST\n72"
    report = report_from_extraction(text, parse_by_meaning(text))
    assert report.scores == {"English": 68.0, "Mathematics": 70.0, "Social Science": 72.0}


def test_normalizes_marks_with_non_100_maximum():
    text = "Academic Year: 2025-2026\nEnglish 40/50\nMathematics 45/50"
    report = report_from_extraction(text, parse_by_meaning(text))
    assert report.scores == {"English": 80.0, "Mathematics": 90.0}


def test_rejects_a_bad_printed_total():
    data = ExtractedData({"English": (60, 100), "Mathematics": (70, 100)}, 100, 200)
    with pytest.raises(ValueError, match="do not add up"):
        report_from_extraction("Session: 2025-2026", data)
