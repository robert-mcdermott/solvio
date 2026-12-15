# Solvio roadmap

Updated December 14, 2026 · [GitHub releases](https://github.com/robert-mcdermott/solvio/releases) · [Changes since the last tag](https://github.com/robert-mcdermott/solvio/compare/v0.7.0-alpha.2...main) · [Design and verification criteria](product.md)

| Status | Scope |
| --- | --- |
| **Published** | [v0.7.0-alpha.2](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.2) adds [interactive analysis, evidence screening and multi-step research](#released-in-alpha2). [Alpha.1](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.1) introduced the research workspace. |
| **Done on main** | After alpha.2, [cohort review](chat-analysis.md#compare-baseline-characteristics-and-visit-coverage) adds Table 1, standardized differences, visit patterns, CSV export, saved charts and replay. [Manual analysis and replay](analysis.md) now start from **Data** in the current chat. The chart separates measurement coverage from participant counts. [Reference checks against R](chat-analysis.md#check-cohort-results-against-r) pass on two public datasets and a modified case. [Public trial review](investigation-evaluation.md#public-trial-review) includes four study pairs, 16 development claims and two-reviewer scoring. [Portable table workflows](chat-analysis.md#verify-or-reuse-a-workflow-file) support downloadable manifests, per-step verification and coverage comparisons. [AnnData checkpoints](anndata.md#resume-a-paired-analysis) restore the inventory and donor summary before a paired analysis. [Background bootstrap jobs](bootstrap-pilot.md#resume-a-histogram) show calculation and plotting progress, prevent overlapping duplicate runs and resume a failed histogram after review. [Local Nextflow rehearsal](hpc-testing.md#start-with-a-reproducible-comparison) tests a failed plot and resumed calculation against Solvio's runner in Podman. [Single-node Slurm rehearsal](hpc-testing.md#run-a-disposable-test-cluster) checks real batch submission, cancellation, scheduler IDs and resumed output on synthetic data. |
| **In progress** | [Recover a lost submission receipt](hpc-testing.md#recover-a-lost-submission-receipt) inside the test cluster. Prepare the next prerelease and refresh the desktop gallery. Independent trial assessments remain open. |
| **Next** | Finish the [prerelease checks](#next-prerelease) and publish the site alongside the release. Then extend recovery beyond a single disposable cluster. Collect independent judgments and measure missed errors and false alarms on held-out studies. |
| **Later** | [Research and institutional priorities](#remaining-work) include reusable pipelines, independent validation and deployment controls. |

All current builds are research previews for public, non-sensitive data. Some features require optional services or analysis environments.

## Released in alpha.2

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

**Proposed target · v0.7.0-alpha.3.** Focus on cohort review in chat, portable analyses and recovery. Nextflow and Slurm remain developer tests. The release does not require institutional cluster access. No publication date has been set.

**Preflight · December 14.** The three R comparisons and disposable PostgreSQL role checks passed. A fresh SQLite install passed at `3e191b8`. Upgrading from alpha.2 preserved the synthetic project. The local website preview passed navigation, search and gallery checks with a new desktop capture of visit coverage and baseline characteristics.

The following checks apply to the final versioned candidate.

- [ ] Repeat the [cohort checks against R](chat-analysis.md#check-cohort-results-against-r) on the release candidate, including missing values, repeated identifiers and zero variance.
- [ ] Synchronize the app, analysis environment, lockfile and notebook versions.
- [ ] Run [verification](../README.md#verification), [PostgreSQL checks](postgres.md#verify-without-an-existing-database) and a fresh install and upgrade from alpha.2.
- [ ] Rebuild and test the analysis image. Exercise the workflow in a browser with synthetic data and check saved results and exports.
- [ ] Document changes, limitations and [upgrade steps](system.md#back-up-and-upgrade). Publish and verify the GitHub tag and notes.
- [ ] Regenerate [desktop screenshots and guides](../website/README.md) from the released revision. Verify the preview, publish to `gh-pages` and confirm live navigation, search and gallery behavior.

## Remaining work

| Priority | Deliverable | How to check it |
| --- | --- | --- |
| In progress | [Independent evaluation](investigation-evaluation.md#public-trial-review) of claim review and registry comparisons using public studies. | Measure missed errors and false alarms against reviewer judgments. Inspect registry history before describing changes over time. |
| In progress | [Reusable analysis pipelines](product.md#automated-analysis-and-bioinformatics-workflows), interrupted-run recovery, full run manifests and publication figure panels. | Resume a stopped run, check permissions again and reproduce outputs from pinned inputs and tools. |
| Planned | [Institutional pipeline execution](hpc-testing.md#validate-at-a-participating-institution) with an approved scheduler account and site-specific configuration. | Compare the same synthetic run locally and on a real cluster. Check identity, limits, cancellation, restart and artifact access. |
| Planned | [Private and lab-approved skills](product.md#research-skills), shared chart snapshots, project knowledge, batch and MCP integrations. | Test versioning, restricted inputs and revoked access across every entry point. |
| Evaluation | External figure interpretation, additional public evidence sources, managed compute and interactive scientific illustrations. | Evaluate each pilot separately for scientific accuracy, permissions and resource costs. |
| Before institutional use | [Deployment and scientific review](product.md#release-waves-and-exit-criteria), including live identity and provider checks, isolation, auditing, recovery drills and accessibility. | Complete a prospective public-data pilot with independent scientific and operational review. |

## How progress is tracked

Update this page with each feature wave. Plan a prerelease when a researcher can complete a new workflow end to end and the release checks pass. Move completed work to **Done on main** with a link to the user guide. At publication, link the GitHub release, reset the checklist for the next candidate and update the comparison link. [Product design](product.md#capabilities-and-verification) holds the detailed scope and verification criteria.

Earlier labels such as `v0.5` and `v0.6` grouped development work. The first published tag was `v0.7.0-alpha.1`. Number successive prereleases of the same target with `alpha.2`, `alpha.3` and so on. Reserve patch numbers such as `v0.7.1` for fixes after `v0.7.0` ships. A new minor release advances the middle number, for example to `v0.8.0`.
