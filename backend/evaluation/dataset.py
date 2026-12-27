import json
from dataclasses import asdict
from pathlib import Path

from backend.evaluation.schemas import EvalCaseResult, EvalQuestion, EvalRunResult

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_PATH = REPO_ROOT / "evaluation" / "dataset.json"
DEFAULT_RESULTS_PATH = REPO_ROOT / "evaluation" / "results.json"
DEFAULT_VERIFICATION_PATH = REPO_ROOT / "evaluation" / "gold_verification.json"


def load_dataset(path: Path | None = None) -> list[EvalQuestion]:
    path = path or DEFAULT_DATASET_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        EvalQuestion(
            id=q["id"],
            category=q["category"],
            question=q["question"],
            release=q.get("release"),
            expected_refusal=q["expected_refusal"],
            gold_sections=q.get("gold_sections", []),
            ground_truth=q.get("ground_truth"),
        )
        for q in data["questions"]
    ]


def load_verified_ids(questions: list[EvalQuestion], path: Path | None = None) -> set[str]:
    """Ids of questions whose current gold_sections a person has checked
    against the specification.

    The record is kept apart from dataset.json so verifying never rewrites a
    label. Each entry stores the sections that were checked, so editing a
    label afterwards makes it unverified again. No file means nothing is
    verified.
    """
    path = path or DEFAULT_VERIFICATION_PATH
    if not path.exists():
        return set()

    entries = json.loads(path.read_text(encoding="utf-8"))["verified"]
    verified: set[str] = set()
    for question in questions:
        entry = entries.get(question.id)
        if not entry or not question.gold_sections:
            continue
        if not entry.get("verified_by") or not entry.get("verified_on"):
            continue
        if set(entry.get("gold_sections", [])) == set(question.gold_sections):
            verified.add(question.id)
    return verified


def save_results(runs: list[EvalRunResult], path: Path | None = None) -> None:
    path = path or DEFAULT_RESULTS_PATH
    payload = {
        "variants": [
            {
                "variant_name": run.variant_name,
                "generation_metrics": asdict(run.generation_metrics),
                "retrieval_metrics": asdict(run.retrieval_metrics) if run.retrieval_metrics else None,
                "cases": [asdict(c) for c in run.cases],
            }
            for run in runs
        ]
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def cases_to_dicts(cases: list[EvalCaseResult]) -> list[dict]:
    return [asdict(c) for c in cases]
