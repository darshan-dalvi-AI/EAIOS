# K-OS deck — replacement copy

Written against what is actually deployed and verified at k-os.onrender.com, so
every claim survives a panel opening the app and checking.

The change throughout: the deck described entrepreneurs juggling business tools.
The product answers questions from an enterprise's own documents. The second
story is better anyway — it is the one you can demo.

---

## Slide 1 — Title

```
K-OS
A Knowledge Operating System for the Enterprise

First Internal Review
5 August 2026

Presented by: Darshan Dalvi
Guide: [name]
```

Fixes: "Entreprise" → "Enterprise" · 2025 → 2026 · fills the blank presenter
line · "Major Project Presentation" → "First Internal Review".

---

## Slide 2 — List of Contents

```
1  Introduction
2  Problem Statement
3  Primary Research
4  Secondary Research
5  Existing Solutions
6  Technology Trends
7  Competitor Analysis
8  Research Gap
9  Proposed Solution — K-OS
10 Expected Impact
```

Also correct the date on this slide: it currently reads June 23, 2025 while
slide 1 reads July 29, 2025.

---

## Slide 3 — Introduction

**Box 1 (the problem, short):**

```
Enterprises hold their knowledge in documents — contracts, runbooks,
policies, spreadsheets, meeting transcripts — spread across drives,
inboxes and tools. Finding one specific answer means knowing which
document holds it and reading until you reach it. Search returns
files; people need answers.
```

**Box 2 (the product):**

```
K-OS (Knowledge Operating System) turns an organisation's own
documents into an answerable knowledge base. Hybrid retrieval and
nine specialist AI agents produce answers grounded strictly in
uploaded material — every one carrying its sources and a confidence
score — inside a familiar desktop interface in the browser.
```

---

## Slide 4 — Problem Statement

```
Enterprise knowledge is trapped in unstructured documents. A
contract's service-credit formula, a runbook's failover procedure, a
policy's notice period: each exists in writing, and retrieving it
still depends on someone knowing where to look.

General-purpose AI assistants cannot close that gap. They have never
seen the company's documents, cannot cite a source, and cannot be
trusted with confidential material. Keyword search returns a list of
files rather than an answer. Structured data locked inside PDFs and
spreadsheets is invisible to both.

The cost is slow decisions, the same questions asked repeatedly, and
answers nobody can trace back to a source — which is unacceptable
wherever the answer carries contractual or regulatory weight.
```

Caption for the diagram: **Where enterprise knowledge goes missing**

---

## Slide 5 — Secondary Research

Keep the four-box layout. Replace the text:

**Definition**
```
Study of research literature on retrieval-augmented generation,
enterprise search platforms, and multi-agent orchestration.
```

**Objective**
```
Establish how current systems ground answers in private document
collections, and where that grounding fails.
```

**Challenges identified**
```
• Hallucination when answers are not grounded in a source
• No citation trail, so answers cannot be verified
• Single-agent systems handle multi-step tasks poorly
• Structured data inside documents stays unqueryable
• Tenant isolation in shared deployments
```

**Outcome**
```
A gap for a multi-tenant platform that combines hybrid retrieval,
agent orchestration and document-to-SQL extraction, and returns
verifiable citations with every answer.
```

**Add a references line** — a research slide with no sources is the easiest
thing for a panel to press on:
```
Key sources: Lewis et al., "Retrieval-Augmented Generation" (2020);
Robertson & Zaragoza, BM25 (2009); Cormack et al., Reciprocal Rank
Fusion (2009).
```

---

## Slide 6 — Existing Solutions

The table is sound; the wrong products are in it. HubSpot and LivePlan are CRM
and business-planning tools and have nothing to do with what K-OS does — a
panel will ask why they are there.

Replace those two rows with the systems K-OS genuinely competes with:

| Platform | Primary use | Limitation to state |
|---|---|---|
| **Microsoft Copilot** | Assistant across Microsoft 365 | Tied to the Microsoft estate; no self-hosting |
| **Glean** | Enterprise search over connected apps | Search-first; no code execution or document-to-SQL |

Keep ChatGPT, Claude, Gemini and Notion AI. Retitle the limitation column
around grounding rather than business features, e.g. for ChatGPT:
*"No access to private company documents · cannot cite a source · no tenant
isolation."*

---

## Slide 7 — Emerging Technology Trends

**Accurate already — keep it.** LLMs, multi-agent AI, RAG and workflow
automation are all genuinely in the build. Only change the subtitle:

```
Technologies shaping how enterprises retrieve and use their own knowledge
```

---

## Slide 8 — Competitor Analysis  ⚠ the slide that must change

