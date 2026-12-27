# Gold label review: AI review, not yet checked by a person

Clauses were read straight from the PDFs in `docs/specs` (TS 23.501 v17.15,
TS 23.502 v17.15, TS 23.503 v17.11), not through the retriever. Nothing in
`dataset.json` was changed.

Seven labels are recorded as verified in `evaluation/gold_verification.json`,
with an AI named as reviewer. For those, the full clauses were read. The tables
below come from a first pass over only the opening of each clause.

## Likely wrong (5)

| ID | Current label | What the clause is about | Candidate to check |
|---|---|---|---|
| q001 (AMF's function) | 23.502#4.2.1 | Introduces connection, registration and mobility procedures | 23.501#6.2.1 "AMF" |
| q003 (what is a PDU Session) | 23.501#5.6.9.1 | Session and service continuity (SSC) modes | 23.501#5.6.1 "Overview" |
| q012 (PDU session establishment, UE/AMF/SMF) | 23.502#4.4.1.2 | N4 session setup between SMF and UPF only | 23.502#4.3.2.2.1 |
| q023 (non-roaming vs home-routed) | 23.501#4.2.8.1, #4.3.3.2 | Non-3GPP access concepts; EPC interworking over non-3GPP access | 23.501#4.2.3 and #4.2.4 |
| q029 (slice selection and AMF/SMF selection at registration) | 23.502#4.3.2.2.3.2 | A short home-routed SMF selection note pointing elsewhere | Needs a reviewer's choice; start at 23.502#4.3.2.2.3 and 23.501#5.15.5 (the latter not read) |

## One of two labels wrong (2)

| ID | Keep | Replace | Candidate to check |
|---|---|---|---|
| q018 (SMF selects a UPF) | 23.501#6.3.3.1 | 23.502#4.23.2, which is about I-SMF selection | 23.501#6.3.3 subclauses (not read) |
| q022 (PDU session vs QoS flow) | 23.501#5.7.1.1 | 23.501#5.6.9.1, which is about SSC modes | 23.501#5.6.1 |

## Narrower than the question (7)

| ID | Current label | Gap | Candidate to check |
|---|---|---|---|
| q004 (purpose of 5QI) | 23.501#5.7.4 | Mapping table; the definition is elsewhere | 23.501#5.7.2.1 |
| q009 (PCF's responsibilities) | 23.503#6.1.3.1 | Session management policy only | 23.501#6.2.4 (not read) |
| q019 (network-initiated deregistration) | 23.502#4.2.2.3.1 | General introduction only | 23.502#4.2.2.3.3 |
| q020 (paging in CM-IDLE) | 23.501#5.4.3.1 | Paging strategy, not the procedure | 23.502#4.2.3.3 |
| q021 (AMF vs SMF) | 23.501#5.6.2 | Interaction, not each function's role | 23.501#6.2.1 and #6.2.2 |
| q024 (CM-IDLE vs CM-CONNECTED) | 23.501#5.3.3.2.1 | Only names the two states | 23.501#5.3.3.2.2 and the CM-CONNECTED clause |
| q027 (AMF change and PDU sessions) | 23.501#5.34.7.1 | Covers only sessions that involve an I-SMF | Needs a reviewer's choice |

## Recorded as verified (7)

q006, q008, q010, q014, q015, q026, q030. Each entry has a note saying why.

## On topic but not recorded (2)

- **q016:** 23.502#4.2.3.1 is a short introduction that does not say how the
  procedure works, yet retrieving it alone would count as a hit. The question's
  wording may also intend 23.502#4.2.3.3 (network triggered). Only the first
  9,000 characters of #4.2.3.2 were read.
- **q028:** 23.503#6.2.2.1 answers it; #6.3.2 is about activating and removing
  rules, not turning them into enforcement at the UPF.

## Bias to keep in mind

The labels were first proposed from the retriever's own results, and only
existing labels were confirmed. Figures over the verified seven are therefore
likely to look better than the retriever really is. They are not a benchmark.

## When you decide

Hit Rate counts a question as a hit if **any** of its gold sections is
retrieved, so adding sections makes it easier to score. Add one only when it
answers the question on its own.

Edit the labels in `dataset.json`, then record each one you checked in
`evaluation/gold_verification.json`:

```json
{"verified": {"q006": {"gold_sections": ["23.501#6.2.3"],
                       "verified_by": "your name",
                       "verified_on": "2027-01-05"}}}
```
