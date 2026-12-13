"""A researcher-selected funding record, then two separately approved ID lookups."""

import re

from .ncbi import NCBI
from .publications import PMID
from .reporter import CORE
from .search_http import linked_route
from .sources import PUBMED, REPORTER, TOOLS

TOOLS_REQUIRED = [REPORTER, PUBMED]


def selected(parent, application):
    if (
        not parent
        or parent.mode not in ("research", "deep")
        or parent.status != "complete"
        or REPORTER not in parent.tools
    ):
        return None
    for row in parent.sources:
        award = row.get("award") or {}
        core = award.get("coreProject")
        if (
            row.get("kind") == row.get("service") == REPORTER
            and award.get("applicationId") == application
            and row["key"] == f"Application {application}"
            and core
            and re.fullmatch(CORE, core)
        ):
            return {"turn": str(parent.pk), "applicationId": application, "coreProject": core}
    return None


def identifiers(kind, terms):
    if not isinstance(terms, list) or not 1 <= len(terms) <= TOOLS[REPORTER].limit:
        raise ValueError
    if kind == REPORTER and len(terms) == 1 and re.fullmatch(CORE, terms[0]):
        return terms
    if kind == PUBMED and len(set(terms)) == len(terms) and all(PMID.fullmatch(t) for t in terms):
        return terms
    raise ValueError


def preview(plan, available):
    link = plan["projectLink"]
    queries = []
    for kind in plan["sources"]:
        service = available[kind]
        terms = [link["coreProject"]] if kind == REPORTER else link["pmids"]
        queries.append(
            {
                **linked_route(kind, service).disclosure(kind),
                "kind": kind,
                "service": service,
                "query": ",".join(identifiers(kind, terms)),
                "transfer": "core project number" if kind == REPORTER else "PubMed IDs",
                "limit": TOOLS[REPORTER].limit if kind == REPORTER else len(terms),
            }
        )
    return queries


def matches(turn, available):
    plan = turn.plan
    link = plan["projectLink"]
    if (
        turn.mode != "research"
        or turn.tools != TOOLS_REQUIRED
        or not plan.get("policy")
        or not plan.get("reviewId")
        or available.get(PUBMED) != NCBI
        or available.get(REPORTER) != REPORTER
        or turn.sources
        or turn.attachment
    ):
        return False
    if "pmids" in link:
        if len(turn.searches) != 1 or plan["sources"] != TOOLS_REQUIRED:
            return False
        first = turn.searches[0]
        if (
            first["kind"] != REPORTER
            or first["service"] != REPORTER
            or first["query"] != link["coreProject"]
            or first["linkedPmids"] != link["pmids"]
        ):
            return False
    elif turn.searches or plan["sources"] != [REPORTER]:
        return False
    return plan["queries"] == preview(plan, available)
