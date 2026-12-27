"""Reproducible benchmark over the persistent evaluation service.

    python -m backend.evaluation.benchmark                      # retrieval only, no LLM calls
    python -m backend.evaluation.benchmark --repeat 2           # also check retrieval repeats exactly
    python -m backend.evaluation.benchmark --mode full --limit 5

Writes a new JSON report under data/benchmarks/ and never overwrites one. The
runs also appear in the app's run history. Do not start the API server while
this is running: startup would mark the benchmark's run as interrupted.
"""

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import inspect, select

from backend.db import SessionLocal
from backend.evaluation import service
from backend.evaluation.dataset import DEFAULT_DATASET_PATH, REPO_ROOT, load_dataset
from backend.models import EvaluationResult, EvaluationRun

DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "benchmarks"


def run_benchmark(
    session_factory: service.SessionFactory,
    *,
    variant_names: list[str],
    mode: str = "retrieval_only",
    repeat: int = 1,
    limit: int | None = None,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    llm_client=None,
    dataset_path: Path | None = None,
) -> tuple[Path, dict]:
    path = dataset_path or DEFAULT_DATASET_PATH
    question_ids = [q.id for q in load_dataset(path)][:limit]
    runs = []
    for variant in variant_names:
        for attempt in range(1, repeat + 1):
            with session_factory() as db:
                run_id = service.create_run(
                    db,
                    name=f"benchmark {variant} {attempt}/{repeat}",
                    variant=variant,
                    mode=mode,
                    question_ids=question_ids,
                    dataset_path=path,
                ).id
            service.execute_run(session_factory, run_id, llm_client=llm_client, dataset_path=path)
            runs.append(_export(session_factory, run_id, attempt))

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        # False whenever a figure rests on labels nobody has checked.
        "authoritative": all(
            r["status"] == "completed"
            and r["summary"]["cases"]["error"] == 0
            and not r["summary"]["retrieval"]["provisional"]
            for r in runs
        ),
        "reproducibility": {name: _compare([r for r in runs if r["variant"] == name]) for name in variant_names},
        "runs": runs,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"benchmark-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.json"
    with target.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return target, report


def _export(session_factory, run_id, attempt: int) -> dict:
    with session_factory() as db:
        run = db.get(EvaluationRun, run_id)
        results = db.scalars(
            select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.question_id)
        ).all()
        return {
            "run_id": str(run.id),
            "variant": run.variant,
            "mode": run.mode,
            "attempt": attempt,
            "status": run.status,
            "error": run.error,
            "dataset_hash": run.dataset_hash,
            "config": run.config,
            "corpus": run.corpus_snapshot,
            "summary": run.summary,
            "cases": [
                {
                    "question_id": r.question_id,
                    "status": r.status,
                    "retrieved_chunk_ids": [c["chunk_id"] for c in r.retrieved],
                    "retrieved_keys": (r.metrics or {}).get("retrieved_keys"),
                    "refused": r.refused,
                }
                for r in results
            ],
        }


def _compare(runs: list[dict]) -> dict:
    """Whether every repeat retrieved the same chunks in the same order. None
    when there is nothing to compare."""
    if len(runs) < 2 or any(r["status"] != "completed" for r in runs):
        return {"repeats": len(runs), "retrieval_identical": None, "differing_question_ids": []}
    seen: dict[str, set] = {}
    for run in runs:
        for case in run["cases"]:
            seen.setdefault(case["question_id"], set()).add(tuple(case["retrieved_chunk_ids"]))
    differing = sorted(qid for qid, orderings in seen.items() if len(orderings) > 1)
    return {"repeats": len(runs), "retrieval_identical": not differing, "differing_question_ids": differing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--variants", nargs="+", choices=service.VARIANT_NAMES, default=list(service.VARIANT_NAMES))
    parser.add_argument("--mode", choices=service.MODES, default="retrieval_only")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions")
    args = parser.parse_args(argv)
    if args.repeat < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--repeat and --limit must be at least 1")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        with SessionLocal() as db:
            if not inspect(db.connection()).has_table(EvaluationRun.__tablename__):
                print("Evaluation tables are missing. Run `alembic upgrade head`.", file=sys.stderr)
                return 2
        target, report = run_benchmark(
            SessionLocal, variant_names=args.variants, mode=args.mode, repeat=args.repeat, limit=args.limit
        )
    except service.EvaluationError as exc:
        print(f"Benchmark not run: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - usually the database being unreachable
        print(f"Benchmark failed: {type(exc).__name__}: {str(exc).splitlines()[0]}", file=sys.stderr)
        return 2

    print(f"Report: {target}")
    for run in report["runs"]:
        retrieval = run["summary"]["retrieval"]
        print(f"  {run['variant']} #{run['attempt']}: {run['status']}, Hit Rate {retrieval['hit_rates']}")
    if not report["authoritative"]:
        print("NOT AUTHORITATIVE: unverified labels, errors or an unfinished run.")
    return 0 if all(r["status"] == "completed" for r in report["runs"]) else 1


if __name__ == "__main__":
    sys.exit(main())
