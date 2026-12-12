# Solvio · Product design and release plan

## The job

A tumor immunologist has 15 minutes before lab meeting. They ask what distinguishes reversible T-cell dysfunction from terminal exhaustion, inspect a surprising claim against the corresponding abstract, save three studies, and bring the search history to a collaborator. A trialist asks which endpoints recruiting studies use. A biostatistician challenges the comparison, including what could bias it. Each needs different evidence and a way to audit it.

These are design scenarios. Validate them with researchers, librarians and data scientists before generalizing to an institution. Solvio has no institutional affiliation or clinical approval.

## Research decisions

- Emphasize collaborative problem definition and reproducible workflows and highlights reusable tooling. Start with private, exportable work, then test whether lab groups can actually reproduce each other's findings.
- General biomedical agents benefit from selecting relevant capabilities, revising a plan after observing results and testing tools separately. A general model's performance varies by task. Keep a small typed set of read-only queries. No model-generated code, shell, unrestricted browsing or protocol automation. Build a validated connector before expanding coverage.
- [SourceCheckup](https://www.nature.com/articles/s41467-025-58551-6) identifies a gap between citing a real document and supporting a claim. Use stable IDs from source APIs, provide the actual evidence excerpt, flag missing or invalid markers and evaluate entailment separately. A citation link is a navigation aid. It does not verify the claim.
- [Literature search settings](search.md) route generated terms to Europe PMC by default or directly to NCBI PubMed when configured. Both routes cover worldwide PubMed records. Each PMID links back to PubMed. Deep research requests open-access excerpts only when Europe PMC is enabled. For trial searches, Solvio sends terms directly to [ClinicalTrials.gov](https://clinicaltrials.gov/data-api/api) and reads the study summary, status and planned primary outcomes. Publication type, study status and missing evidence matter. Registration alone establishes no outcome. An abstract cannot substitute for reading full methods. Small, relevance-ranked samples can omit negative findings and foundational work.
- [PRISMA-S](https://www.prisma-statement.org/prisma-search) motivates recording exact queries, providers, dates, counts and selection limits. This is exploratory search. A systematic review would require a protocol, exhaustive retrieval, deduplication, screening decisions and independent review.
- [NIST's generative AI profile](https://doi.org/10.6028/NIST.AI.600-1) and [OWASP prompt injection guidance](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) inform risk testing. Bound requests and treat abstracts and files as untrusted text. Keep access decisions, URLs, credentials, account operations and persistence outside the model.

## Interaction design

An uncluttered desk with a quiet sidebar, an original helix drawn from points and a large question field. A researcher can edit a suggested question, change source scope and attach public text before sending. A mobile drawer preserves the reading width. The transcript shows retrieval and synthesis progress, a source inspector, limitations and stop controls. Chat history, saved sources and exports should outlast the model session. Surface the model's data path before submission. Never imply cloud inference stays on the device.

## Architecture

Use Python managed by uv. Django owns sessions, CSRF, authorization, admin and migrations. FastAPI streams run state over SSE. An async worker owns retrieval and generation independently of browser connections. React and TypeScript render the workspace. See the [architecture decision](architecture.md) for deployment and multi-lab isolation. Build a single-origin application. SQLite for one workstation, PostgreSQL for shared deployments. No mandatory vector service, heavyweight scientific environment or local corpus.

A private conversation belongs to one user. A turn binds question, optional context, provider/model, search attempts, immutable excerpts, answer and completion state. A bookmark is an independent snapshot. Route each request through a narrow provider interface. Search planning only sees questions, with bounded history. Synthesis sees the selected records and recent dialogue. A failed search must remain visible. Permit a small retry with fewer terms on zero results. Keep a record of what was actually retrieved. Stream progress and text, never hidden reasoning. Continue work across browser disconnects. Exclude incomplete answers from future context.

Use server configuration for [Ollama](https://docs.ollama.com/cloud), [OpenAI-compatible Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/streaming-events), [Anthropic Messages](https://platform.claude.com/docs/en/build-with-claude/streaming) and [Bedrock Converse](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html). The browser cannot set API hosts or credentials. Provider-specific token, streaming and error semantics belong in adapters.

## Versioned roadmap

| Release | Deliverables | Gate |
| --- | --- | --- |
| v0.2.0 | A read-only scientific tool registry, literature discovery, trial search, human gene, pathway and dataset metadata | Validate IDs, bound requests, test public endpoints and handle individual outages |
| v0.2.1 | Editable source selection, visible research plans, parallel retrieval, a deeper review mode and progress after reconnect | Check isolation, deduplication, timeouts and partial results |
| v0.2.2 | Inspectable evidence tables, claim review against exact retrieved text, conflict flags and a repeatable benchmark | Evaluate coverage and false support against human review |
| v0.2.3 | Browser PDF text extraction, RIS and BibTeX exports, model picker across Ollama, OpenAI, OpenAI-compatible endpoints, Anthropic and AWS Bedrock. Per-model reasoning controls, validated on the server and recorded per answer | Contract tests for each provider and effort setting, credentialed smoke tests before each hosted rollout |
| v0.3 | Private projects, Zotero CSL JSON import, library search, selected-record questions, project instructions, persistent research notes and exports | Owner isolation, revision conflicts, explicit context selection, citation preservation and a synthetic search baseline |
| v0.3.1 | Ranked search, source filters, matching passages and optional, reviewed terminology expansion | [Published judgments and a reproducible comparison](retrieval.md), provider consent and access tests |
| Retrieval pilot | Evaluate lab reading lists, frozen external embeddings and hybrid retrieval against the ranked baseline | Check top-five recall, ranking quality, latency, cost and isolation before deploying a vector index |
| v0.4.0 preview | Registered lab workspaces, shared projects, reader and editor roles, private lab chats, model and reasoning policies, activity history | Cross-workspace tests on both databases, revocation during queued work and stream reads, owner and reader browser checks |
| v0.4.1 preview | Local accounts by default, optional [Microsoft Entra ID](entra.md) for one directory, explicit account links and session revocation | Offline signed-token tests on both databases. Live tenant pilot pending |
| v0.4.2 preview | Owner-managed project access for selected lab members, inherited roles and revocation | Test restricted creation, moved chats, stream reads and queued work on both databases |
| v0.4.3 preview | [Optional PostgreSQL controls](postgres.md) for projects, library records and bookmarks, separate web and worker roles | Exercise actual service logins, unfiltered queries, connection reuse, access revocation and a simulated job |
| v0.4.3 follow-up preview | PostgreSQL policies for private chat history, runs and lab events, time-limited worker leases for assigned jobs | Verify an upgrade from the first profile, simultaneous claims, revocation, late writes and lease expiry |
| Institutional isolation pilot | Organization membership, protected grant administration and scoped operational reporting | Independent tenant isolation review with the deployment pooler, revoked grants and restore drills |
| v0.4.4 preview | [Configurable OpenID Connect providers](oidc.md), discovery, issuer and subject binding, provider-specific labels and local fallback | Two simulated issuers with distinct signing keys, cross-issuer rejection, account linking and stream revocation. Live provider pilots pending |
| v0.4.5 preview | [Direct NCBI PubMed searches](search.md), service controls and retrieval provenance | Compared two live queries, tested shared worker request pacing, stale jobs and disabled services including full text. Multi-worker deployments need coordinated NCBI rate limits |
| v0.4.6 preview | [Lab source approvals and daily request limits](search.md#lab-limits), policy activity and worker checks | Concurrent quota enforcement on SQLite and PostgreSQL, revocation between requests and restricted role checks |
| v0.4.6 follow-up preview | [Provider usage, per-call cost estimates and lab totals](models.md#usage-and-cost-estimates) | Simulated streams, incomplete reporting, private usage snapshots and restricted ledger access. Live billing reconciliation pending |
| v0.4.6 follow-up preview | [Opt-in daily lab budgets](models.md#daily-model-budgets) | Concurrent reservations on SQLite and PostgreSQL, unpriced routes, missing usage, UTC reset and restricted worker access |
| v0.4.6 follow-up preview | [Shared project access history and export checks](activity.md), owner filters and JSON export | Recheck membership and project grants, changed records and notes, metadata isolation and paging during new activity |
| v0.4.6 follow-up preview | [Manual lab chat retention and aggregate deletion previews](retention.md) | Revoked members, live runs, stale previews, duplicate submissions, rollback, independent copies and restricted database roles |
| v0.4.6 follow-up preview | [Lab chat holds and opt-in daily cleanup](retention.md#authorize-daily-cleanup) | Review scheduled authorization, concurrent runs, holds, owner deactivation, dry runs, audit rollback and restricted roles |
| Institutional pilot follow-up | Broader data lifecycle and access auditing | Define guest and shared artifact lifetimes, ledger and audit retention, backup restoration and failed access reporting |
| v0.5 preview | [Optional review before public searches](search.md#review-a-search-plan), private saved plans and approval on the same run | Confirm exact query and fallback, no retrieval before approval, single planning charge and lease renewal |
| v0.5 follow-up preview | [Save source responses and resume interrupted retrieval](search.md#recover-an-interrupted-search) | Simulate a worker loss, verify stable citation order, no repeat planning, one retry and policy checks |
| v0.5 follow-up preview | [Private research activity](search.md#research-activity), live progress and review counts, project filters and navigation to an exact turn | Exercise cross-account isolation, moved chats, revoked grants, paging and live transitions |
| v0.5 follow-up preview | [In-app notifications](search.md#notifications) for plans, results and failures with account-synced read status | Verify delayed acknowledgements, multiple sessions, revocation, deletion and upgrade with pending plans |
| v0.5 follow-up preview | [Investigation](search.md#investigation) with approved multi-step PubMed searches, shared citation numbers and claim review | Restart between searches, revoke access, check overlapping papers and partial outages |
| v0.5 follow-up preview | [Per-source review rules](search.md#review-first) for public search tools | Verify automatic and mixed plans, private approval, provider changes, recovery and revocation |
| v0.5 follow-up preview | [Fair scheduling across labs](architecture.md#workspace-scheduling), optional workspace concurrency cap and separate queued and running filters | Test rotation with one worker, simultaneous claims, approval pauses and restricted leases |
| v0.5 follow-up preview | [Longer investigations with separate worker claims](architecture.md#investigation-stages) for searches, synthesis and review | Check restart, cancellation, fair scheduling, usage accounting and stale writes between steps |
| v0.5 follow-up preview | [Public request limits](search.md#public-request-limits), destination review and per-attempt history | Check all 13 routes, record ID follow-ups, denied redirects, policy changes and private credentials |
| v0.6 preview | [Publication timeline](search.md#publication-timeline) with linked records, year filters and CSV export | Check overlapping identifiers, missing years, original citation numbers, keyboard access and revoked exports |
| v0.6 follow-up preview | [Publication comparison](search.md#compare-publications), selected evidence CSV and [vector timeline figures](search.md#publication-figures) | Check record order, excerpts, year filters, SVG dimensions, alternate text, access and omitted private content |
| v0.6 analysis preview | [Browser-only CSV and TSV summaries](analysis.md), interactive distributions and downloadable results | Compare statistics against an independent calculation, trace bars to rows, verify missing values and check network requests |
| v0.6 group preview | [Grouped descriptive summaries](analysis.md#compare-groups), shared-scale box plots and print-width SVG exports | Reconcile group totals and missing labels, check degenerate groups and compare exported figures with the source statistics |
| v0.6 remaining | Replay saved analysis settings, more interactive evidence charts and reviewed statistical jobs | Verify input digests, reproduce plots from exact inputs and validate methods, missingness and unit handling |
| v0.7 | Multi-panel figures, research reports, versioned project artifacts and reproducible run manifests | Match exported values to inputs, review print proofs, citations and permissions |
| Visualization pilot after v0.7 | Optional interactive 3D scientific illustrations with labeled structures, guided timelines and source-linked annotations | Expert review of each scene, low-power fallback and explicit distinction between illustration and observation |
| v1.0 | Institutional release following a public-data pilot | Prospective review of scientific quality, operations and governance |

### Scientific figures and reports

The publication timeline and comparison table use saved literature searches. Researchers can select a year, inspect numbered publications and export the filtered table with queries, retrieval dates, caps, exclusions and missing years. The SVG preview supports two print widths and a monochrome option. Capped search results cannot establish publication trends.

- **Interactive charts.** Start with linked tables, distributions and study timelines. Add scatterplots and forest plots from reviewed, structured inputs. Show units, sample sizes, interval definitions and missingness. Keep every filter reversible. Generate a validated chart specification and render it with trusted code. Reject executable content and require a source for every plotted value.
- **Publication figures.** Support panel layouts, consistent scales, accessible palettes, editable captions, alt text, vector SVG and PDF, and PNG or TIFF at target print size and resolution. Preview the page at journal column widths. Check fonts, clipping and contrast in actual exports. Require author review before submission.
- **Reports.** Assemble methods, figures, evidence tables, limitations and references into editable DOCX and portable PDF. Package data snapshots, transformation steps, software versions, source IDs and the chart specification alongside each revision. Inherit permissions from all inputs and recheck access before opening, sharing or exporting.
- **Interactive illustrations.** Pilot a curated cell scene in an optional viewer. Let a researcher isolate a structure, pause or scrub a process, open supporting publications and capture a labeled still for a report. Separate schematic motion from measured trajectories, mark scale assumptions and provide a static equivalent with reduced motion. Load graphics only on demand.

### Retrieval and model evaluation

**Library search baseline.** The [synthetic search fixture](../frontend/tests/search.test.mjs) contains eight records and twelve known-item queries. All twelve returned the intended record first on the current implementation. The cases cover symbols, author accents, dates, identifiers and title-versus-abstract matches. This checks for regressions. It cannot estimate performance on real collections or the value of semantic retrieval.

**Provider policy.** Maintain explicit model identities per deployment. A user chooses a configured route and, where supported, an effort level. Default leaves the provider’s own behavior intact. Separate reasoning effort from search depth. Hide unsupported controls, reject invalid combinations, preserve attribution in the history and exports, and keep provider credentials and private thinking out of the UI. Compare accuracy, latency and cost by provider, model and reasoning level before lab rollout.

### Server model evaluation

Keep development on low-memory laptops cloud-only. On appropriately sized servers, evaluate [MedGemma 2](https://developers.google.com/health-ai-developer-foundations/medgemma/) as a candidate for local inference through an approved Ollama or OpenAI-compatible deployment. Confirm the model license, supported chat template and hardware requirements first. Measure peak memory, context capacity, throughput under concurrent sessions, quality of search plans, citation support and abstention against the same held-out questions used for cloud models. Choose by task after blinded review. Local model access alone does not authorize patient data. Keep image and clinical workflows out of the initial pilot.

## Release waves and exit criteria

This preview implements the first two waves, the adapters for wave 3, private projects, a retrieval benchmark for wave 4 and initial lab controls for wave 5. The scientific review, institutional controls and compute environments are future work. The pilot starts with public data only.

| Wave | Scope | Evidence to advance |
| --- | --- | --- |
| 1 · Private workspace | Sessions, guest-to-account upgrade, per-user chat history, streaming, Ollama, SQLite and PostgreSQL schema | Two-user ownership tests, CSRF checks, real model smoke test, reload and disconnect tests |
| 2 · Evidence desk | Search planner, PubMed records, trial registry, trace, source inspection, bookmarks, context files, exports | Exercise live searches. Test no results, downtime, invalid citations, malicious text and saved record isolation |
| 3 · Provider portability | Configurable endpoints, native streaming adapters, explicit errors, no silent fallback | Protocol fixture tests and a credentialed smoke test per target deployment. Benchmark each candidate model before enabling for a lab |
| 4 · Evaluation pilot | Librarian-curated questions and reference sets, blinded review, structured evidence tables, date and study filters, DOI/PMID import, retraction updates | Two reviewers adjudicate disagreements. Report recall at k, supported claims, contradiction rate, abstention, p95 latency and cost by task and provider. Block deployment on data leakage or fabricated linked identifiers |
| 5 · Institutional pilot | OIDC, project roles, admin policies for egress and model routing, shared rate limits, quotas, audit log, retention and deletion, encrypted backups, restore drills, accessibility review | Security and privacy sign-off, tested role boundaries and recovery, signed data agreements and a prospective public-data pilot |
| 6 · Reproducible analysis | Versioned, reviewed statistical jobs for non-sensitive tabular data, immutable inputs and run manifests, plots with accessible tables, controlled compute, asynchronous queues | Reproduce reference statistics in a clean environment. Validate missingness, units, confounding and provenance with a biostatistician. Separate governance review for any change in data classification |

## Evaluation plan

Recruit a librarian, a translational scientist, a trialist and a methods reviewer. Start with public questions stratified by topic, recency, conflicting evidence and unanswerability. Include acronym ambiguity, registry vs publication, subgroup overclaiming, null findings and a source containing malicious instructions. Freeze a dated corpus for regression tests and run a separate live drift check. Compare against keyword search and the same model without retrieval. Split by topic before tuning. Assess each factual claim against the exact excerpt and, independently, the full paper where licensed. Record disagreements and uncertainty. A high aggregate score cannot waive a critical failure.

For the first pilot, require all linked IDs to resolve to retrieved records, zero cross-account reads/writes, and explicit missing-evidence notices on all outage fixtures. Set scientific performance targets with reviewers before unblinding results. Clinical decision support, patient data, autonomous laboratory work and unrestricted code execution are outside scope.
