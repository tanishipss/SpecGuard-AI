from collections.abc import Sequence

from backend.evaluation.schemas import HitRateReport, RetrievalMetrics

DEFAULT_HIT_RATE_KS = (1, 3, 5, 8)


def chunk_gold_key(spec_number: str, section: str) -> str:
    return f"{spec_number}#{section}"


def recall_at_k(retrieved_keys: list[str], gold_keys: list[str], k: int) -> float:
    if not gold_keys:
        raise ValueError("recall_at_k requires at least one gold key")
    hits = set(retrieved_keys[:k]) & set(gold_keys)
    return len(hits) / len(set(gold_keys))


def precision_at_k(retrieved_keys: list[str], gold_keys: list[str], k: int) -> float:
    top_k = retrieved_keys[:k]
    if not top_k:
        return 0.0
    hits = set(top_k) & set(gold_keys)
    return len(hits) / len(top_k)


def reciprocal_rank(retrieved_keys: list[str], gold_keys: list[str]) -> float:
    gold_set = set(gold_keys)
    for rank, key in enumerate(retrieved_keys, start=1):
        if key in gold_set:
            return 1.0 / rank
    return 0.0


def aggregate_retrieval_metrics(
    scored_pairs: list[tuple[list[str], list[str]]],
    k: int,
) -> RetrievalMetrics | None:
    """Average Recall@k / Precision@k / MRR over questions that have gold
    keys. `scored_pairs` is (retrieved_keys, gold_keys) per question;
    questions with empty gold_keys should already be filtered out by the
    caller — this only asserts that invariant.
    """
    if not scored_pairs:
        return None

    recalls, precisions, rrs = [], [], []
    for retrieved, gold in scored_pairs:
        if not gold:
            raise ValueError("aggregate_retrieval_metrics received a question with no gold keys")
        recalls.append(recall_at_k(retrieved, gold, k))
        precisions.append(precision_at_k(retrieved, gold, k))
        rrs.append(reciprocal_rank(retrieved, gold))

    n = len(scored_pairs)
    return RetrievalMetrics(
        recall_at_k=sum(recalls) / n,
        precision_at_k=sum(precisions) / n,
        mrr=sum(rrs) / n,
        k=k,
        scored_question_count=n,
    )


def hit_at_k(retrieved_keys: list[str], gold_keys: list[str], k: int) -> bool:
    """True if at least one gold key appears in the first k retrieved keys."""
    if not gold_keys:
        raise ValueError("hit_at_k requires at least one gold key")
    if k < 1:
        raise ValueError("hit_at_k requires k >= 1")
    return not set(gold_keys).isdisjoint(retrieved_keys[:k])


def _hit_rates(pairs: list[tuple[list[str], list[str]]], ks: Sequence[int]) -> dict[int, float] | None:
    if not pairs:
        return None
    return {k: sum(hit_at_k(retrieved, gold, k) for retrieved, gold in pairs) / len(pairs) for k in ks}


def aggregate_hit_rate(
    scored_questions: list[tuple[list[str], list[str], bool]],
    ks: Sequence[int] = DEFAULT_HIT_RATE_KS,
) -> HitRateReport:
    """Hit Rate@K over (retrieved_keys, gold_keys, labels_verified) per
    question. As with aggregate_retrieval_metrics, the caller filters out
    unlabeled questions: they are excluded, never scored as misses.
    """
    labeled = [(retrieved, gold) for retrieved, gold, _ in scored_questions]
    verified = [(retrieved, gold) for retrieved, gold, is_verified in scored_questions if is_verified]
    return HitRateReport(
        hit_rates=_hit_rates(labeled, ks),
        verified_hit_rates=_hit_rates(verified, ks),
        labeled_question_count=len(labeled),
        verified_question_count=len(verified),
        provisional=len(verified) < len(labeled) or not labeled,
    )
