"""Versioned, closed contracts. No dynamic imports or model-supplied network settings."""

import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import estimate_tables, pathway_tables, topic_screen
from .ncbi import NCBI
from .reporter import CORE
from .search_http import (
    WATCH_LIMIT,
    bibliography_disclosure,
    portfolio_disclosure,
    registry_disclosure,
    route_for,
)
from .sources import PMC, PUBMED, REPORTER, STUDIES, TOOLS, TRIALS, WEB


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class SearchArguments(Contract):
    terms: list[Annotated[str, Field(pattern=r"^[\w +\-]{1,55}$")]] = Field(
        min_length=1, max_length=4
    )

    @field_validator("terms")
    @classmethod
    def normalize(cls, terms):
        if any(not term.strip() for term in terms):
            raise ValueError("Empty search term")
        return list(dict.fromkeys(term.strip() for term in terms))


class PublicationAlert(Contract):
    kind: Literal[
        "correction", "concern", "replacement", "update", "revised", "identifier_conflict"
    ]
    pmid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,10}$")


class Award(Contract):
    coreProject: str | None = Field(default=None, pattern=f"^{CORE}$")
    applicationId: int = Field(gt=0, le=99999999999)
    projectNumber: str = Field(min_length=1, max_length=80)
    fiscalYear: int = Field(ge=1900, le=2099)
    amountUsd: int | None = Field(ge=0, le=999999999999)
    noticeDate: str | None = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    institution: str = Field(max_length=201)
    contactPi: str = Field(max_length=121)
    administrator: str = Field(max_length=161)
    funders: list[Annotated[str, Field(max_length=161)]] = Field(max_length=10)
    subproject: bool


class PrimaryOutcome(Contract):
    measure: str = Field(max_length=451)
    timeFrame: str = Field(max_length=181)


class EvidenceRecord(Contract):
    estimateRows: list[estimate_tables.Row] = Field(
        default_factory=list, max_length=estimate_tables.LIMIT
    )
    pathwayRows: list[pathway_tables.TableRow] = Field(
        default_factory=list, max_length=pathway_tables.LIMIT
    )
    primaryGene: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,45}$")
    primaryOutcomes: list[PrimaryOutcome] | None = Field(default=None, max_length=4)
    primaryOutcomeCount: int | None = Field(default=None, ge=0)
    award: Award | None = None
    pmcid: str | None = Field(default=None, pattern=r"^PMC[1-9][0-9]{0,10}$")
    updatesPmid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,10}$")
    publicationAlerts: list[PublicationAlert] = Field(default_factory=list, max_length=9)
    kind: str
    service: str
    key: str = Field(min_length=1, max_length=128)
    url: str = Field(pattern=r"^https://", max_length=512)
    title: str = Field(min_length=1, max_length=501)
    excerpt: str = Field(min_length=1, max_length=3501)
    detail: str = Field(max_length=1024)
    authors: str = Field(max_length=221)
    doi: str = Field(max_length=161)
    type: str = Field(max_length=512)
    publicationYear: int | None = None
    pmid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,10}$")


class SearchResult(Contract):
    count: int = Field(ge=0)
    records: list[EvidenceRecord]


def validate_result(kind, service, count, records, *, watch=False, screen=False, most=None):
    limit = WATCH_LIMIT if watch and kind == PUBMED and service == NCBI else TOOLS[kind].limit
    if most and kind in STUDIES:
        limit = most
    if screen:
        if kind != PUBMED or watch:
            raise ValueError("Invalid candidate screen")
        limit = topic_screen.LIMIT
    result = SearchResult(count=count, records=records)
    if len(result.records) > min(result.count, limit) or any(
        row.kind != kind
        or row.service != service
        or ((row.pathwayRows or row.estimateRows) and (kind != PMC or service != NCBI))
        or (kind == REPORTER) != (row.award is not None)
        for row in result.records
    ):
        raise ValueError("Records outside tool contract")
    return result


class Column(Contract):
    id: str = Field(pattern=r"^c[1-9][0-9]?$|^c100$")
    label: str = Field(min_length=1, max_length=120)
    kind: Literal["number", "label", "empty"]


class QuestionInput(Contract):
    question: str = Field(min_length=1, max_length=2000)


GoalPhrase = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[\w .()+%:/-]+$")]


class ObjectiveProposal(Contract):
    outcome: GoalPhrase
    exposure: GoalPhrase
    adjustments: list[GoalPhrase] = Field(max_length=4)
    time_to_event: bool

    def check_question(self, question):
        if self.time_to_event and not re.search(
            r"\b(?:time (?:to|until)|survival|duration|how long)\b", question, re.I
        ):
            raise ValueError
        phrases = [self.outcome, self.exposure, *self.adjustments]
        terms = [s.casefold().strip() for s in phrases]
        if len(set(terms)) != len(terms) or any(
            not term or not re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", question.casefold())
            for term in terms
        ):
            raise ValueError


