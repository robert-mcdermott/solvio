"""Fixed public search routes. Source parsers never receive an HTTP client."""

import asyncio
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from django.conf import settings

from . import funding, ncbi, pubmed_inventory, reporter, topic_screen, trial_registry
from .ncbi import NCBI
from .outbound import AccessChanged, before_request, services
from .publications import PMID, add_alerts, doi, publication_alerts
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
    annotation,
    closeness,
    full_text,
    literature,
    open_article,
    samples,
    summaries_for,
)
from .web_search import DUCK, SERPER, listings

EUROPE = "Europe PMC"
LARGEST = 100
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TARGET_QUERY = """query Find($q:String!){search(queryString:$q,entityNames:["target","disease"],page:{index:0,size:3}){total hits{id name description entity}}}"""


@dataclass(frozen=True)
class Route:
    url: str
    follow_up: str = ""
    identifiers: str = ""
    database: str = ""
    method: str = "GET"
    linked_url: str = ""

    def steps(self, kind):
        return 1 + (TOOLS[kind].limit if kind == PMC else int(bool(self.follow_up)))

    def disclosure(self, kind):
        limit = TOOLS[kind].limit
        return {
            "toolId": TOOLS[kind].id,
            "toolVersion": TOOLS[kind].version,
            "timeoutSeconds": TOOLS[kind].timeout,
            "destination": urlsplit(self.url).hostname,
            "limit": limit,
            "requestLimit": self.steps(kind) + int(kind == PUBMED),
            **({"transientRetries": 1} if kind == PUBMED else {}),
            "identifiers": self.identifiers,
        }


def ncbi_route(database, identifiers):
    action = "efetch" if database == "pubmed" else "esummary"
    return Route(f"{EUTILS}/esearch.fcgi", f"{EUTILS}/{action}.fcgi", identifiers, database)


ROUTES = {
    (WEB, DUCK): Route("https://html.duckduckgo.com/html/"),
    (WEB, SERPER): Route("https://google.serper.dev/search", method="POST"),
    (PUBMED, EUROPE): Route(f"{EPMC}/search"),
    (PMC, EUROPE): Route(f"{EPMC}/search", f"{EPMC}/{{id}}/fullTextXML", "PMC IDs"),
    (PUBMED, NCBI): ncbi_route("pubmed", "PubMed IDs"),
    (GENE, NCBI): ncbi_route("gene", "Gene IDs"),
    (GEO, NCBI): ncbi_route("gds", "GEO record IDs"),
    (REPORTER, REPORTER): Route(
        "https://api.reporter.nih.gov/v2/projects/search",
        method="POST",
        linked_url="https://api.reporter.nih.gov/v2/publications/search",
    ),
    (TRIALS, TRIALS): Route("https://clinicaltrials.gov/api/v2/studies"),
    (ALEX, ALEX): Route("https://api.openalex.org/works"),
    (SEMANTIC, SEMANTIC): Route("https://api.semanticscholar.org/graph/v1/paper/search"),
    (ENSEMBL, ENSEMBL): Route("https://rest.ensembl.org/lookup/symbol/homo_sapiens/{symbol}"),
    (UNIPROT, UNIPROT): Route("https://rest.uniprot.org/uniprotkb/search"),
    (REACTOME, REACTOME): Route("https://reactome.org/ContentService/search/query"),
    (TARGETS, TARGETS): Route("https://api.platform.opentargets.org/api/v4/graphql", method="POST"),
    (CHEMBL, CHEMBL): Route("https://www.ebi.ac.uk/chembl/api/data/molecule/search.json"),
    # The list of all studies. Solvio keeps it and searches it itself.
    (CBIO, CBIO): Route("https://api.cbioportal.org/api/studies"),
    (CELLS, CELLS): Route("https://api.cellxgene.cziscience.com/curation/v1/datasets"),
}


def route_for(kind, service):
    route = ROUTES.get((kind, service))
    if not route:
        raise AccessChanged
    return route


