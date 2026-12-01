# Student Performance Prediction System

A beginner-friendly full-stack project that compares two student performance reports from the same academic year. It gives subject-level trends, two illustrative ML estimates, and clear feedback.

## What it does

- Accepts two `.pdf`, `.docx`, `.csv`, `.png`, `.jpg`, `.jpeg`, or `.webp` reports from the same academic year.
- When `OPENAI_API_KEY` is configured, sends each document to a vision/document model that returns a strict JSON schema, then validates the result in code and retries once on validation failure.
- Falls back to safe manual review after a second failed validation; the system never saves an unvalidated AI extraction.
- Uses Linear Regression and Random Forest estimates, then averages them for a display estimate.
- Shows Bad (below 50), Average (50–74.9), or Good (75+) bands, plus changes from report 1 to report 2.

## Important limitation

The API trains both models on small, generated demonstration data at startup. It does **not** use real student outcomes, so its outputs are not validated forecasts and must not determine grades, admissions, or interventions. Replace `models()` in `backend/app/main.py` with ethically collected, representative training data and conduct proper evaluation before making predictive claims.

## Run locally

Requirements: Node 20+, Python 3.11+.

```bash
npm install
npm run dev
```

In a second terminal:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt pytest
export OPENAI_API_KEY="your_api_key_here"
uvicorn app.main:app --reload
```

Open the Vite URL, usually `http://localhost:5173`. Upload two reports, enter 12 study hours and 75 for the previous assignment, then review the extracted academic year and marks before analysis.

Run backend tests from `backend`:

```bash
pytest
```

## Report template

```text
Performance Report
Academic Year: 2025-2026

Mathematics | 72
Science | 68
```

Use the same subject names in both reports. With `OPENAI_API_KEY`, the API sends uploaded reports to the configured OpenAI model for schema-based extraction; do not enable this for student records unless you have the appropriate consent and privacy controls. The API validates score ranges, duplicate subjects, academic year, and any stated total before accepting results. It retries once on validation failure, then opens manual review. Without an API key, native-text PDFs, Word documents, and CSVs use local extraction; images use Tesseract OCR (`brew install tesseract` on macOS or `sudo apt-get install tesseract-ocr` on Debian/Ubuntu).

## Deploy the API (Render)

1. Push this project to GitHub, then create a Render **Blueprint** from the repository. It uses `backend/Dockerfile`, which installs Tesseract for image OCR.
2. If your host does not support Docker, deploy the Python API normally; PDF and CSV imports still work, while an image that cannot be read opens the manual review flow.
3. Copy the deployed API URL, for example `https://your-api.onrender.com`.
4. Set `OPENAI_API_KEY` and `ALLOWED_ORIGINS` in Render. For local and production origins, separate `ALLOWED_ORIGINS` values with a comma.

## Deploy the frontend (Vercel)

1. Import the GitHub repository into Vercel.
2. Keep the root directory at the repository root; Vercel detects Vite. Use `npm run build` and output directory `dist` if prompted.
3. Add environment variable `VITE_API_URL` with the Render API URL, with no trailing slash.
4. Redeploy. `vercel.json` ensures client-side routing works.

### Why deploy separately?

Vercel can run limited Python functions, but scikit-learn/numpy bundles may be too large or slow for serverless limits and cold starts. A small always-on/container Python service (Render, Railway, Fly.io) is a more dependable fit. The frontend remains fully Vercel deployable.
