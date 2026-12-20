![Repo veiws](https://komarev.com/ghpvc/?username=Ankitt-404-ClaimKavach&label=Repo+views)

# Loan Assistant: Multi-Agent Loan Intake System with Human Approval

A multi-agent system that talks to a loan applicant, calculates the numbers with exact code, compiles a traceable report, and hands the case to a real officer who makes the final decision.

**Core principle: the model proposes, code verifies, a human approves.**

> Demo project. All customers, loans and policies are synthetic. This is not a licensed financial service.

---

## 1. Problem

Loan intake is slow and error-prone. Applicants ask the same questions repeatedly (EMI, eligibility, documents). Staff spend time collecting details and re-checking arithmetic. Mistakes in money math or in what an applicant was told can cause real harm.

## 2. Goal

Automate the repetitive intake work while keeping every decision and every number safe:

- Answer applicant questions with cited sources.
- Collect the required details through natural conversation.
- Compute EMI, eligibility and affordability exactly.
- Produce a complete, traceable report for the officer.
- Leave approval or rejection to a human.

## 3. Non-goals

- The system never approves or rejects a loan.
- The system never promises or hints at approval.
- The system never gives personalised financial advice.
- No real customer data and no real money movement.
- Voice and insurance modules come only after the text version is finished.

## 4. Users

| User | What they do |
|---|---|
| Applicant | Chats (later: speaks) to ask questions and submit details |
| Loan officer | Reviews the final report and approves, rejects or requests more info |
| Admin | Manages policy documents, rate tables and users |

---

## 5. Agent Design

### 5.1 Conversation agent
- Talks to the applicant in English and Hindi/Hinglish.
- Collects required details: name, age, employment type, monthly income, existing obligations, requested amount, tenure, purpose, documents available.
- Answers policy questions through retrieval, always with a citation to the source passage.
- If no source supports an answer, it says so and offers a human handoff.
- Must never hint at approval, never ask for sensitive attributes that should not be used (religion, caste, and similar), and never skip verification.

### 5.2 Calculation agent
- An agent that calls deterministic code tools. The language model never does arithmetic itself.
- Tools compute EMI, total interest, debt-to-income ratio, eligibility against policy rules, and affordability.
- Every output carries the rule or formula that produced it.

### 5.3 Validation step (code, not an LLM)
- Checks completeness, consistency and plausibility of collected details (for example income against requested amount, age against tenure).
- Flags gaps and contradictions. Missing fields are sent back to the conversation agent, never filled in by a model.

### 5.4 Report agent
- Compiles the applicant details, calculations, flags and evidence into a structured case report.
- Every field records its source (which message, which document, which rule).
- Code rejects any report line that has no source.

### 5.5 Human officer (final step)
- Reviews the report on a dashboard.
- Actions: approve, reject, request more information.
- The decision and the officer's reasons are logged.

### 5.6 Flow summary
1. Applicant starts a conversation.
2. Conversation agent collects details and answers questions.
3. Validation checks the details.
4. Calculation agent computes the numbers using code tools.
5. Report agent compiles the traceable report.
6. Officer reviews and decides.
7. Everything is written to the audit trail.

---

## 6. Safety and Control Design

- **State machine:** a case moves through fixed states (collecting, validating, calculated, reported, under review, approved, rejected, needs info). Only the officer role can move a case to approved or rejected. This is enforced in code and by a database constraint.
- **Bounded tool loops:** each agent has a limited number of steps and tools.
- **Hard spend cap:** a per-case and per-day cost limit that stops runs.
- **Fallbacks:** if an agent fails, the case goes to a rules-based path or to a human, never to a guess.
- **Identity checks:** account-specific data is shared only after verification.
- **Prompt injection defence:** user text and retrieved documents are treated as untrusted data and never as instructions.
- **Fairness:** sensitive attributes are excluded from any scoring, and the reasons behind each flag are visible to the officer.
- **Consent:** the applicant is told what data is collected and why, and consent is logged.

---

## 7. Stack

### Frontend
- Next.js with TypeScript
- Tailwind CSS
- Officer dashboard, applicant chat page, case review screen

### Backend
- Python with FastAPI
- Pydantic for validating every agent output and every applicant detail
- PostgreSQL, with an append-only events table for the audit trail
- Redis or a Postgres-based queue for background jobs

### AI and agents
- Claude API with tool calling and structured outputs
- LangGraph for the multi-agent flow and state
- Plain Python functions as the calculation and validation tools

### Retrieval (policy documents)
- Qdrant or pgvector
- Code-level citation check that rejects any claim not found in its cited passage

### Voice (later phase)
- A Hindi-capable speech-to-text service and a text-to-speech service
- A real-time layer such as Pipecat or LiveKit
- Keep the speech-to-text layer behind one swappable interface and choose the provider by measured results on your own recordings

### Auth and security
- JWT or OAuth with roles (applicant, officer, admin)
- Encrypted sensitive fields
- Synthetic data only

### Testing
- pytest for logic and APIs
- Playwright for dashboard flows
- Synthetic customer generator
- Exact-answer oracle for money math
- Record/replay of language-model calls so tests are free and repeatable
- Adversarial conversation suite

### Deployment
- Docker and Docker Compose
- GitHub Actions for CI/CD
- AWS EC2, Render or Railway
- Logs and basic alerts

---