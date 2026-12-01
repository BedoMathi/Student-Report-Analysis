from __future__ import annotations

import csv
import io
import json
import os
import re
from dataclasses import dataclass
from typing import Any

import fitz
import numpy as np
import ollama
import pytesseract
from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel, Field
from pytesseract import TesseractNotFoundError
from rapidfuzz import fuzz, process
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

app = FastAPI(title="Student Performance Prediction API", version="3.0.0")
allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
WORD_EXTENSIONS = (".docx",)
SUBJECTS = {
    "English": ["english", "eng"],
    "Mathematics": ["mathematics", "maths", "math"],
    "Science": ["science", "sci", "general science"],
    "Social Science": ["social science", "social studies", "sst"],
    "Hindi": ["hindi"],
    "Computer Science": ["computer science", "computer", "informatics"],
    "Physics": ["physics"],
    "Chemistry": ["chemistry"],
    "Biology": ["biology"],
    "History": ["history"],
    "Geography": ["geography"],
    "Economics": ["economics"],
    "Accountancy": ["accountancy", "accounts"],
    "Business Studies": ["business studies", "business"],
}
ALIASES = {alias: subject for subject, aliases in SUBJECTS.items() for alias in aliases}
SUBJECT_PATTERN = re.compile(r"^(" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")\b", re.IGNORECASE)
NUMBER_PATTERN = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d+)?)(?:\s*/\s*(\d{1,3}(?:\.\d+)?))?(?![\w.])")


@dataclass(frozen=True)
class Report:
    academic_year: str
    scores: dict[str, float]


@dataclass(frozen=True)
class ExtractedData:
    subjects: dict[str, tuple[float, float]]
    printed_total: float | None
    maximum_total: float | None


class ConfirmedReport(BaseModel):
    academic_year: str = Field(min_length=4, max_length=20)
    scores: dict[str, float]


class ConfirmedAnalysis(BaseModel):
    report_1: ConfirmedReport
    report_2: ConfirmedReport
    study_hours_per_week: float = Field(ge=0, le=80)
    previous_assignment_score: float = Field(ge=0, le=100)


def normalize_academic_year(text: str) -> str:
    match = re.search(r"(?:(?:academic\s*)?(?:year|session)|term)\s*[:#-]?\s*((?:19|20)\d{2})\s*(?:[-/–—]|\bto\b)\s*((?:(?:19|20))?\d{2})", text, re.I)
    match = match or re.search(r"\b((?:19|20)\d{2})\s*(?:[-/–—]|\bto\b)\s*((?:(?:19|20))?\d{2})\b", text, re.I)
    if not match:
        raise ValueError("Could not find an academic year. Add it during manual review.")
    start, end = match.group(1), match.group(2)
    return f"{start}-{end if len(end) == 4 else start[:2] + end}"


