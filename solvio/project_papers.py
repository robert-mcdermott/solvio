"""Resolve selected awards, inventory exact project links and scope abstract reports."""

import re

from .cohort_reviews import digest
from .ncbi import NCBI
from .publications import PMID
from .reporter import CORE, PUBLICATION_LIMIT
from .search_http import linked_route, project_publication_disclosure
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
    if "portfolio" in parent.plan:
        if len(parent.searches) != 1 or parent.tools != [REPORTER]:
            return None
        trace = parent.searches[0]
        portfolio = trace.get("portfolio", {})
        rows = portfolio.get("rows", [])
        if (
            trace.get("kind") != REPORTER
            or trace.get("service") != REPORTER
            or trace.get("failure")
            or trace.get("kept") != len(rows)
            or portfolio.get("recipient") != parent.plan["portfolio"]["recipient"]
        ):
            return None
        matches = [r for r in rows if r.get("id") == application]
        if len(matches) != 1:
            return None
        core = matches[0].get("core")
        if isinstance(core, str) and re.fullmatch(CORE, core):
            return {"turn": str(parent.pk), "applicationId": application, "coreProject": core}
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


# The most papers that one request fetches by their PubMed numbers.
MOST_PMIDS = 20


def identifiers(kind, terms):
    most = MOST_PMIDS if kind == PUBMED else TOOLS[REPORTER].limit
    if not isinstance(terms, list) or not 1 <= len(terms) <= most:
        raise ValueError
    if kind == REPORTER and len(terms) == 1 and re.fullmatch(CORE, terms[0]):
        return terms
    if kind == PUBMED and len(set(terms)) == len(terms) and all(PMID.fullmatch(t) for t in terms):
        return terms
    raise ValueError


MAX_PROJECTS = 5
BATCH = 5
MAX_ABSTRACTS = 2 * BATCH


def inventory(parent, applications):
    """Resolve each distinct core against the same saved funding search."""
    projects = []
    cores = set()
    for application in applications:
        row = selected(parent, application)
        if not row or row["coreProject"] in cores:
            return None
        cores.add(row["coreProject"])
        projects.append({"applicationId": application, "coreProject": row["coreProject"]})
    return {"turn": str(parent.pk), "projects": projects}


def report(parent, pmids, policy):
    if (
        not parent
        or parent.status != "complete"
        or parent.mode != "research"
        or parent.tools != TOOLS_REQUIRED
        or parent.plan.get("policy") != policy
        or parent.plan.get("sources") != [REPORTER]
        or len(set(pmids)) != len(pmids)
    ):
        return None
    link = parent.plan.get("projectLink", {})
    projects = link.get("projects", [])
    if "pmids" in link or not projects or len(projects) != len(parent.searches):
        return None
    found = set()
    selected_projects = []
    for project, trace in zip(projects, parent.searches, strict=True):
        ids = trace.get("linkedPmids", [])
        if (
            trace.get("kind") != REPORTER
            or trace.get("service") != REPORTER
            or trace.get("query") != project["coreProject"]
            or trace.get("limit") != PUBLICATION_LIMIT
            or trace.get("failure")
            or trace.get("kept") != len(ids)
        ):
            return None
        members = set(ids)
        chosen = [uid for uid in pmids if uid in members]
        found.update(chosen)
        selected_projects.append(
            {
                **project,
                "pmids": chosen,
                "linked": len(ids),
                "checked": trace["checked"],
                "reported": trace["count"],
                "time": trace["time"],
            }
        )
    if set(pmids) != found:
        return None
    return {"turn": str(parent.pk), "projects": selected_projects, "pmids": pmids}


def funding_scope(link, pmids):
    """Keep only project associations relevant to this selection."""
    selected = set(pmids)
    projects = [
        {**p, "pmids": [uid for uid in p["pmids"] if uid in selected]} for p in link["projects"]
    ]
    payload = {"turn": link["turn"], "projects": projects}
    return {**payload, "digest": digest(payload)}


def valid_scope(plan):
    scope = plan["fundingLinks"]
    if "bibliography" in plan:
        ids = plan["bibliography"]["linkedIds"]
    elif "inventoryReview" in plan:
        ids = plan["inventoryReview"]["pmids"]
    else:
        ids = [p["pmid"] for p in plan["combinedReview"]["papers"]]
    return scope == funding_scope(scope, ids) and set(ids) == {
        uid for p in scope["projects"] for uid in p["pmids"]
    }


def citation_map(scope, sources, used):
    """Citations use the current report's numbering, never the parent batch's."""
    numbers = {r["key"][5:]: i for i, r in enumerate(sources, 1) if i in used}
    return [
        {
            "coreProject": p["coreProject"],
            "linkedIds": p["linked"],
            "citations": sorted(numbers[uid] for uid in p["pmids"] if uid in numbers),
        }
        for p in scope["projects"]
    ]


def batches(link):
    ids = link["pmids"]
    return [ids[i : i + BATCH] for i in range(0, len(ids), BATCH)]


def collection_preview(link, available):
    projects = link["projects"]
    cores = [p["coreProject"] for p in projects]
    if (
        not 1 <= len(cores) <= MAX_PROJECTS
        or len(set(cores)) != len(cores)
        or any(not re.fullmatch(CORE, core) for core in cores)
    ):
        raise ValueError
    if "pmids" in link:
        ids = link["pmids"]
        if (
            not 1 <= len(ids) <= MAX_ABSTRACTS
            or len(set(ids)) != len(ids)
            or set(ids) != {uid for p in projects for uid in p["pmids"]}
        ):
            raise ValueError
        kind, groups = PUBMED, batches(link)
    else:
        kind, groups = REPORTER, [[core] for core in cores]
    service = available[kind]
    return [
        {
            **(
                project_publication_disclosure()
                if kind == REPORTER
                else linked_route(kind, service).disclosure(kind)
            ),
            "kind": kind,
            "service": service,
            "query": ",".join(identifiers(kind, group)),
            "transfer": "core project number" if kind == REPORTER else "PubMed IDs",
            "limit": PUBLICATION_LIMIT if kind == REPORTER else len(group),
        }
        for group in groups
    ]


def coverage(traces):
    sets = [set(t["linkedPmids"]) for t in traces]
    all_ids = set().union(*sets)
    shared = sum(sum(uid in group for group in sets) > 1 for uid in all_ids)
    checked = sum(t["checked"] for t in traces)
    reported = sum(t["count"] for t in traces)
    total = len(all_ids)
    distinct = "distinct PubMed ID" if total == 1 else "distinct PubMed IDs"
    scope = "one core project" if len(sets) == 1 else f"{len(sets)} core projects"
    summary = (
        f"**{total:,} {distinct}** across {scope}. "
        f"RePORTER returned {checked:,} of {reported:,} reported links. "
    )
    if len(sets) > 1:
        shared_label = "ID appears" if shared == 1 else "IDs appear"
        summary += f"{shared:,} {shared_label} under multiple projects. "
    unmatched = checked - sum(map(len, sets))
    if unmatched:
        summary += f"Solvio removed {unmatched:,} duplicate or unmatched rows within projects. "
    if checked < reported:
        summary += "Coverage is partial. "
    if total:
        summary += "Choose papers below to compare their abstracts."
    else:
        summary += "No exact publication links were retained."
    return summary


def preview(plan, available):
    link = plan["projectLink"]
    if "projects" in link:
        return collection_preview(link, available)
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
    if "projects" in link:
        return (
            not turn.searches
            and plan["sources"] == ([PUBMED] if "pmids" in link else [REPORTER])
            and plan["queries"] == preview(plan, available)
        )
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
