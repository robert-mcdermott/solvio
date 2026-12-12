"""Deployment and lab routing for fixed, read-only research services."""

from hashlib import sha256
from typing import NamedTuple

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .ncbi import NCBI
from .search_http import EUROPE, ROUTES, route_for
from .sources import (
    ALEX,
    CHEMBL,
    ENSEMBL,
    GENE,
    GEO,
    PMC,
    PUBMED,
    REACTOME,
    SEMANTIC,
    TARGETS,
    TOOLS,
    TRIALS,
    UNIPROT,
)

SERVICES = {
    "ncbi": (NCBI, (GENE, GEO)),
    "europe_pmc": (EUROPE, (PMC,)),
    "clinical_trials": (TRIALS, (TRIALS,)),
    "openalex": (ALEX, (ALEX,)),
    "semantic_scholar": (SEMANTIC, (SEMANTIC,)),
    "uniprot": (UNIPROT, (UNIPROT,)),
    "ensembl": (ENSEMBL, (ENSEMBL,)),
    "reactome": (REACTOME, (REACTOME,)),
    "open_targets": (TARGETS, (TARGETS,)),
    "chembl": (CHEMBL, (CHEMBL,)),
}


def load_search(env):
    provider = env.get("SOLVIO_PUBMED_PROVIDER", "europe_pmc")
    if provider not in {"ncbi", "europe_pmc"}:
        raise ImproperlyConfigured("SOLVIO_PUBMED_PROVIDER must be ncbi or europe_pmc.")
    raw = env.get("SOLVIO_SEARCH_SERVICES")
    enabled = set(SERVICES) if raw is None else {s.strip() for s in raw.split(",") if s.strip()}
    if enabled - SERVICES.keys():
        raise ImproperlyConfigured("Unknown SOLVIO_SEARCH_SERVICES entry. See docs/search.md.")
    routes = {}
    for key, (label, tools) in SERVICES.items():
        if key in enabled:
            routes.update(dict.fromkeys(tools, label))
            if key == provider:
                routes[PUBMED] = label
    if routes.items() - ROUTES.keys():
        raise ImproperlyConfigured("A search service has no public request policy.")
    return routes


class SearchAccess(NamedTuple):
    services: dict[str, str]
    review: frozenset[str]


def search_access(lab=None) -> SearchAccess:
    """Bind both direct and review-first permissions to the approved provider."""
    available = settings.SEARCH_SERVICES
    if lab is None or lab.search_policy is None:
        return SearchAccess(available, frozenset())
    enabled, review = {}, set()
    for name, service in available.items():
        rule = lab.search_policy.get(name)
        if rule == {"review": service}:
            review.add(name)
        elif rule != service:
            continue
        enabled[name] = service
    return SearchAccess(enabled, frozenset(review))


def enabled_services(lab=None):
    return search_access(lab).services


def signature(lab=None):
    enabled, review = search_access(lab)
    policy = sorted(
        (name, service, route_for(name, service), TOOLS[name].limit)
        for name, service in enabled.items()
    )
    if review:
        policy = (policy, sorted(review))
    return sha256(repr(policy).encode()).hexdigest()


def public_tools(lab=None):
    enabled, review = search_access(lab)
    return [
        {
            "name": t.name,
            **route_for(t.name, service).disclosure(t.name),
            "reviewRequired": t.name in review,
            "service": service,
            "description": t.description + (f" via {service}" if t.name in (PMC, PUBMED) else ""),
        }
        for t in TOOLS.values()
        if (service := enabled.get(t.name))
    ]


def permitted_search(mode, tools, lab=None):
    enabled = enabled_services(lab)
    if tools:
        return mode in ("research", "deep") and set(tools) <= enabled.keys()
    if mode in ("chat", "collection"):
        return True
    return (TRIALS if mode == "trials" else PUBMED) in enabled
