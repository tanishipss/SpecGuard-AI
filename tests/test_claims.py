import pytest

from backend.evaluation.claims import ClaimJudgeError, assess_claims, citation_status, quote_in_sources, split_claims
from backend.generation.prompts import REFUSAL_TEXT
from backend.retrieval.schemas import RetrievedChunk


def chunk(source_id: str, content: str) -> RetrievedChunk:
    return RetrievedChunk(
        "c", "d", "23.501", "Rel-17", "6.2.1", None, "AMF", 1, 2, content, None, source_id=source_id
    )


CHUNKS = [chunk("SRC-001", "The AMF handles\nregistration management."), chunk("SRC-002", "The SMF manages sessions.")]


class Judge:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, *a):
        raise NotImplementedError

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def verdict(position, value="supported", ids=("SRC-001",), quote="handles registration management"):
    return {"position": position, "verdict": value, "supporting_source_ids": list(ids),
            "evidence_quote": quote, "rationale": "because"}  # fmt: skip


def texts(answer):
    return [(c.text, c.cited_source_ids) for c in split_claims(answer)]


def test_splits_sentences_and_list_items_with_their_citations():
    answer = "The AMF registers UEs [SRC-001]. It also pages them [SRC-002].\n\n- **Sessions** use the SMF [SRC-001, SRC-002]."

    assert texts(answer) == [
        ("The AMF registers UEs.", ["SRC-001"]),
        ("It also pages them.", ["SRC-002"]),
        ("Sessions use the SMF.", ["SRC-001", "SRC-002"]),
    ]


def test_citation_after_the_full_stop_belongs_to_the_previous_sentence():
    assert texts("The AMF registers UEs. [SRC-001] It pages them. [SRC-002]") == [
        ("The AMF registers UEs.", ["SRC-001"]),
        ("It pages them.", ["SRC-002"]),
    ]


def test_abbreviations_and_spec_numbers_do_not_split_a_sentence():
    assert len(split_claims("Some functions, e.g. The AMF, are defined in TS 23.501 [SRC-001].")) == 1


def test_headings_and_uncited_lead_ins_are_not_claims():
    answer = "## Steps\nThe steps are:\n1. The UE sends a request [SRC-001]."

    assert texts(answer) == [("The UE sends a request.", ["SRC-001"])]


def test_the_refusal_message_has_no_claims():
    assert split_claims(REFUSAL_TEXT) == []


@pytest.mark.parametrize(
    ("cited", "expected"), [([], "uncited"), (["SRC-001"], "valid"), (["SRC-001", "SRC-009"], "unknown_id")]
)
def test_citation_status(cited, expected):
    assert citation_status(cited, {"SRC-001"}) == expected


def test_quote_matching_ignores_case_and_wrapping_but_not_wording():
    assert quote_in_sources('"THE AMF handles registration management."', [CHUNKS[0].content])
    assert not quote_in_sources("The AMF handles mobility", [CHUNKS[0].content])
    assert not quote_in_sources("...", [CHUNKS[0].content])


def test_assessment_combines_model_verdicts_with_code_checks():
    judge = Judge({"claims": [verdict(0), verdict(1, "unsupported", ids=(), quote="")]})

    first, second = assess_claims(judge, "The AMF registers UEs [SRC-001]. It flies [SRC-009].", CHUNKS)

    assert (first.verdict, first.citation_status, first.quote_verified) == ("supported", "valid", True)
    assert (second.verdict, second.citation_status, second.quote_verified) == ("unsupported", "unknown_id", None)
    assert "1. It flies." in judge.prompts[0]


def test_a_quote_from_a_source_the_judge_did_not_name_is_unverified():
    [assessment] = assess_claims(Judge({"claims": [verdict(0, ids=["SRC-002"])]}), "A claim [SRC-002].", CHUNKS)

    assert assessment.quote_verified is False


def test_invented_source_ids_are_dropped():
    [assessment] = assess_claims(Judge({"claims": [verdict(0, ids=["SRC-999"])]}), "A claim.", CHUNKS)

    assert assessment.supporting_source_ids == []
    assert assessment.citation_status == "uncited"


@pytest.mark.parametrize("entries", [[], [{"position": 0, "verdict": "true"}]])
def test_a_claim_the_judge_skips_or_garbles_is_an_error(entries):
    [assessment] = assess_claims(Judge({"claims": entries}), "A claim [SRC-001].", CHUNKS)

    assert assessment.verdict == "error"


@pytest.mark.parametrize("reply", [RuntimeError("429"), {"verdict": "pass"}, []])
def test_an_unusable_reply_raises_instead_of_inventing_verdicts(reply):
    with pytest.raises(ClaimJudgeError):
        assess_claims(Judge(reply), "A claim [SRC-001].", CHUNKS)


def test_no_claims_means_no_model_call():
    judge = Judge(RuntimeError("must not be called"))

    assert assess_claims(judge, REFUSAL_TEXT, CHUNKS) == []
    assert judge.prompts == []