def ocr_image(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(image)
    except TesseractNotFoundError as error:
        raise ValueError("Tesseract OCR is not installed. Install it or complete manual review.") from error


def get_text(content: bytes, filename: str) -> str:
    filename = filename.lower()
    if filename.endswith(".pdf"):
        try:
            document = fitz.open(stream=content, filetype="pdf")
            text = "\n".join(page.get_text() for page in document)
            if len(text.strip()) > 50:
                return text
            pages = []
            for page in document:
                pixmap = page.get_pixmap(dpi=300)
                mode = "RGBA" if pixmap.alpha else "RGB"
                image = Image.frombytes(mode, [pixmap.width, pixmap.height], pixmap.samples)
                pages.append(ocr_image(image.convert("RGB")))
            return "\n".join(pages)
        except ValueError:
            raise
        except Exception as error:
            raise ValueError("This PDF could not be read.") from error
    if filename.endswith(".docx"):
        try:
            document = Document(io.BytesIO(content))
            text = "\n".join(paragraph.text for paragraph in document.paragraphs)
            return text + "\n" + "\n".join(" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
        except Exception as error:
            raise ValueError("This Word document could not be read.") from error
    if filename.endswith(IMAGE_EXTENSIONS):
        try:
            return ocr_image(Image.open(io.BytesIO(content)))
        except ValueError:
            raise
        except Exception as error:
            raise ValueError("This image could not be read.") from error
    raise ValueError("Upload a PDF, image, CSV, or Word document.")


def match_subject(line: str) -> tuple[str | None, str | None]:
    match = SUBJECT_PATTERN.match(line.strip())
    if match:
        return ALIASES[match.group(1).casefold()], line[match.end():]
    words = line.split()
    for size in (3, 2, 1):
        if len(words) < size:
            continue
        hit = process.extractOne(" ".join(words[:size]).casefold(), ALIASES.keys(), scorer=fuzz.ratio, score_cutoff=86)
        if hit:
            return ALIASES[hit[0]], " ".join(words[size:])
    return None, None


def parse_by_meaning(text: str) -> ExtractedData:
    marks: dict[str, tuple[float, float]] = {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        subject, remaining = match_subject(line)
        if not subject or subject in marks:
            continue
        remaining = re.sub(r"class\s*avg\w*\s*\d+(?:\.\d+)?", "", remaining or "", flags=re.I)
        value = NUMBER_PATTERN.search(remaining)
        if value is None and index + 1 < len(lines):
            value = NUMBER_PATTERN.fullmatch(lines[index + 1])
        if value:
            mark, maximum = float(value.group(1)), float(value.group(2) or 100)
            if 0 <= mark <= maximum and maximum > 0:
                marks[subject] = (mark, maximum)
    total = re.search(r"(?i)(?:overall|total)[^\d]{0,35}(\d{2,4}(?:\.\d+)?)\s*/\s*(\d{2,4}(?:\.\d+)?)", text)
    return ExtractedData(marks, float(total.group(1)) if total else None, float(total.group(2)) if total else None)


def validate_extraction(data: ExtractedData) -> None:
    if len(data.subjects) < 2:
        raise ValueError("Automatic extraction found fewer than two subjects.")
    if data.printed_total is not None and data.maximum_total == sum(maximum for _, maximum in data.subjects.values()):
        calculated = sum(mark for mark, _ in data.subjects.values())
        if abs(calculated - data.printed_total) > 1:
            raise ValueError("Extracted marks do not add up to the printed total.")


def report_from_extraction(text: str, data: ExtractedData) -> Report:
    validate_extraction(data)
    return Report(normalize_academic_year(text), {subject: round(mark / maximum * 100, 1) for subject, (mark, maximum) in data.subjects.items()})


def local_llm_extract(text: str) -> ExtractedData:
    prompt = """Extract this student report as JSON only. Use keys subjects (object mapping subject to {marks, max}), printed_total, and maximum_total. Exclude attendance, rank, overall grade, and comments. Use null for missing totals. Do not guess.\n\n""" + text
    response = ollama.chat(model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"), format="json", messages=[{"role": "user", "content": prompt}])
    payload: dict[str, Any] = json.loads(response["message"]["content"])
    subjects = payload.get("subjects", {})
    if not isinstance(subjects, dict):
        raise ValueError("Local model returned invalid subjects.")
    marks: dict[str, tuple[float, float]] = {}
    for subject, value in subjects.items():
        if not isinstance(value, dict):
            continue
        marks[str(subject)] = (float(value["marks"]), float(value.get("max", 100)))
    return ExtractedData(marks, payload.get("printed_total"), payload.get("maximum_total"))


def parse_csv_report(content: bytes) -> Report:
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    if not rows:
        raise ValueError("The CSV is empty.")
    headers = {str(key).strip().casefold(): key for key in rows[0] if key}
    subject_key = next((headers[name] for name in ("subject", "course", "subject name") if name in headers), None)
    score_key = next((headers[name] for name in ("score", "marks", "mark", "percentage") if name in headers), None)
    if not subject_key or not score_key:
        raise ValueError("CSV needs subject and score columns.")
    scores = {str(row[subject_key]).strip(): float(str(row[score_key]).replace("%", "")) for row in rows}
    return Report(normalize_academic_year(" ".join(str(value) for value in rows[0].values())), scores)


def parse_report(content: bytes, filename: str | None) -> Report:
    filename = filename or ""
    if filename.lower().endswith(".csv"):
        return parse_csv_report(content)
    text = get_text(content, filename)
    try:
        return report_from_extraction(text, parse_by_meaning(text))
    except ValueError:
        try:
            return report_from_extraction(text, local_llm_extract(text))
        except Exception as error:
            raise ValueError("Automatic extraction needs manual review. Install and run Ollama for local LLM fallback.") from error


def models() -> tuple[LinearRegression, RandomForestRegressor]:
    rng = np.random.default_rng(41); rows = []
    for _ in range(600):
        first, second, hours, assignment = rng.uniform(35, 95), rng.uniform(35, 95), rng.uniform(0, 30), rng.uniform(30, 100)
        rows.append(([first, second, hours, assignment], np.clip(.2 * first + .45 * second + .14 * hours + .21 * assignment + rng.normal(0, 4), 0, 100)))
    features, target = zip(*rows)
    return LinearRegression().fit(features, target), RandomForestRegressor(n_estimators=80, random_state=41, min_samples_leaf=3).fit(features, target)


LINEAR, FOREST = models()
def band(score: float) -> str: return "Good" if score >= 75 else "Average" if score >= 50 else "Bad"
def feedback(score: float, change: float) -> str:
    return f"This subject is {'improving' if change >= 3 else 'declining' if change <= -3 else 'steady'} and shows {'strong foundations' if score >= 75 else 'a developing foundation' if score >= 50 else 'a priority for extra support'}."


def analyze_reports(first: Report, second: Report, study_hours: float, assignment_score: float) -> dict:
    if first.academic_year != second.academic_year:
        raise ValueError("Both reports must be from the same academic year.")
    first_names, second_names = {name.casefold(): name for name in first.scores}, {name.casefold(): name for name in second.scores}
    if set(first_names) != set(second_names):
        raise ValueError("Both reports must contain the same subject names. Correct them in review before continuing.")
    subjects = []
    for normalized in sorted(first_names):
        subject, second_subject = first_names[normalized], second_names[normalized]
        score_1, score_2 = first.scores[subject], second.scores[second_subject]
        linear, forest = (float(model.predict([[score_1, score_2, study_hours, assignment_score]])[0]) for model in (LINEAR, FOREST))
        prediction, change = round(np.clip((linear + forest) / 2, 0, 100), 1), round(score_2 - score_1, 1)
        subjects.append({"subject": subject, "report_1_score": score_1, "report_2_score": score_2, "change": change, "linear_regression_prediction": round(linear, 1), "random_forest_prediction": round(forest, 1), "predicted_score": prediction, "classification": band(prediction), "feedback": feedback(score_2, change)})
    average_1, average_2 = round(float(np.mean(list(first.scores.values()))), 1), round(float(np.mean(list(second.scores.values()))), 1)
    overall, change = round(float(np.mean([item["predicted_score"] for item in subjects])), 1), round(average_2 - average_1, 1)
    return {"academic_year": first.academic_year, "summary": {"report_1_average": average_1, "report_2_average": average_2, "change": change, "predicted_overall_score": overall, "classification": band(overall), "feedback": feedback(average_2, change)}, "subjects": subjects, "trend_report": [f"Overall average changed by {change:+.1f} points.", f"Strongest improvement: {max(subjects, key=lambda item: item['change'])['subject']}.", f"Priority for review: {min(subjects, key=lambda item: item['change'])['subject']}."], "model_note": "Estimates use synthetic demonstration data and are not validated future-grade predictions."}


@app.get("/health")
def health() -> dict[str, str]: return {"status": "ok"}


@app.post("/extract-report")
async def extract_report(report: UploadFile = File(...)) -> dict:
    try:
        parsed = parse_report(await report.read(), report.filename)
        return {"academic_year": parsed.academic_year, "scores": [{"subject": subject, "score": score} for subject, score in parsed.scores.items()], "source": os.path.splitext(report.filename or "")[1].lstrip("."), "review_required": True}
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/analyze-confirmed")
def analyze_confirmed(request: ConfirmedAnalysis) -> dict:
    try:
        first, second = Report(request.report_1.academic_year, request.report_1.scores), Report(request.report_2.academic_year, request.report_2.scores)
        if len(first.scores) < 2 or len(second.scores) < 2 or any(not 0 <= score <= 100 for score in [*first.scores.values(), *second.scores.values()]): raise ValueError("Enter at least two subjects with scores from 0 to 100.")
        return analyze_reports(first, second, request.study_hours_per_week, request.previous_assignment_score)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/analyze")
async def analyze(report_1: UploadFile = File(...), report_2: UploadFile = File(...), study_hours_per_week: float = Form(...), previous_assignment_score: float = Form(...)) -> dict:
    try:
        return analyze_reports(parse_report(await report_1.read(), report_1.filename), parse_report(await report_2.read(), report_2.filename), study_hours_per_week, previous_assignment_score)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
