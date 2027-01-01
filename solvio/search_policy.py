"""Deployment and lab routing for fixed, read-only research services."""

from hashlib import sha256
from typing import NamedTuple

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .ncbi import NCBI
from .search_http import EUROPE, ROUTES, route_for
from .sources import (
    ALEX,
    CBIO,
    CELLS,
    CHEMBL,
    ENSEMBL,
    GENE,
    GEO,
    PMC,
    PUBMED,
    REACTOME,
    REPORTER,
    SEMANTIC,
    TARGETS,
    TOOLS,
    TRIALS,
    UNIPROT,
    WEB,
)
from .tool_health import latest
from .tool_registry import search_manifest
from .web_search import DUCK, SERPER

SERVICES = {
    "duckduckgo": (DUCK, (WEB,)),
    "serper": (SERPER, (WEB,)),
    "ncbi": (NCBI, (GENE, GEO)),
    "europe_pmc": (EUROPE, (PMC,)),
    "nih_reporter": (REPORTER, (REPORTER,)),
    "clinical_trials": (TRIALS, (TRIALS,)),
    "openalex": (ALEX, (ALEX,)),
    "semantic_scholar": (SEMANTIC, (SEMANTIC,)),
    "uniprot": (UNIPROT, (UNIPROT,)),
    "ensembl": (ENSEMBL, (ENSEMBL,)),
    "reactome": (REACTOME, (REACTOME,)),
    "open_targets": (TARGETS, (TARGETS,)),
    "chembl": (CHEMBL, (CHEMBL,)),
    "cbioportal": (CBIO, (CBIO,)),
    "cellxgene": (CELLS, (CELLS,)),
}


def load_search(env):
    provider = env.get("SOLVIO_PUBMED_PROVIDER", "ncbi")
    if provider not in {"ncbi", "europe_pmc"}:
        raise ImproperlyConfigured("SOLVIO_PUBMED_PROVIDER must be ncbi or europe_pmc.")
    web = env.get("SOLVIO_WEB_SEARCH_PROVIDER", "duckduckgo")
    if web not in {"duckduckgo", "serper", "off"}:
        raise ImproperlyConfigured("SOLVIO_WEB_SEARCH_PROVIDER must be duckduckgo, serper or off.")
    raw = env.get("SOLVIO_SEARCH_SERVICES")
    enabled = set(SERVICES) if raw is None else {s.strip() for s in raw.split(",") if s.strip()}
    if enabled - SERVICES.keys():
        raise ImproperlyConfigured("Unknown SOLVIO_SEARCH_SERVICES entry. See docs/search.md.")
    routes = {}
    for key, (label, tools) in SERVICES.items():
        if WEB in tools and key != web:
            continue
        if key in enabled:
            routes.update(dict.fromkeys(tools, label))
            if key == provider:
                routes[PUBMED] = label
    if routes.get(WEB) == SERPER and not env.get("SERPER_API_KEY", "").strip():
        raise ImproperlyConfigured("Serper web search needs SERPER_API_KEY.")
    if routes.items() - ROUTES.keys():
        raise ImproperlyConfigured("A search service has no public request policy.")
    return routes


class SearchAccess(NamedTuple):
    services: dict[str, str]
    review: frozenset[str]


def search_access(lab=None) -> SearchAccess:
    """Bind both direct and review-first permissions to the approved provider."""
    available = settings.SEARCH_SERVICES
    if lab is None:
        return SearchAccess(available, frozenset())
    if lab.search_policy is None:
        return SearchAccess(available, frozenset({WEB} & available.keys()))
    enabled, review = {}, set()
    for name, service in available.items():
        rule = lab.search_policy.get(name)
        if rule == {"review": service}:
            review.add(name)
        elif rule != service:
            continue
        if name == WEB:
            review.add(name)
        enabled[name] = service
    return SearchAccess(enabled, frozenset(review))


def enabled_services(lab=None):
    return search_access(lab).services


def signature(lab=None):
    enabled, review = search_access(lab)
    policy = sorted(
        (name, service, route_for(name, service), TOOLS[name]) for name, service in enabled.items()
    )
    if review:
        policy = (policy, sorted(review))
    return sha256(repr(policy).encode()).hexdigest()


def public_tools(lab=None):
    enabled, review = search_access(lab)
    return [
        {**search_manifest(name, service, review), "health": latest(name, service)}
        for name in TOOLS
        if (service := enabled.get(name))
    ]


def permitted_search(mode, tools, lab=None):
    enabled = enabled_services(lab)
    if tools:
        return mode in ("research", "deep") and set(tools) <= enabled.keys()
    if mode in ("chat", "collection"):
        return True
    return (TRIALS if mode == "trials" else PUBMED) in enabled