Today every row has a green tick for K-OS, including Finance Management, CRM,
Legal Assistance, Marketing Support and Business Planning. None of those are
built. This is the fastest thing on the deck to disprove.

Replace the feature rows with what K-OS actually does — where it wins honestly:

```
Grounded answers from your own documents
Citations on every answer
Confidence score on every answer
Hybrid retrieval (keyword + vector)
Document → SQL table extraction
Multi-agent orchestration
Tenant-isolated private data
Self-hostable
Audit trail
Code execution in the browser
```

Columns: ChatGPT · Claude · Gemini · Notion AI · Microsoft Copilot · Glean ·
**K-OS**

K-OS legitimately takes the last four rows outright, and that is a stronger
claim than ten ticks nobody believes.

**Key insight line:**
```
General assistants reason well but have never seen your documents.
Enterprise search finds files but does not answer. K-OS answers from
your documents, and shows its work.
```

---

## Slide 9 — Research Gap

Keep the five-card layout. Replace the card text:

```
01  KNOWLEDGE TRAPPED IN DOCUMENTS
    Answers exist in writing but need a person who knows where to look.

02  UNGROUNDED AI
    General assistants have never seen the company's documents and
    cannot cite a source.

03  SEARCH RETURNS FILES, NOT ANSWERS
    Keyword search hands back a list to read rather than a response.

04  STRUCTURED DATA IS INVISIBLE
    Tables inside PDFs and spreadsheets cannot be queried.

05  NO VERIFIABLE TRAIL
    Where an answer carries contractual weight, "the AI said so" is
    not sufficient.
```

**The need:**
```
A multi-tenant platform that answers from an organisation's own
documents, cites every claim, and makes structured data queryable.
```

---

## Slide 10 — Proposed Solution ⚠ the agents are wrong

The deck names CEO, Marketing, Finance, Legal and CRM agents. They do not exist
in the codebase. The nine that do:

```
DOCUMENT AGENT     Answers from indexed documents, with citations
SQL AGENT          Natural language → safe read-only SQL
ANALYTICS AGENT    Metrics and plain-language insight
RESEARCH AGENT     Live web lookups with sources
REPORT AGENT       Structured reports and executive summaries
EMAIL AGENT        Drafts grounded in enterprise context
CODING AGENT       Explains, generates and reviews code
MEMORY AGENT       Long-term preferences and project context
PLANNING AGENT     Breaks a request into subtasks, routes the rest
```

**Centre label:** `K-OS · KNOWLEDGE OPERATING SYSTEM` (not "for entrepreneurs")

**Key features — replace with what ships:**
```
✓ Hybrid multimodal RAG with citations
✓ Nine agents behind a planner
✓ Document → SQL table extraction
✓ Multi-tenant workspaces, isolated three ways
✓ Enterprise search across all uploads
✓ Collaborative code editor, runs in the browser
✓ Automations on document upload
✓ Full audit trail
✓ Any model — GPT, Claude, Gemini, Llama, or local
```

**Closing line:**
```
K-OS answers from your company's own knowledge, and shows its sources.
```

---

## Slide 11 — Expected Impact

```
01  ANSWERS IN SECONDS
    Questions that meant reading a contract end to end return a cited
    answer immediately.

02  DECISIONS YOU CAN DEFEND
    Every answer carries its sources and a confidence score, so it can
    be checked rather than trusted.

03  STRUCTURED DATA MADE USEFUL
    Tables buried in documents become queryable in plain English.

04  KNOWLEDGE THAT OUTLASTS PEOPLE
    What one person knew about a client or a system stays available
    after they leave.

05  PRIVACY BY ARCHITECTURE
    Data stays in the organisation's own workspace, isolated at three
    independent layers.

06  ONE PLATFORM, ANY MODEL
    Models are swappable, so the platform does not depend on a single
    vendor.
```

---

## Slides worth adding if there is time

**Implementation status** — the strongest slide you do not have, because it is
all verifiable:

```
19 applications · 9 AI agents · 104 API endpoints · 27 database tables
448 automated tests passing
Live at k-os.onrender.com · installable on Windows, macOS, Android, iOS

Built: hybrid retrieval, agent orchestration, document→SQL extraction,
multi-tenant isolation (ORM filter + SQL guard + PostgreSQL RLS),
WebAssembly code sandbox, PWA with offline shell
```

**System architecture** — one diagram: browser → FastAPI → agents → retrieval
(BM25 + vectors + RRF) → PostgreSQL / object storage.

**Primary research** — the slide you asked for, placed after Problem Statement.
Leave it as the empty frame until the Google Form responses come in.
