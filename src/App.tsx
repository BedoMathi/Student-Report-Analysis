import { ChangeEvent, useState } from 'react';
import type { Analysis } from './types';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';
type ScoreRow = { subject: string; score: number | string };
type Draft = { academic_year: string; scores: ScoreRow[] };

function scoreClass(value: string) { return value.toLowerCase(); }
function emptyDraft(): Draft { return { academic_year: '', scores: [{ subject: '', score: '' }] }; }

export default function App() {
  const [reportOne, setReportOne] = useState<File | null>(null);
  const [reportTwo, setReportTwo] = useState<File | null>(null);
  const [studyHours, setStudyHours] = useState('12');
  const [assignment, setAssignment] = useState('75');
  const [draftOne, setDraftOne] = useState<Draft | null>(null);
  const [draftTwo, setDraftTwo] = useState<Draft | null>(null);
  const [result, setResult] = useState<Analysis | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const choose = (setter: (file: File | null) => void) => (event: ChangeEvent<HTMLInputElement>) => setter(event.target.files?.[0] ?? null);
  async function extract(file: File): Promise<Draft> {
    const data = new FormData(); data.append('report', file);
    const response = await fetch(`${API_URL}/extract-report`, { method: 'POST', body: data }); const body = await response.json();
    if (!response.ok) throw new Error(body.detail || 'Automatic extraction failed.');
    return body;
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setError(''); setResult(null);
    if (!reportOne || !reportTwo) { setError('Please upload both reports before continuing.'); return; }
    setLoading(true);
    const outcomes = await Promise.allSettled([extract(reportOne), extract(reportTwo)]);
    const failed = outcomes.flatMap((outcome, index) => outcome.status === 'rejected' ? [`Report ${index + 1}: ${outcome.reason instanceof Error ? outcome.reason.message : 'could not be read.'}`] : []);
    setDraftOne(outcomes[0].status === 'fulfilled' ? outcomes[0].value : emptyDraft());
    setDraftTwo(outcomes[1].status === 'fulfilled' ? outcomes[1].value : emptyDraft());
    if (failed.length) setError(`${failed.join(' ')} Please enter or correct its marks below.`);
    setLoading(false);
  }
  function updateDraft(setter: (draft: Draft) => void, draft: Draft, index: number, field: keyof ScoreRow, value: string) {
    setter({ ...draft, scores: draft.scores.map((row, rowIndex) => rowIndex === index ? { ...row, [field]: value } : row) });
  }
  async function analyzeConfirmed() {
    if (!draftOne || !draftTwo) return;
    setError(''); setLoading(true);
    const toReport = (draft: Draft) => ({ academic_year: draft.academic_year.trim(), scores: Object.fromEntries(draft.scores.filter(row => row.subject.trim()).map(row => [row.subject.trim(), Number(row.score)])) });
    try {
      const response = await fetch(`${API_URL}/analyze-confirmed`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ report_1: toReport(draftOne), report_2: toReport(draftTwo), study_hours_per_week: Number(studyHours), previous_assignment_score: Number(assignment) }) });
      const body = await response.json(); if (!response.ok) throw new Error(body.detail || 'We could not analyze these reports.');
      setResult(body); setDraftOne(null); setDraftTwo(null);
    } catch (requestError) { setError(requestError instanceof Error ? requestError.message : 'Something went wrong.'); }
    finally { setLoading(false); }
  }
  return <main>
    <section className="hero"><div><p className="eyebrow">LEARNING PROJECT · DEMO PREDICTIONS</p><h1>Understand progress,<br/><em>subject by subject.</em></h1><p className="lead">Import almost any report, confirm what was detected, and explore transparent educational estimates.</p></div><div className="hero-card"><span>How it works</span><b>01</b><p>Import report files</p><b>02</b><p>Confirm extracted marks</p><b>03</b><p>Explore the trend</p></div></section>
    <section className="panel"><div className="panel-heading"><div><p className="eyebrow">INPUT</p><h2>Student learning snapshot</h2></div><span className="format-note">PDF · Image · CSV · Word</span></div>
      <form onSubmit={submit}>
        <div className="uploads"><Upload label="Report 1" hint="Earlier report · PDF, image, CSV, or Word" file={reportOne} onChange={choose(setReportOne)} /><Upload label="Report 2" hint="Later report · Same year" file={reportTwo} onChange={choose(setReportTwo)} /></div>
        <div className="fields"><label>Study hours per week<input required min="0" max="80" step="0.5" type="number" value={studyHours} onChange={event => setStudyHours(event.target.value)} /></label><label>Previous assignment score (%)<input required min="0" max="100" step="0.1" type="number" value={assignment} onChange={event => setAssignment(event.target.value)} /></label></div>
        <button className="primary" disabled={loading}>{loading ? 'Reading reports…' : 'Extract marks →'}</button>
      </form>
    </section>
    {error && <div className="error" role="alert">{error}</div>}
    {draftOne && draftTwo && <section className="review"><div className="panel-heading"><div><p className="eyebrow">REVIEW REQUIRED</p><h2>Confirm extracted marks</h2></div><span className="format-note">Edit anything that looks wrong</span></div><p className="review-intro">Different school templates can be interpreted differently. Check both reports before creating predictions.</p><div className="review-grid"><ReviewCard title="Report 1" draft={draftOne} setDraft={setDraftOne} updateDraft={updateDraft} /><ReviewCard title="Report 2" draft={draftTwo} setDraft={setDraftTwo} updateDraft={updateDraft} /></div><button className="primary" disabled={loading} onClick={analyzeConfirmed}>{loading ? 'Analyzing…' : 'Confirm marks and analyze →'}</button></section>}
    {result && <Results result={result} />}
    <section className="notice"><strong>Important:</strong> OCR and automatic extraction can make mistakes. Always confirm marks before analysis. Predictions use generated demonstration data and must not be used for high-stakes academic decisions.</section>
  </main>;
}

