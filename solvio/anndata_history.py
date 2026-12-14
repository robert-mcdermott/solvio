"""Private, immutable AnnData summaries. The original dataset never enters a project."""

import hashlib
import json
from typing import Literal

from django.core import signing
from pydantic import Field

from .anndata_contract import Coverage, Report, SummaryMapping
from .tool_registry import AnnDataProposal
from .visit_contract import Contract, Hex

OPERATIONS = ("ad-coverage", "ad-annotations", "ad-summary")
RECEIPT = "X-Solvio-Inspection"


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def signer(owner):
    return signing.TimestampSigner(salt=f"solvio.anndata.v1.{owner}")


class Proposal(Contract):
    intent: AnnDataProposal
    source: Literal["Browser rules", "Saved workflow", "Model proposal", "Manual mapping"]
    edited: bool
    reusedWorkflowSha256: Hex | None = None


class Summary(Contract):
    report: Report
    coverage: Coverage | None
    proposal: Proposal
    metric: Literal["Donors", "Observations", "Donor medians", "Paired change"] | None

    def check(self):
        intent = self.proposal.intent
        steps = intent.steps
        if not steps or (self.proposal.source == "Saved workflow") != bool(
            self.proposal.reusedWorkflowSha256
        ):
            raise ValueError
        if bool(self.metric) != steps[-1].endswith("_plot"):
            raise ValueError
        if self.coverage is None:
            if intent.groupBy != "none":
                raise ValueError
            return
        plan = self.coverage.plan
        mapping = plan.mapping
        if isinstance(mapping, SummaryMapping):
            field = self.report.inventory.fields.get(mapping.measurement)
            summaries = [v.summary for g in self.coverage.groups for v in g.visits]
            if (
                not field
                or not field.numeric
                or not field.distinct
                or any(item is None for item in summaries)
                or sum(item.missing for item in summaries) != field.missing
            ):
                raise ValueError
        if (
            isinstance(mapping, SummaryMapping) != ("donor_summary" in steps)
            or bool(plan.pair) != ("paired_change" in steps)
            or (self.metric == "Paired change" and not plan.pair)
            or (self.metric == "Donor medians" and "donor_summary" not in steps)
            or plan.sha256 != self.report.inventory.sha256
            or plan.image != self.report.image
            or bool(mapping.condition) != (intent.groupBy in ("condition", "both"))
            or bool(mapping.visit) != (intent.groupBy in ("visit", "both"))
            or bool(mapping.sample) != ("sample_ids" in steps)
            or ("complete_visits" in steps and self.coverage.groups[0].at_all_visits is None)
        ):
            raise ValueError


class Save(Contract):
    title: str = Field(min_length=1, max_length=100)
    snapshot: Summary
    inspectionReceipt: str = Field(max_length=200)
    coverageReceipt: str | None = Field(default=None, max_length=200)

    def verified(self, owner):
        # Only the bridge issues these short-lived receipts, after runner validation.
        data = self.snapshot.model_dump(by_alias=True, exclude_unset=True)
        for key, receipt in (
            ("report", self.inspectionReceipt),
            ("coverage", self.coverageReceipt),
        ):
            if data[key] is None and receipt is None:
                continue
            if not receipt or signer(owner).unsign(receipt, max_age=86400) != fingerprint(
                data[key]
            ):
                raise ValueError
        self.snapshot.check()
        return canonical(data)