def linked_route(kind, service):
    route = route_for(kind, service)
    if kind == REPORTER and service == REPORTER:
        return Route(route.linked_url, method="POST")
    if kind == PUBMED and service == NCBI:
        return Route(route.follow_up, database="pubmed")
    raise AccessChanged


def article_services(enabled=None):
    """Who can send the text of an open-access article, in the order to ask them.

    A lab that limits its sources must have approved PubMed Central. NCBI also needs PubMed
    through NCBI. A deployment without Europe PMC can still use NCBI, which it allows.
    """
    enabled = services() if enabled is None else enabled
    open_access = PMC in enabled or PMC not in settings.SEARCH_SERVICES
    ncbi_too = open_access and enabled.get(PUBMED) == NCBI
    return [NCBI] * ncbi_too + [EUROPE] * (enabled.get(PMC) == EUROPE)


WATCH_PAGES = 10
WATCH_LIMIT = WATCH_PAGES * TOOLS[PUBMED].limit


def bibliography_disclosure(spec=None):
    if spec and "linkedIds" in spec:
        count = len(spec["linkedIds"])
        size = pubmed_inventory.BATCH
        return {
            **linked_route(PUBMED, NCBI).disclosure(PUBMED),
            "transfer": "PubMed IDs",
            "limit": count,
            "pageSize": size,
            "requestLimit": (count + size - 1) // size + 2,
            "timeoutSeconds": 120,
        }
    return {
        **route_for(PUBMED, NCBI).disclosure(PUBMED),
        "limit": pubmed_inventory.LIMIT,
        "pageSize": pubmed_inventory.BATCH,
        # One ID search, one shared transient retry and one possible in-flight
        # request lost at a worker interruption. Recovery disables further retries.
        "requestLimit": pubmed_inventory.MAX_BATCHES + 3,
        "timeoutSeconds": 120,
    }


def registry_disclosure():
    return {
        **route_for(TRIALS, TRIALS).disclosure(TRIALS),
        "limit": trial_registry.LIMIT,
        "requestLimit": trial_registry.MAX_PAGES,
        "timeoutSeconds": 90,
        "identifiers": "registry page tokens",
    }


def portfolio_disclosure():
    return {
        **route_for(REPORTER, REPORTER).disclosure(REPORTER),
        "limit": funding.LIMIT,
        "requestLimit": funding.MAX_PAGES,
        "timeoutSeconds": 90,
    }


def project_publication_disclosure():
    return {
        **linked_route(REPORTER, REPORTER).disclosure(REPORTER),
        "limit": reporter.PUBLICATION_LIMIT,
        "requestLimit": reporter.PUBLICATION_REQUESTS,
        "timeoutSeconds": 40,
        "sort": "PMID descending",
    }


def watch_disclosure():
    return {
        **route_for(PUBMED, NCBI).disclosure(PUBMED),
        "limit": WATCH_LIMIT,
        "pageSize": TOOLS[PUBMED].limit,
        "requestLimit": WATCH_PAGES + 2,
        "timeoutSeconds": 90,
    }


VARIATION = {
    "GRCh37": Route("https://grch37.rest.ensembl.org/variation/human/{symbol}"),
    "GRCh38": Route("https://rest.ensembl.org/variation/human/{symbol}"),
}