class ChatChoice(Contract):
    tools: list[Annotated[str, Field(pattern=r"^[a-z_]{1,48}$")]] = Field(
        min_length=1, max_length=3
    )


class SkillProposal(Contract):
    skill: (
        Literal[
            "compare_studies",
            "paired_outcomes",
            "forest_plot",
            "kaplan_meier",
            "differential_expression",
            "association",
            "proteomics",
        ]
        | None
    )


class AnnDataProposal(Contract):
    groupBy: Literal["none", "condition", "visit", "both"]
    steps: list[
        Literal[
            "missingness",
            "coverage",
            "complete_visits",
            "sample_ids",
            "donor_summary",
            "paired_change",
            "change_plot",
            "summary_plot",
            "donor_plot",
            "observation_plot",
        ]
    ] = Field(max_length=7)

    @model_validator(mode="after")
    def validate_sequence(self):
        if self.groupBy == "none":
            if self.steps not in ([], ["missingness"]):
                raise ValueError
            return self
        if (
            len(set(self.steps)) != len(self.steps)
            or self.steps[:2] != ["missingness", "coverage"]
            or (
                "paired_change" in self.steps
                and (
                    self.groupBy == "condition"
                    or "donor_summary" not in self.steps[: self.steps.index("paired_change")]
                )
            )
            or ("change_plot" in self.steps and "paired_change" not in self.steps)
            or ("summary_plot" in self.steps and "donor_summary" not in self.steps)
            or ("complete_visits" in self.steps and self.groupBy == "condition")
            or any(step.endswith("_plot") for step in self.steps[:-1])
        ):
            raise ValueError
        return self


class PlanningInput(QuestionInput):
    columns: list[Column] = Field(min_length=1, max_length=100)


class SchemaField(Contract):
    table: Literal["A", "B"] | None = None
    definition: str | None = Field(
        default=None, min_length=1, max_length=160, pattern=r"^[\w .()+%:/,-]+$"
    )
    unit: str | None = Field(default=None, min_length=1, max_length=32, pattern=r"^[\w .()+%:/-]+$")
    id: str = Field(pattern=r"^c(?:[1-9][0-9]?|100)$")
    label: str = Field(min_length=1, max_length=60, pattern=r"^[\w .()+%:/-]+$")


