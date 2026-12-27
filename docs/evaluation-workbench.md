# Evaluation and Evidence Workbench

## Setup

```bash
python -m venv .venv                 # Python 3.11
.venv/Scripts/pip install -r requirements-dev.txt
alembic upgrade head                 # adds migration 0005
cd frontend && npm ci
```

## Use

- **App:** Evaluation → Run history. "Retrieval only" makes no LLM calls.
- **Claim check:** open a result from a full run and select *Check claims*.
- **Benchmark:** `python -m backend.evaluation.benchmark --repeat 2`
  (reports go to `data/benchmarks/`).

## Reading the numbers

- **Hit Rate@K:** share of labeled questions with at least one gold section in
  the top K. Exact `spec#section` match. Unlabeled questions are excluded.
- **Provisional:** some labels behind the figure are unverified. See
  [gold_label_review.md](gold_label_review.md).
- **Errors** (quota, API, judge failure) are never counted as refusals or
  hallucinations.
- **Claim verdicts** are model judgments. Claim splitting, citation existence
  and quote matching are checked by code.
- The `full_system` hallucination rate re-asks the same model that approved the
  answer, so treat it as optimistic.

## Limits

One server process is assumed: background runs live inside it. Any signed-in
user can start runs, including full runs that use Gemini quota.
