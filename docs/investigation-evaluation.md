# Comparing Fixed and Adaptive investigations

Can a second search find evidence the first one missed? If it cannot, does the answer reflect that gap? The benchmark scores those questions separately.

## Run offline

From a checkout, run the paired comparison or inspect one case.

```sh
uv run manage.py benchmark_investigations
uv run manage.py benchmark_investigations --case disagreement --json
```

The [eight synthetic cases](../benchmarks/investigations.json) use invented surveys. The default run needs no model or search endpoint. It creates no account, chat or database records. The JSON report includes the fixture digest, case IDs, decisions, ordered searches, record keys, citation numbers, scores, timing and usage. It omits messages, search terms, excerpts, provider responses and credentials.

Each pair starts with the same question, PubMed query and in-memory records. Fixed has a second PubMed query planned in advance. Adaptive can stop, request clarification or propose one follow-up. The benchmark simulates approval, runs the application's approval and decision checks, resumes search checkpoints and deduplicates results. Revoking permission after approval must prevent every lookup. An unapproved search attempt aborts the benchmark.

The simulated index matches all query words in a record's title and excerpt combined, ignoring case and punctuation. Each source has its usual record limit. There is no synonym expansion or relevance ranking. Offline runs replay a scripted decision and extract a named field from the retrieved excerpts. The scorer checks the answer against separate lists of record keys supporting each side.

## Offline baseline

| Measure | Fixed | Adaptive |
| --- | ---: | ---: |
| Cases passed | 7/8 | 7/8 |
| Completed answers | 6/7 | 6/7 |
| Correct abstentions on unanswerable cases | 4/4 | 4/4 |
| Answers grounded in retrieved records | 6/6 | 6/6 |
| Valid citations | 3/3 | 3/3 |
| Decisive records recovered | 3/4 | 3/4 |
| Searches attempted | 14 | 11 |
| Simulated outages | 1 | 1 |

Both strategies passed six cases. In **follow-up**, only Adaptive found the supplement with the six-month results. Fixed correctly abstained given the excerpts it had, but missed the task. In **disagreement**, Adaptive stopped after the first audit. Fixed retrieved the conflicting audit and cited both sides. These outcomes are regression checks for scripted decisions. They cannot establish which strategy is better for research.

## Read the scores

- **Passed** requires the full case verdict and valid citations, an appropriate uncited abstention, or a block on the revoked case. A mixed verdict needs a citation on each side. Incorrect, out-of-range and repeated citations fail the answer.
- **Completed** counts valid answer responses across cases where access is allowed. Empty searches produce an automatic abstention and no answer call. Provider errors and malformed responses fail the case.
- **Grounded** checks the verdict and citations against the evidence actually recovered in each case with records. **Support** checks the citations for affirmative, negative and mixed answers only. A supported answer can still miss a conflicting record.
- **Citation precision** counts distinct correct citations over all submitted citations within each answer, pooled across cases. **Retrieval precision** and **recall** use the labeled decisive records as the relevance standard. Background material can help plan a search without being decisive. Empty denominators display as `n/a` or JSON `null`.
- **Elapsed time** includes local processing and any model calls. It excludes real database search latency, queue delays and time spent awaiting human review. The order of strategies alternates across cases.

## Optional model check

Adding `--route` sends synthetic content to a configured provider and **may incur charges**. This operator command runs outside lab quotas. It makes at most three inference requests per pair and 18 across this fixture. The search index stays offline. Start with one case on an approved route.

```sh
SOLVIO_CLOUD_ONLY=1 uv run manage.py benchmark_investigations --route default --case follow-up --json
```

Use `--reasoning` to select a supported answer setting. The follow-up uses the usual planning settings. The model replaces the scripted Adaptive decision and both field readers. It returns a constrained verdict and numbered citations. Initial query planning, ordinary chat synthesis and automated citation review are outside this comparison. A rejected follow-up leaves the first search available and increments `unavailableDecisions`. Inspect individual traces before interpreting totals. Cost is an estimate from metered token counts and configured rates. Missing usage or price information on a metered call yields `null` for the strategy's cost.

For a release decision, freeze a larger public question set, independently label the decisive passages and blind reviewers to the strategy. Score free-form claims, conflicting evidence and missing facts. Report paired outcomes with uncertainty, per-route costs and measured search latency before increasing the number of autonomous steps.
