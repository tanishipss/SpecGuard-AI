import json

import pytest

from backend.evaluation.dataset import load_verified_ids
from backend.evaluation.retrieval_metrics import DEFAULT_HIT_RATE_KS, aggregate_hit_rate, hit_at_k
from backend.evaluation.schemas import EvalQuestion


def make_question(question_id: str = "q1", gold: list[str] | None = None) -> EvalQuestion:
    return EvalQuestion(
        id=question_id,
        category="factual",
        question="What is the AMF?",
        release="Rel-17",
        expected_refusal=False,
        gold_sections=["23.501#6.2.1"] if gold is None else gold,
    )


def write_record(tmp_path, **entries):
    path = tmp_path / "gold_verification.json"
    path.write_text(json.dumps({"verified": entries}), encoding="utf-8")
    return path


def entry(gold, **overrides):
    return {"gold_sections": gold, "verified_by": "reviewer", "verified_on": "2026-12-27", **overrides}


@pytest.mark.parametrize(("k", "expected"), [(1, False), (2, False), (3, True), (10, True)])
def test_hit_at_k_respects_the_cutoff(k, expected):
    assert hit_at_k(["x", "y", "a"], ["a"], k) is expected


def test_hit_at_k_needs_only_one_of_several_gold_keys():
    assert hit_at_k(["a", "x"], ["a", "b"], 2) is True


def test_hit_at_k_on_empty_retrieval_is_a_miss():
    assert hit_at_k([], ["a"], 5) is False


def test_hit_at_k_does_not_match_a_child_or_parent_section():
    assert hit_at_k(["23.501#6.2.1.1", "23.501#6.2"], ["23.501#6.2.1"], 5) is False


@pytest.mark.parametrize(("gold", "k"), [([], 5), (["a"], 0), (["a"], -1)])
def test_hit_at_k_rejects_invalid_input(gold, k):
    with pytest.raises(ValueError):
        hit_at_k(["a"], gold, k)


def test_hit_rate_averages_over_questions_at_each_k():
    report = aggregate_hit_rate(
        [(["a"], ["a"], False), (["x", "a"], ["a"], False), (["x", "y"], ["a"], False)],
        ks=(1, 2),
    )

    assert report.hit_rates == {1: pytest.approx(1 / 3), 2: pytest.approx(2 / 3)}
    assert report.labeled_question_count == 3


def test_hit_rate_default_ks():
    report = aggregate_hit_rate([(["a"], ["a"], True)])

    assert tuple(report.hit_rates) == DEFAULT_HIT_RATE_KS


def test_unverified_labels_are_provisional_and_excluded_from_verified_rates():
    report = aggregate_hit_rate([(["a"], ["a"], False)], ks=(1,))

    assert report.provisional is True
    assert report.verified_hit_rates is None
    assert report.verified_question_count == 0


def test_verified_rates_use_only_verified_labels():
    report = aggregate_hit_rate([(["a"], ["a"], False), (["x"], ["a"], True)], ks=(1,))

    assert report.hit_rates == {1: 0.5}
    assert report.verified_hit_rates == {1: 0.0}
    assert (report.labeled_question_count, report.verified_question_count) == (2, 1)
    assert report.provisional is True


def test_hit_rate_is_authoritative_only_when_every_label_is_verified():
    assert aggregate_hit_rate([(["a"], ["a"], True)], ks=(1,)).provisional is False


def test_hit_rate_with_no_labeled_questions_reports_no_number():
    report = aggregate_hit_rate([])

    assert report.hit_rates is None
    assert report.verified_hit_rates is None
    assert report.provisional is True


def test_no_verification_file_means_nothing_is_verified(tmp_path):
    assert load_verified_ids([make_question()], tmp_path / "absent.json") == set()


def test_matching_entry_is_verified(tmp_path):
    path = write_record(tmp_path, q1=entry(["23.501#6.2.1"]))

    assert load_verified_ids([make_question()], path) == {"q1"}


def test_changing_a_label_invalidates_its_verification(tmp_path):
    path = write_record(tmp_path, q1=entry(["23.501#6.2.1"]))

    assert load_verified_ids([make_question(gold=["23.501#6.2.2"])], path) == set()


@pytest.mark.parametrize("missing", ["verified_by", "verified_on"])
def test_entry_without_reviewer_or_date_is_not_verified(tmp_path, missing):
    path = write_record(tmp_path, q1=entry(["23.501#6.2.1"], **{missing: ""}))

    assert load_verified_ids([make_question()], path) == set()
