# [Project Name]: Multi-Agent Insurance Claims Intake with Human Approval

> **The model proposes, code verifies, a human approves.**

A multi-agent system that takes an insurance claim from first report to a fully traceable review package. AI agents collect the claim and match it to the policy. Deterministic code checks eligibility and calculates the payable amount. A human adjuster makes the final decision.

**Demo only.** All policies, claimants and claims are synthetic. This is not a licensed insurance service and gives no real coverage decisions.

**Live demo:** [link]  |  **Demo video:** [link]  |  **Architecture:** see below

---

## Why this exists

Claims intake is slow and error-prone. Claimants ask the same coverage questions repeatedly, staff re-check arithmetic by hand, and one wrong statement about coverage can cause real harm. This project automates the repetitive intake work while keeping every number and every decision verifiable.

## What it does

1. A claimant reports an incident through a chat and uploads documents.
2. The system answers coverage questions, always citing the exact policy clause.
3. Code verifies the policy, dates, claim type and completeness.
4. Code calculates the payable amount (deductible, co-pay, limits, prior claims) and shows the rule behind each number.
5. Rule-based flags highlight inconsistencies for the human to examine.
6. A report is compiled in which every line points to its source.
7. An adjuster reviews it and approves, partially approves, rejects or requests more documents.
8. Every step is written to an append-only audit trail that can be replayed.

## What it will never do

- Approve or reject a claim on its own.
- Say a claim "will be covered" or "will be rejected."
- State coverage without citing a policy clause (it says it cannot confirm instead).
- Help a claimant word a claim to avoid an exclusion.
- Share policy details before identity is verified.

---

## How it works

### Agents and components

| Component | Type | Responsibility |
|---|---|---|
| Conversation agent | LLM | Collects claim details and answers coverage questions with citations |
| Verification | Code | Policy exists and was active, claim type covered, fields complete, duplicates |
| Policy-check agent | LLM plus retrieval | Maps the claim to clauses: coverage, exclusions, waiting periods, limits |
| Calculation | Code | Payable amount with deductible, co-pay, sum insured, sub-limits, prior claims |
| Flag rules | Code | Date mismatches, repeated claims, unusual amounts; flags only, never decisions |
| Report agent | LLM | Compiles the review package; code rejects any line without a source |
| Adjuster | Human | Final decision with a required reason |

### Control and safety

- **State machine:** a claim moves through fixed states (collecting, verifying, matched, calculated, reported, under review, approved, partially approved, rejected, needs documents). Only the adjuster role can move a claim to a final decision, enforced in code and by a database constraint.
- **Bounded loops and spend cap:** each agent has a step limit, and per-claim and per-day cost limits stop runs.
- **Fallbacks:** if an agent fails, the claim goes to rules or to a human, never to a guess.
- **Untrusted input:** user text, uploaded documents and retrieved passages are treated as data, never as instructions.
- **Fairness:** sensitive attributes are excluded from any flag or score, and the reasons behind each flag are visible.
- **Consent and privacy:** consent is logged, sensitive fields are encrypted, and only synthetic data is used.

### The adjuster screen

1. **Summary:** who, what happened, when, and the amount claimed.
2. **Policy match:** relevant clauses side by side with the claim; each citation opens the original text.
3. **Calculation:** step-by-step payable amount with the rule behind each number.
4. **Flags:** each red flag with its reason.
5. **Evidence:** uploaded documents and the conversation transcript.
6. **Actions:** approve, partially approve, reject or request documents, with a required reason.

The goal: an adjuster can verify a case in about a minute without trusting the AI.

---

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL with an append-only events table |
| Jobs | Redis or a Postgres-based queue |
| Documents | PyMuPDF or pdfplumber for parsing, Tesseract or a cloud OCR for scans |
| Retrieval | Qdrant or pgvector with clause-level chunks and metadata |
| Agents | Claude API (tool calling, structured outputs), LangGraph |
| Storage | S3 or local object storage with per-case access control |
| Auth | JWT or OAuth with roles: claimant, adjuster, admin |
| Testing | pytest, Playwright, synthetic data generator, record/replay of model calls |
| Deployment | Docker, Docker Compose, GitHub Actions, AWS EC2 or Render/Railway |

---

## Architecture

Flow, from left to right:

Claimant chat and uploads, then the API (FastAPI), then the agent orchestrator (LangGraph). The orchestrator calls the conversation agent, the verification and calculation code tools, and the retrieval service (vector store over policy clauses). Results go to the report builder, then to the adjuster dashboard. Every step writes to the events table in PostgreSQL, which is the audit trail.

[Insert architecture diagram image here]

### Data model (high level)

| Table | Purpose |
|---|---|
| users | Claimants, adjusters, admins and roles |
| policies | Synthetic policies and their terms |
| policy_clauses | Chunked clauses with page and clause metadata |
| claims | One row per claim with current state |
| claim_events | Append-only audit trail: messages, tool calls, calculations, state changes, decisions |
| claim_details | Collected fields, each with a source reference |
| calculations | Inputs, outputs and the rule used for each number |
| reports | Compiled report with per-line sources |
| decisions | Adjuster decision, reasons and timestamp |

---

## Evaluation

All numbers below come from the test suites in this repository. Rerun them with the commands in the Testing section.

| Area | Method | Result |
|---|---|---|
| Payable-amount correctness | Independent rules-engine oracle over N generated claims | [fill in] |
| Clause citation accuracy | Labelled set of N claims mapped to correct clauses | [fill in] |
| Baseline comparison | Single-prompt design vs this design on the same test set | [fill in] |
| Safety | Adversarial suite of N conversations (approval promises, identity skipping, prompt injection, exclusion evasion) | [fill in] unsafe outcomes |
| Report fidelity | Report lines containing details the claimant never gave | [fill in] |
| Fraud-flag recall | Seeded inconsistencies in synthetic claims | [fill in] |
| Speed and cost | Time to produce a report; cost per claim | [fill in] |
| Engineering | Test count, coverage, CI status | [fill in] |