class SchemaInput(QuestionInput):
    columns: list[SchemaField] = Field(min_length=2, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if (
            len(self.question) > 500
            or "@" in self.question
            or len({c.id for c in self.columns}) != len(self.columns)
            or len({c.label.strip().casefold() for c in self.columns}) != len(self.columns)
            or any(not c.label.strip() for c in self.columns)
            or {c.table for c in self.columns} not in ({None}, {"A"}, {"A", "B"})
            or any((c.unit or c.definition) and not c.table for c in self.columns)
            or sum(len(c.definition or "") + len(c.unit or "") for c in self.columns) > 4000
        ):
            raise ValueError
        return self


class SchemaRole(Contract):
    phrase: GoalPhrase
    column: str | None


class SchemaProposal(Contract):
    exposure: SchemaRole
    outcome: SchemaRole
    adjustments: list[SchemaRole] = Field(max_length=4)

    def check_mapping(self, question, columns):
        roles = [self.exposure, self.outcome, *self.adjustments]
        ids = [role.column for role in roles if role.column is not None]
        if len(set(ids)) != len(ids) or not set(ids) <= {c.id for c in columns}:
            raise ValueError
        ObjectiveProposal(
            exposure=self.exposure.phrase,
            outcome=self.outcome.phrase,
            adjustments=[role.phrase for role in self.adjustments],
            time_to_event=False,
        ).check_question(question)
        return self.model_dump()


class ComputationField(Contract):
    id: str = Field(pattern=r"^c(?:[1-9][0-9]?|100)$")
    label: str = Field(min_length=1, max_length=60)
    kind: Literal["continuous", "binary", "category"]


class ComputationInput(QuestionInput):
    cohorts: Literal[2] | None = Field(default=None, exclude_if=lambda v: v is None)
    columns: list[ComputationField] = Field(min_length=2, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if len({c.id for c in self.columns}) != len(self.columns) or any(
            not c.label.strip() for c in self.columns
        ):
            raise ValueError
        return self


class ComputationProposal(Contract):
    method: Literal["groups", "curve", "linear", "logistic"]
    outcome: str
    exposure: str
    adjust: list[str] = Field(max_length=4)

    def check_columns(self, columns):
        kinds = {c.id: c.kind for c in columns}
        keys = [self.outcome, self.exposure, *self.adjust]
        if len(set(keys)) != len(keys) or not set(keys) <= kinds.keys():
            raise ValueError
        if kinds[self.outcome] != ("binary" if self.method == "logistic" else "continuous"):
            raise ValueError
        exposure = kinds[self.exposure]
        if self.method in ("groups", "curve"):
            if self.adjust or (self.method == "curve") != (exposure == "continuous"):
                raise ValueError
        elif (self.method == "linear" and not self.adjust) or any(
            kinds[k] == "category" for k in keys[1:]
        ):
            raise ValueError
        return self.model_dump()


ComputationSignal = Literal["incomplete", "reversal", "influence", "curvature", "sparse"]
Check = Literal["retain", "compare", "curvature", "interactions"]


class RefinementInput(QuestionInput):
    family: Literal["linear", "logistic"]
    diagnostics: list[ComputationSignal] = Field(max_length=5)
    options: list[Check] = Field(min_length=1, max_length=4)


class RefinementProposal(Contract):
    action: Check


class MeasurementProposal(Contract):
    operation: Literal["paired", "visits", "unclear", "unsupported"]
    participant: str | None
    first: str | None
    second: str | None

    def check_columns(self, columns):
        kinds = {c.id: c.kind for c in columns}
        selected = [k for k in (self.participant, self.first, self.second) if k is not None]
        if (
            (self.operation in ("unclear", "unsupported") and selected)
            or len(selected) != len(set(selected))
            or any(kinds.get(k) not in ("number", "label") for k in selected)
            or any(k is not None and kinds[k] != "number" for k in (self.first, self.second))
        ):
            raise ValueError
        return self.model_dump()


class Arguments(Contract):
    x: str
    y: str | None
    missing: Literal["blank", "common"]


class Proposal(Arguments):
    operation: Literal["summary", "counts", "groups", "scatter", "followup"]


class WorkflowProposal(Contract):
    steps: list[Proposal] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def distinct_steps(self):
        if len({(s.operation, s.x, s.y) for s in self.steps}) != len(self.steps):
            raise ValueError("Choose distinct steps.")
        if len({s.missing for s in self.steps}) != 1:
            raise ValueError("Use one missing-value rule throughout.")
        return self


CheckSignal = Literal[
    "incomplete_pairs",
    "undefined_correlation",
    "missing_measure",
    "group_totals",
    "baseline_coverage",
]


class CheckOption(Contract):
    basis: int = Field(ge=1, le=3)
    signal: CheckSignal
    observed: int = Field(ge=0, le=10000)
    measure: str = Field(min_length=1, max_length=120)
    group: str | None = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def check_labels(self):
        grouped = self.signal in ("missing_measure", "group_totals", "baseline_coverage")
        if grouped != (self.group is not None) or not self.measure.strip():
            raise ValueError
        if self.group is not None and (not self.group.strip() or self.group == self.measure):
            raise ValueError
        return self


class NextCheckInput(QuestionInput):
    total: int = Field(ge=1, le=10000)
    missing: Literal["common", "blank"]
    options: list[CheckOption] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_counts(self):
        for item in self.options:
            if item.observed > self.total or (
                item.observed == self.total and item.signal != "undefined_correlation"
            ):
                raise ValueError
        return self


class NextCheckProposal(Contract):
    choice: int = Field(ge=0, le=8)


class FitProposal(Arguments):
    operation: Literal["ols", "theil_sen"]
    y: str
    xScale: Literal["linear", "log10"]
    yScale: Literal["linear", "log10"]


class DatasetSource(Contract):
    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=120)
    version: str = Field(pattern="^[0-9a-f]{64}$")
    fields: list[Column] = Field(min_length=1, max_length=100)


class DatasetInput(Contract):
    question: str = Field(min_length=1, max_length=2000)
    sources: list[DatasetSource] = Field(min_length=1, max_length=20)


class DatasetProposal(Contract):
    dataset: str = Field(min_length=1, max_length=40)
    analysis: Proposal | None


class DraftProposal(Arguments):
    figure: Literal["none", "histogram"] = "none"
    operation: Literal["bootstrap_mean", "bootstrap_median", "paired_change"]


@dataclass(frozen=True)
class Planner:
    id: str
    name: str
    output: type[Contract]
    inputs: type[Contract] = PlanningInput
    transfer: str = "Question, column IDs, labels and types"
    version: int = 1
    timeout: int = 30


PLANNERS = {
    "schema": Planner(
        "plan_schema",
        "Match a research question to saved table headings",
        SchemaProposal,
        inputs=SchemaInput,
        transfer="Reviewed question, headings, column IDs and optional table letters, definitions and units",
        version=2,
    ),
    "computation": Planner(
        "plan_computation",
        "Choose a bounded statistical analysis",
        ComputationProposal,
        inputs=ComputationInput,
        transfer="Reviewed objective, eligible column IDs, names and types",
    ),
    "refinement": Planner(
        "plan_refinement",
        "Choose a diagnostic after a checked fit",
        RefinementProposal,
        inputs=RefinementInput,
        transfer="Reviewed objective, model family, diagnostic flags and allowed checks",
    ),
    "objective": Planner(
        "plan_objective",
        "Identify the study question and variable roles",
        ObjectiveProposal,
        inputs=QuestionInput,
        transfer="Reviewed research question only",
    ),
    "chat": Planner(
        "plan_chat",
        "Select a research or table workflow",
        ChatChoice,
        inputs=QuestionInput,
        transfer="Standalone question and available tool descriptions",
        version=2,
    ),
    "anndata": Planner(
        "plan_anndata",
        "Plan AnnData annotation and donor checks",
        AnnDataProposal,
        inputs=QuestionInput,
        transfer="Reviewed question only",
    ),
    "skill": Planner(
        "suggest_skill",
        "Suggest a research skill",
        SkillProposal,
        inputs=QuestionInput,
        transfer="Reviewed question only",
    ),
    "dataset": Planner(
        "plan_dataset",
        "Match a public dataset",
        DatasetProposal,
        inputs=DatasetInput,
        version=2,
        transfer="Question, approved dataset IDs, titles and column descriptions",
    ),
    "next_check": Planner(
        "plan_next_check",
        "Choose a diagnostic follow-up for a table",
        NextCheckProposal,
        inputs=NextCheckInput,
        version=2,
        transfer="Reviewed question, missing rule, step numbers, diagnostic flags, aggregate counts and selected column labels",
    ),
    "measurement": Planner(
        "plan_measurement", "Map paired or longitudinal project measurements", MeasurementProposal
    ),
    "workflow": Planner(
        "plan_workflow", "Plan a descriptive table workflow", WorkflowProposal, version=2
    ),
    "browser": Planner("plan_browser", "Propose a browser calculation", Proposal, version=2),
    "fit": Planner("plan_fit", "Propose a two-column Python line fit", FitProposal),
    "python": Planner("plan_python", "Propose a Python draft", DraftProposal, version=2),
}


def search_manifest(name, service, review):
    tool = TOOLS[name]
    return {
        "name": name,
        **route_for(name, service).disclosure(name),
        **({"candidateLimit": topic_screen.LIMIT} if name == PUBMED else {}),
        **(
            {"publicationSearch": bibliography_disclosure()}
            if name == PUBMED and service == NCBI
            else {}
        ),
        **({"registrySearch": registry_disclosure()} if name == TRIALS else {}),
        **({"recipientSearch": portfolio_disclosure()} if name == REPORTER else {}),
        "reviewRequired": name in review,
        "service": service,
        "description": tool.description + (f" via {service}" if name in (PMC, PUBMED, WEB) else ""),
        "transfer": "first term" if tool.single else "search terms",
    }


def contracts(available, review=frozenset()):
    """Only describe the caller's enabled routes. Planners always need separate user consent."""
    for name in TOOLS:
        if service := available.get(name):
            yield {
                **search_manifest(name, service, review),
                "access": "review" if name in review else "read",
                "terms": "Provider terms and individual record licenses apply.",
                "failures": [
                    "disabled",
                    "invalid_input",
                    "timeout",
                    "rate_limited",
                    "unavailable",
                    "invalid_response",
                ],
                "inputSchema": SearchArguments.model_json_schema(),
                "outputSchema": SearchResult.model_json_schema(),
            }
    for planner in PLANNERS.values():
        yield {
            "toolId": planner.id,
            "toolVersion": planner.version,
            "name": planner.name,
            "timeoutSeconds": planner.timeout,
            "access": "review",
            "destination": "Selected permitted model",
            "transfer": planner.transfer,
            "terms": "Configured model terms apply. Solvio templates use Apache-2.0.",
            "requestLimit": 1,
            "failures": ["denied", "invalid_input", "rate_limited", "no_plan"],
            "inputSchema": planner.inputs.model_json_schema(),
            "outputSchema": planner.output.model_json_schema(),
        }
