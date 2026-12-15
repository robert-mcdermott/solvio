# Solvio roadmap

Updated December 14, 2026 · [GitHub releases](https://github.com/robert-mcdermott/solvio/releases) · [Changes since the last tag](https://github.com/robert-mcdermott/solvio/compare/v0.7.0-alpha.1...main) · [Design and verification criteria](product.md)

| Status | Scope |
| --- | --- |
| **Published** | [v0.7.0-alpha.1](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.1) is the first public prerelease. It includes research chat, projects, study review, evidence tables, citation checks, synthesis reports and selected browser and Python analyses. |
| **Done on main** | [Research and analysis improvements](#done-on-main-since-alpha1) are available from source. They are awaiting a release tag. |
| **In progress** | [Prepare v0.7.0-alpha.2](#next-prerelease) before starting another feature wave. No publication date is set. |
| **Next** | Compare several baseline characteristics and track missing measurements across visits. |
| **Later** | [Research and institutional priorities](#remaining-work) include reusable pipelines, independent validation and deployment controls. |

All current builds are research previews for public, non-sensitive data. Some features require optional services or analysis environments.

## Done on main since alpha.1

| Research task | What works now |
| --- | --- |
| Analyze a dataset in chat | [Plan and replay table workflows](chat-analysis.md#plan-a-table-workflow), [review suggested checks](chat-analysis.md#review-next-checks) and [compare baseline values by follow-up status](chat-analysis.md#compare-baseline-values-by-follow-up-status). Save a box plot and ask about a selected group. |
| Explore study results | [Survival curves, log-rank and Cox analyses](research.md#compare-survival-across-cohorts), [forest plots](research.md#compare-reported-estimates) and [differential expression](research.md#explore-differential-expression) with interactive volcano plots. |
| Inspect single-cell data | The optional [AnnData pilot](anndata.md) checks annotations, donor and visit coverage, summarizes measurements by donor, compares paired visits and exports reproducibility bundles. |
| Continue an analysis | [Find and discuss saved charts](research.md#explore-a-saved-chart), [revise calculations](research.md#request-a-revision-in-chat), reuse project workflows and [review context compaction](research.md#what-the-model-sees). |
| Count and screen records | [Award portfolios](search.md#research-funding), [trial inventories](search.md#clinical-trial-inventories) and [PubMed inventories](search.md#pubmed-inventories) use source-specific filters and coverage checks. Review selected abstracts and save inclusion decisions. |
| Collaborate on evidence | [Independent screening and resolution](search.md#independent-screening-in-a-lab-project), [cross-batch synthesis](search.md#combine-finalized-screenings), overlap assessments, screening audits and [opt-in project chat sharing](search.md#shared-project-chats). |
| Investigate a claim | [Multi-step research](search.md#multi-step-research) with approved searches, registry comparisons, [claim review](search.md#review-multi-step-claims) and follow-up searches for flagged statements. |

## Next prerelease

**Proposed tag · `v0.7.0-alpha.2`**. Package the work above as a public-data preview. The checks below record progress on the development branch. Repeat release checks on the exact revision selected for tagging.

- [x] Run backend and frontend suites and build the web app. All six concurrency tests skipped on in-memory SQLite passed on temporary PostgreSQL.
- [x] Verify a fresh SQLite schema and upgrade a disposable alpha.1 database through migration `0030`, retaining a sample project and its owner.
- [x] Run the [restricted PostgreSQL role checks](postgres.md#verify-without-an-existing-database) on a disposable cluster.
- [x] Exercise a synthetic workflow with a cloud model, save and reopen the interactive chart and verify both SVG print widths.
- [x] Synchronize backend, analysis environment, frontend, lockfiles and generated notebook versions. Use `0.7.0a2` for Python and `0.7.0-alpha.2` for npm.
- [x] Rebuild the optional analysis image from the candidate, verify a synthetic AnnData job and check the [upgrade instructions](system.md#back-up-and-upgrade), including [PostgreSQL policy updates](postgres.md#upgrade-for-trial-assessments).
- [x] Run [verification](../README.md#verification) on the candidate. Prepare release notes covering changes, upgrade steps, limitations and outstanding validation.
- [ ] Publish the reviewed tag and GitHub prerelease. Verify the tag points to the tested commit and link the release here.

## Remaining work

| Priority | Deliverable | How to check it |
| --- | --- | --- |
| Next analysis | Baseline characteristics table (Table 1) with group sizes, missing counts and standardized mean differences. Follow with a view of missing assessments across visits. | Reproduce reference results with incomplete rows, zero variance and missing visits. Keep participant and measurement counts distinct. |
| Next research | [Independent evaluation](investigation-evaluation.md#multi-step-trial-benchmark) of claim review and registry comparisons using public studies. | Measure missed errors and false alarms against reviewer judgments. Inspect registry history before describing changes over time. |
| Planned | [Reusable analysis pipelines](product.md#automated-analysis-and-bioinformatics-workflows), interrupted-run recovery, full run manifests and publication figure panels. | Resume a stopped run, check permissions again and reproduce outputs from pinned inputs and tools. |
| Planned | [Private and lab-approved skills](product.md#research-skills), shared chart snapshots, project knowledge, batch and MCP integrations. | Test versioning, restricted inputs and revoked access across every entry point. |
| Evaluation | External figure interpretation, additional public evidence sources, managed compute and interactive scientific illustrations. | Evaluate each pilot separately for scientific accuracy, permissions and resource costs. |
| Before institutional use | [Deployment and scientific review](product.md#release-waves-and-exit-criteria), including live identity and provider checks, isolation, auditing, recovery drills and accessibility. | Complete a prospective public-data pilot with independent scientific and operational review. |

## How progress is tracked

Update this page with each feature wave. Plan a prerelease when a researcher can complete a new workflow end to end and the release checks pass. Move completed work to **Done on main** with a link to the user guide. At publication, link the GitHub release, reset the checklist for the next candidate and update the comparison link. [Product design](product.md#capabilities-and-verification) holds the detailed scope and verification criteria.

Earlier labels such as `v0.5` and `v0.6` grouped development work. The first published tag was `v0.7.0-alpha.1`. Number successive prereleases of the same target with `alpha.2`, `alpha.3` and so on. Reserve patch numbers such as `v0.7.1` for fixes after `v0.7.0` ships. A new minor release advances the middle number, for example to `v0.8.0`.