function Upload({ label, hint, file, onChange }: { label: string; hint: string; file: File | null; onChange: (event: ChangeEvent<HTMLInputElement>) => void }) { return <label className="upload"><input accept="application/pdf,.pdf,.csv,text/csv,image/png,image/jpeg,image/webp,.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" type="file" onChange={onChange}/><span className="upload-icon">↑</span><strong>{file?.name || label}</strong><small>{file ? `${(file.size / 1024).toFixed(1)} KB selected` : hint}</small></label>; }
function ReviewCard({ title, draft, setDraft, updateDraft }: { title: string; draft: Draft; setDraft: (draft: Draft) => void; updateDraft: (setter: (draft: Draft) => void, draft: Draft, index: number, field: keyof ScoreRow, value: string) => void }) { return <article className="review-card"><h3>{title}</h3><label>Academic year<input value={draft.academic_year} placeholder="2025-2026" onChange={event => setDraft({ ...draft, academic_year: event.target.value })}/></label><div className="row-heading"><span>Subject</span><span>Score / 100</span></div>{draft.scores.map((row, index) => <div className="score-row" key={index}><input aria-label={`${title} subject ${index + 1}`} value={row.subject} placeholder="Subject" onChange={event => updateDraft(setDraft, draft, index, 'subject', event.target.value)} /><input aria-label={`${title} score ${index + 1}`} value={row.score} type="number" min="0" max="100" placeholder="Score" onChange={event => updateDraft(setDraft, draft, index, 'score', event.target.value)} /><button type="button" className="remove" onClick={() => setDraft({ ...draft, scores: draft.scores.filter((_, rowIndex) => rowIndex !== index) })}>×</button></div>)}<button type="button" className="text-button" onClick={() => setDraft({ ...draft, scores: [...draft.scores, { subject: '', score: '' }] })}>+ Add subject</button></article> }
function Results({ result }: { result: Analysis }) { const overall = result.summary; return <section className="results"><div className="result-header"><div><p className="eyebrow">ANALYSIS · {result.academic_year}</p><h2>Your progress report</h2></div><span className={`badge ${scoreClass(overall.classification)}`}>{overall.classification}</span></div><div className="summary-grid"><article><span>Current average</span><b>{overall.report_2_average}%</b><small>{overall.change >= 0 ? '+' : ''}{overall.change}% vs. report 1</small></article><article><span>Predicted next score</span><b>{overall.predicted_overall_score}%</b><small>average of both models</small></article><article className="feedback"><span>Overall feedback</span><p>{overall.feedback}</p></article></div><h3>Subject detail</h3><div className="table-wrap"><table><thead><tr><th>Subject</th><th>Report 1</th><th>Report 2</th><th>Change</th><th>Linear</th><th>Forest</th><th>Estimate</th><th>Band</th></tr></thead><tbody>{result.subjects.map(subject => <tr key={subject.subject}><td><strong>{subject.subject}</strong><small>{subject.feedback}</small></td><td>{subject.report_1_score}%</td><td>{subject.report_2_score}%</td><td className={subject.change >= 0 ? 'up' : 'down'}>{subject.change >= 0 ? '+' : ''}{subject.change}%</td><td>{subject.linear_regression_prediction}%</td><td>{subject.random_forest_prediction}%</td><td><strong>{subject.predicted_score}%</strong></td><td><span className={`badge ${scoreClass(subject.classification)}`}>{subject.classification}</span></td></tr>)}</tbody></table></div><div className="trend"><h3>Improvement and decline notes</h3>{result.trend_report.map(note => <p key={note}>• {note}</p>)}</div><p className="model-note">{result.model_note}</p></section>; }