class PublicSearch:
    """One attempt, including only follow-ups derived from its own search response."""

    def __init__(
        self,
        client,
        kind,
        service,
        query,
        *,
        linked=False,
        watch=False,
        screen=False,
        largest=False,
        closest=(),
        most=None,
        whole=False,
    ):
        if ((largest or closest) and kind != GEO) or (whole and (kind != PMC or linked)):
            raise AccessChanged
        self.closest = closest
        self.whole = whole
        self.largest = largest
        if screen and (watch or linked or kind != PUBMED):
            raise AccessChanged
        if watch and (linked or kind != PUBMED or service != NCBI):
            raise AccessChanged
        self.watch = watch
        self.pages = 0
        self.checked = 0
        self.linked = linked
        self.linked_pmids = []
        self.route = (linked_route if linked else route_for)(kind, service)
        self.client = client
        self.kind = kind
        self.service = service
        self.query = query
        self.limit = topic_screen.LIMIT if screen else WATCH_LIMIT if watch else TOOLS[kind].limit
        if closest and most:
            self.limit = most
        self.max_steps = 1 + WATCH_PAGES if watch else self.route.steps(kind)
        self.policy = watch_disclosure() if watch else self.route.disclosure(kind)
        self.requests = 0
        self.steps = 0
        self.retries = 0
        self.excluded = 0
        self.excluded_pmids = set()

    async def variation(self, build, *, phenotypes=False):
        if (
            self.kind != ENSEMBL
            or self.service != ENSEMBL
            or self.linked
            or self.requests
            or build not in VARIATION
            or not re.fullmatch(r"rs[1-9][0-9]{0,11}", self.query)
        ):
            raise AccessChanged
        self.route = VARIATION[build]
        self.policy = self.route.disclosure(ENSEMBL)
        params = {"content-type": "application/json"}
        if phenotypes:
            params["phenotypes"] = "1"
        return await self._send(params=params)

    async def protein_context(self):
        if self.kind != UNIPROT or self.service != UNIPROT or self.linked or self.requests:
            raise AccessChanged
        return await self._send(
            params={
                "query": self.query,
                "format": "json",
                "size": self.limit,
                "fields": "accession,protein_name,gene_names,cc_function,cc_interaction,organism_id",
            }
        )

    async def _send(self, *, params=None, headers=None, body=None, identifier=None, xml=False):
        route = self.route
        follow_up = identifier is not None
        url = route.follow_up if follow_up else route.url
        if follow_up:
            if self.kind == PMC:
                url = url.format(id=identifier)
            else:
                params = {"id": identifier}
        if self.kind == ENSEMBL:
            url = url.format(symbol=self.query)
        if self.service == NCBI:
            params.update(db=route.database, tool="solvio", retmode="xml" if xml else "json")
            if settings.NCBI_EMAIL:
                params["email"] = settings.NCBI_EMAIL

        # A retry repeats only the failed step. It cannot authorize a new lookup or fetch.
        if self.steps >= self.max_steps or bool(self.steps) != follow_up:
            raise AccessChanged
        self.steps += 1
        policy = self.policy
        while True:
            if self.service == NCBI:
                await ncbi.pace()
            try:
                return await self._exchange(url, params, headers, body, xml, policy)
            except httpx.HTTPStatusError as exc:
                if (
                    exc.response.status_code not in (502, 503, 504)
                    or "retry-after" in exc.response.headers
                ):
                    raise
                if self.retries >= policy.get("transientRetries", 0):
                    raise
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                if self.retries >= policy.get("transientRetries", 0):
                    raise
            await asyncio.sleep(0.4)
            self.retries += 1

    async def _exchange(self, url, params, headers, body, xml, policy):
        # Build a fresh request without cookies, default query strings or ambient credentials.
        request = httpx.Request(
            self.route.method,
            url,
            params=params,
            json=body,
            headers={"User-Agent": "Solvio/0.2", **(headers or {})},
        )
        # Leave time for one more attempt inside the overall deadline. Europe PMC
        # queries can take most of the budget even when the service is healthy.
        if self.kind == PUBMED and self.service == NCBI and not self.retries:
            request.extensions["timeout"] = httpx.Timeout(8, connect=4).as_dict()
        if (
            request.url.scheme != "https"
            or request.url.host != policy["destination"]
            or request.url.port is not None
            or request.url.userinfo
            or services().get(self.kind) != self.service
        ):
            raise AccessChanged
        await before_request(request)
        if self.requests >= policy["requestLimit"]:
            raise AccessChanged
        self.requests += 1
        response = await self.client.send(request, stream=True, auth=None, follow_redirects=False)
        try:
            response.raise_for_status()
            raw = bytearray()
            cap = 5_000_000 if xml or self.service == NCBI else 10_000_000
            if self.kind == WEB:
                cap = 1_000_000
                if response.status_code != 200:
                    raise ValueError("Unexpected search response")
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > cap:
                    raise ValueError("Oversized search response")
                raw.extend(chunk)
            return bytes(raw) if xml or self.service == DUCK else json.loads(raw)
        finally:
            await response.aclose()

    def _screen(self, rows):
        for row in rows:
            alerts = publication_alerts(row)
            if alerts is None:
                self.excluded += 1
                uid = row.get("pmid")
                if isinstance(uid, str) and PMID.fullmatch(uid):
                    self.excluded_pmids.add(uid)
            else:
                yield row, alerts

    async def _ncbi(self):
        # GEO lists the newest series first. A lookup reads more and keeps the largest, or those
        # that are closest to the question.
        read = LARGEST if self.largest or self.closest else self.limit
        params = {"term": self.query, "retmax": read}
        if self.kind == PUBMED:
            params["sort"] = "relevance"
        found = (await self._send(params=params))["esearchresult"]
        count = int(found["count"])
        if not count:
            return 0, []
        if not isinstance(found["idlist"], list):
            raise ValueError("Invalid NCBI identifier list")
        pattern = r"[1-9][0-9]{0,10}" if self.kind == PUBMED else r"[0-9]{1,15}"
        ids = list(
            dict.fromkeys(
                uid
                for uid in found["idlist"][:read]
                if isinstance(uid, str) and re.fullmatch(pattern, uid)
            )
        )
        if not ids:
            raise ValueError("No valid NCBI identifiers")
        if self.watch:
            # Freeze one ranked PMID list. Fetching by ID avoids shifting offsets
            # between pages when PubMed indexes new records mid-check.
            rows = []
            size = TOOLS[PUBMED].limit
            for start in range(0, len(ids), size):
                page = ids[start : start + size]
                data = await self._send(identifier=",".join(page), xml=True)
                fetched = ncbi.articles(data, page)
                if not fetched:
                    raise ValueError("Empty PubMed batch")
                rows.extend(row for row, _ in self._screen(fetched))
                self.pages += 1
                self.checked += len(fetched)
            return count, rows
        data = await self._send(identifier=",".join(ids), xml=self.kind == PUBMED)
        if self.kind == PUBMED:
            return count, [row for row, _ in self._screen(ncbi.articles(data, ids))]
        rows = data["result"]
        if self.largest:
            ids = sorted((uid for uid in ids if uid in rows), key=lambda uid: -samples(rows[uid]))
        elif self.closest:
            ids = [uid for uid in ids if uid in rows]
            ids.sort(key=lambda uid: closeness(rows[uid], self.closest))
        return count, summaries_for(self.kind, ids[: self.limit], rows)

    async def _europe(self):
        data = await self._send(
            params={
                "query": self.query,
                "resultType": "core",
                "format": "json",
                "pageSize": self.limit,
            }
        )
        count = int(data["hitCount"])
        rows = data["resultList"]["result"][: self.limit] if count else []
        if self.kind == PUBMED:
            return count, [row for row, _ in self._screen(rows)]

        async def excerpt(uid, row, alerts):
            result = full_text(row, await self._send(identifier=uid, xml=True))
            return add_alerts(result, alerts) if result else None

        eligible = {}
        for row, alerts in self._screen(rows):
            uid = row.get("pmcid")
            if (
                isinstance(uid, str)
                and re.fullmatch(r"PMC[1-9][0-9]{0,10}", uid)
                and row.get("isOpenAccess") == "Y"
            ):
                eligible.setdefault(uid, (row, alerts))
        if self.whole:
            found = [(open_article(row), alerts) for row, alerts in eligible.values()]
            return count, [add_alerts(row, alerts) for row, alerts in found]
        results = await asyncio.gather(
            *(excerpt(uid, *item) for uid, item in eligible.items()), return_exceptions=True
        )
        if any(isinstance(item, AccessChanged) for item in results):
            raise AccessChanged
        if results and all(isinstance(item, Exception) for item in results):
            raise ValueError("No article could be loaded")
        return count, [r for r in results if isinstance(r, dict)]

    async def archive_xml(self):
        """One NCBI archive batch, requiring both PubMed and PMC access."""
        ids = self.query.split(",")
        if (
            self.kind != PUBMED
            or self.service != NCBI
            or not self.linked
            or services().get(PMC) != EUROPE
            or self.requests
            or not 1 <= len(ids) <= 3
            or len(set(ids)) != len(ids)
            or not all(re.fullmatch(r"PMC[1-9][0-9]{0,10}", uid) for uid in ids)
        ):
            raise AccessChanged
        self.route = Route(self.route.url, database="pmc")
        self.policy = {**self.policy, "requestLimit": 1, "transientRetries": 0}
        return await self._send(params={"id": ",".join(uid[3:] for uid in ids)}, xml=True)

    async def article_xml(self):
        """The whole text of one open-access article, by PMC ID. Only the ID is sent."""
        if (
            self.requests
            or self.service not in article_services()
            or (self.kind, self.service) not in ((PUBMED, NCBI), (PMC, EUROPE))
            or self.linked != (self.service == NCBI)
            or not re.fullmatch(r"PMC[1-9][0-9]{0,10}", self.query)
        ):
            raise AccessChanged
        if self.service == NCBI:
            self.route = Route(self.route.url, database="pmc")
            self.policy = {**self.policy, "requestLimit": 2, "transientRetries": 1}
            return await self._send(params={"id": self.query[3:]}, xml=True)
        self.route = Route(self.route.follow_up.format(id=self.query))
        self.policy = {**self.policy, "requestLimit": 1, "transientRetries": 0}
        return await self._send(xml=True)

    async def article_by_doi(self):
        """The PubMed record of one paper, also if it was retracted. Only the DOI is sent."""
        if (
            self.kind != PUBMED
            or self.linked
            or self.requests
            or doi({"doi": self.query}) != self.query
        ):
            raise AccessChanged
        if self.service == NCBI:
            found = await self._send(params={"term": f'"{self.query}"[doi]', "retmax": 3})
            listed = found["esearchresult"].get("idlist", [])
            ids = [uid for uid in listed[:3] if isinstance(uid, str) and PMID.fullmatch(uid)]
            if not ids:
                return None
            rows = ncbi.articles(await self._send(identifier=",".join(ids), xml=True), ids)
        else:
            params = {"resultType": "core", "format": "json", "pageSize": 3}
            found = await self._send(params={"query": f'DOI:"{self.query}" AND SRC:MED', **params})
            rows = found["resultList"]["result"][:3]
        return next((row for row in rows if doi(row) == self.query), None)

    async def correction_records(self):
        """One exact EFetch batch. Editorial notices never enter the evidence pool."""
        ids = self.query.split(",")
        if (
            not self.linked
            or self.requests
            or self.kind != PUBMED
            or self.service != NCBI
            or not 1 <= len(ids) <= 3
            or len(set(ids)) != len(ids)
            or not all(PMID.fullmatch(uid) for uid in ids)
        ):
            raise AccessChanged
        self.policy = {**self.policy, "requestLimit": 1, "transientRetries": 0}
        raw = await self._send(params={"id": self.query}, xml=True)
        return ncbi.articles(raw, ids, strict=True)

    async def _linked(self, strict=False):
        if self.kind == REPORTER:
            if not re.fullmatch(reporter.CORE, self.query):
                raise AccessChanged
            await reporter.pace()
            data = await self._send(
                body={
                    "criteria": {"core_project_nums": [self.query]},
                    "offset": 0,
                    "limit": self.limit,
                }
            )
            count, self.linked_pmids = reporter.linked_pmids(data, self.query, self.limit)
            return count, []

        ids = self.query.split(",")
        if not 1 <= len(ids) <= self.limit or not all(PMID.fullmatch(uid) for uid in ids):
            raise AccessChanged
        raw = await self._send(params={"id": self.query}, xml=True)
        return len(ids), [row for row, _ in self._screen(ncbi.articles(raw, ids, strict=strict))]

    async def bibliography(self, spec, *, resume=None, save=None, recovered=False):
        if (
            self.kind != PUBMED
            or self.service != NCBI
            or self.watch
            or self.linked
            or self.requests
            or self.query != pubmed_inventory.describe(spec)
        ):
            raise AccessChanged
        self.policy = bibliography_disclosure(spec)
        direct = "linkedIds" in spec
        self.max_steps = 1 + pubmed_inventory.MAX_BATCHES
        if recovered:
            self.policy["transientRetries"] = 0
        rules = pubmed_inventory.screening_rules(spec["screen"]) if "screen" in spec else None
        size = pubmed_inventory.BATCH
        if resume is not None:
            ids, rows = resume["ids"], list(resume["rows"])
            count = len(ids)
            self.checked = len(rows)
            self.pages = self.checked // size
            self.steps = 1 + self.pages
            self.retries = resume["retries"]
            self.requests = self.steps + self.retries - int(direct)
        elif direct:
            # The approved inventory supplies the IDs, so start at EFetch without ESearch.
            self.steps = 1
            ids = spec["linkedIds"]
            count = len(ids)
            rows = []
            if save:
                await save(ids, rows, self.retries)
        else:
            # One ESearch fixes the entire ID set. Later requests only receive those IDs.
            response = await self._send(
                params={"term": self.query, "retmax": pubmed_inventory.LIMIT}
            )
            count, ids = pubmed_inventory.identifiers(response["esearchresult"])
            if count > pubmed_inventory.LIMIT:
                return count, {"rows": [], "countOnly": True}
            rows = []
            if save and ids:
                await save(ids, rows, self.retries)
        for start in range(self.checked, count, size):
            page = ids[start : start + size]
            raw = await self._send(identifier=",".join(page), xml=True)
            try:
                batch = ncbi.articles(raw, page, strict=True)
            except ValueError as exc:
                raise pubmed_inventory.Incomplete(
                    "The retrieved records did not match the requested PMIDs. Retry or narrow the search."
                ) from exc
            rows.extend(pubmed_inventory.citation(row, rules) for row in batch)
            self.pages += 1
            self.checked += len(page)
            if save and self.checked < count:
                await save(ids, rows, self.retries)
        return count, pubmed_inventory.summarize(rows, spec["years"])

    async def registry(self, spec):
        if self.kind != TRIALS or self.linked or self.requests or self.service != TRIALS:
            raise AccessChanged
        policy = registry_disclosure()
        params = trial_registry.params(spec)
        inventory = trial_registry.Inventory(spec)
        while True:
            page = await self._exchange(self.route.url, params, None, None, False, policy)
            token = inventory.add(page)
            if not token:
                return inventory.count, inventory.result()
            params = {**params, "pageToken": token}
            await asyncio.sleep(0.5)

    async def project_publications(self):
        if (
            self.kind != REPORTER
            or self.service != REPORTER
            or not self.linked
            or self.requests
            or not re.fullmatch(reporter.CORE, self.query)
        ):
            raise AccessChanged
        policy = project_publication_disclosure()
        total = None
        size = reporter.PUBLICATION_PAGE
        previous = None
        ids = []
        while total is None or self.checked < min(total, policy["limit"]):
            await reporter.pace()
            body = {
                "criteria": {"core_project_nums": [self.query]},
                "offset": self.checked,
                "limit": size,
                "sort_field": "pmid",
                "sort_order": "desc",
            }
            data = await self._exchange(self.route.url, None, None, body, False, policy)
            count, page = reporter.linked_pmids(data, self.query, size)
            meta = data["meta"]
            rows = data["results"]
            if (
                type(meta["offset"]) is not int
                or meta["offset"] != self.checked
                or (total is not None and total != count)
                or len(rows) != min(size, count - self.checked)
            ):
                raise ValueError("Inconsistent RePORTER publication page")
            # Unsorted pages can overlap even when offsets and totals agree.
            order = [int(uid) for uid in page]
            if order != sorted(order, reverse=True) or (
                previous is not None and order and order[0] >= previous
            ):
                raise ValueError("Overlapping or unordered RePORTER publication pages")
            if order:
                previous = order[-1]
            ids.extend(page)
            self.checked += len(rows)
            total = count
        self.linked_pmids = ids
        return total, []

    async def portfolio(self, spec):
        if self.kind != REPORTER or self.linked or self.requests or self.service != REPORTER:
            raise AccessChanged
        policy = portfolio_disclosure()
        rows = []
        total = None
        while total is None or len(rows) < total:
            await reporter.pace()
            body = funding.request(spec, len(rows))
            data = await self._exchange(self.route.url, None, None, body, False, policy)
            total, page = funding.page(data, len(rows), total)
            rows.extend(page)
        return total, funding.summarize(spec, rows)

    async def run(self, *, strict_ids=False):
        if self.linked:
            return await self._linked(strict_ids)
        kind, q, limit = self.kind, self.query, self.limit
        if self.service == NCBI:
            return await self._ncbi()
        if self.service == EUROPE:
            return await self._europe()
        if kind == WEB:
            if self.service == SERPER:
                key = os.getenv("SERPER_API_KEY", "").strip()
                if not key:
                    raise AccessChanged
                data = await self._send(body={"q": q, "num": limit}, headers={"X-API-KEY": key})
            else:
                data = await self._send(params={"q": q})
            return listings(self.service, data, limit)
        if kind == REPORTER:
            await reporter.pace()
            data = await self._send(body=reporter.criteria(q, limit))
            return reporter.projects(data, limit)
        if kind == TRIALS:
            data = await self._send(
                params={"query.term": q, "pageSize": limit, "countTotal": "true"}
            )
            return int(data["totalCount"]), data["studies"][:limit]
        if kind == ALEX:
            params = {
                "search": q,
                "per_page": limit,
                "select": "id,title,doi,publication_year,authorships,cited_by_count,is_retracted,abstract_inverted_index",
            }
            if key := os.getenv("OPENALEX_API_KEY"):
                params["api_key"] = key
            return literature(kind, await self._send(params=params), limit)
        if kind == SEMANTIC:
            key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
            data = await self._send(
                params={
                    "query": q,
                    "fields": "title,externalIds,abstract,year,citationCount,authors",
                    "limit": limit,
                },
                headers={"x-api-key": key} if key else {},
            )
            return literature(kind, data, limit)
        if kind == ENSEMBL:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,45}", q):
                return 0, []
            try:
                data = await self._send(params={"content-type": "application/json"})
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (400, 404):
                    return 0, []
                raise
        elif kind == UNIPROT:
            data = await self._send(
                params={
                    "query": q,
                    "format": "json",
                    "fields": "accession,protein_name,gene_names,cc_function",
                    "size": limit,
                }
            )
        elif kind == REACTOME:
            data = await self._send(
                params={
                    "query": q,
                    "types": "Pathway",
                    "species": "Homo sapiens",
                    "cluster": "true",
                    "pageSize": limit,
                }
            )
        elif kind == TARGETS:
            data = await self._send(body={"query": TARGET_QUERY, "variables": {"q": q}})
        elif kind == CHEMBL:
            data = await self._send(params={"q": q, "limit": limit})
        else:
            raise AccessChanged
        return annotation(kind, data, limit)
