"""Read tumor studies from cBioPortal: clinical facts with survival, and chosen genes.

cBioPortal asks programs for small requests about named genes, one after another, and not for whole
tables. So Solvio takes everything that is recorded about the patients and their tumors, and the
mutations, the copy number and the expression of the genes that the researcher names. Only the name
of the study and these genes are sent.

A tumor that was never sequenced, or whose test didn't include a gene, has no mutation listed there.
That isn't the same as a normal gene. Such a cell stays blank here, and never says "no".
"""

import asyncio
import json
import math
import re
from html import unescape
from time import monotonic
from urllib.parse import urlsplit

import httpx

from . import geo_files
from .geo_records import MAX_CELL, MAX_TEXT, Unusable
from .outbound import AccessChanged, before_request, services
from .sources import CBIO

BASE = "https://api.cbioportal.org/api/"
# The table of samples has to travel with a question.
MAX_SAMPLES = 30_000
MAX_GENES = 100
MAX_ANSWER = 120 << 20
# Values in one answer. Each takes about 250 bytes there.
VALUES = 50_000
PATIENT = "Patient"
MUTATIONS, COPIES, EXPRESSION = "MUTATION_EXTENDED", "COPY_NUMBER_ALTERATION", "MRNA_EXPRESSION"
# TCGA records smoking as a number, and the portal doesn't say what the numbers mean.
CODES = {
    "TOBACCO_SMOKING_HISTORY_INDICATOR": {
        "1": "1: lifelong non-smoker",
        "2": "2: current smoker",
        "3": "3: former smoker, stopped more than 15 years ago",
        "4": "4: former smoker, stopped up to 15 years ago",
        "5": "5: former smoker, time since stopping not recorded",
    }
}
# What the numbers of a copy number profile mean, as cBioPortal explains them.
LEVELS = {
    "-2": "-2: deep deletion",
    "-1": "-1: shallow deletion",
    "0": "0: no change",
    "1": "1: gain",
    "2": "2: amplification",
}
_turn = None
_next_request = 0.0


async def ask(client, path, body=None):
    """One request, never beside another. Decimal numbers stay as they are written."""
    global _turn, _next_request
    loop = asyncio.get_running_loop()
    if _turn is None or _turn[0] is not loop:
        _turn = (loop, asyncio.Lock())
    request = httpx.Request(
        "GET" if body is None else "POST",
        BASE + path,
        headers={"User-Agent": geo_files.AGENT, "Accept": "application/json"},
        json=body,
        extensions={"timeout": httpx.Timeout(60, connect=10).as_dict()},
    )
    if urlsplit(str(request.url)).netloc != "api.cbioportal.org" or services().get(CBIO) != CBIO:
        raise AccessChanged
    await before_request(request)
    async with _turn[1]:
        await asyncio.sleep(max(0, _next_request - monotonic()))
        try:
            response = await client.send(request, stream=True, auth=None, follow_redirects=False)
            try:
                if response.status_code == 404:
                    raise Unusable("missing")
                response.raise_for_status()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw += chunk
                    if len(raw) > MAX_ANSWER:
                        raise Unusable("large")
            finally:
                await response.aclose()
        finally:
            _next_request = monotonic() + 0.2
    try:
        return await asyncio.to_thread(json.loads, bytes(raw), parse_float=str)
    except ValueError:
        raise Unusable("record") from None


patiently = geo_files.patient(ask)


def plain(text, most=MAX_TEXT):
    """A text without its links and marks."""
    clean = unescape(re.sub(r"<[^<>]{1,2000}>", "", str(text or "")))
    if "\xc3" in clean:
        # Some names were stored there with each letter cut in two.
        try:
            clean = clean.encode("latin-1").decode()
        except UnicodeError:
            pass
    return " ".join(clean.replace("\0", "").split())[:most]


def year(study):
    """The year of the paper, because the portal only says when a study was loaded."""
    for text in (study.get("citation"), study.get("name")):
        if found := re.findall(r"\b(?:19|20)\d\d\b", str(text or "")):
            return found[-1]
    return ""


def measured(study, profiles):
    """What was measured, with the number of samples."""

    def of(*keys):
        return max((study.get(k) or 0) for k in keys)

    found = []
    if n := of("sequencedSampleCount"):
        found.append(f"Mutations ({n:,} samples)")
    if n := of("cnaSampleCount"):
        found.append(f"Copy number ({n:,} samples)")
    chip = study.get("mrnaMicroarraySampleCount") or 0
    if n := of("mrnaRnaSeqSampleCount", "mrnaRnaSeqV2SampleCount"):
        found.append(f"Expression by sequencing ({n:,} samples)")
    if chip:
        found.append(f"Expression by gene chip ({chip:,} samples)")
    if not found and profiles:
        found.append("Other measurements")
    return found


# The course of the disease as the portal names it: a status with the months until then.
FOLLOWED = {
    "overall survival": ("OS",),
    "recurrence or progression": ("DFS", "PFS", "RFS", "BCR", "EFS", "MFS", "DMFS", "LFS", "TTP"),
}


async def recorded(client):
    """For every study the names of its clinical facts, and which follow-up it has."""
    rows = await patiently(client, "clinical-attributes?projection=SUMMARY&pageSize=10000000")
    ids, names = {}, {}
    for row in rows:
        ids.setdefault(row["studyId"], set()).add(row["clinicalAttributeId"])
        names.setdefault(row["studyId"], []).append(plain(row.get("displayName"), 60))
    return {
        study: {
            "facts": sorted(set(names[study]))[:300],
            "follow": [
                what
                for what, short in FOLLOWED.items()
                if any({f"{s}_STATUS", f"{s}_MONTHS"} <= own for s in short)
            ],
        }
        for study, own in ids.items()
    }


def suitable(profiles):
    """The profile of each kind that is used: calls for copy number, and unscaled expression."""
    found = {}
    for p in profiles:
        kind, form, name = p["molecularAlterationType"], p["datatype"], p["molecularProfileId"]
        about = {
            "id": name,
            "name": plain(p.get("name"), 200),
            "said": plain(p.get("description"), 600),
        }
        if kind == MUTATIONS and form == "MAF":
            found.setdefault("mutations", about)
        elif kind == COPIES and form == "DISCRETE":
            found.setdefault("copies", about)
        elif kind == EXPRESSION and form in ("CONTINUOUS", "Z-SCORE"):
            found.setdefault("choices", []).append({**about, "scaled": form == "Z-SCORE"})
    return found


async def best(client, accession, choices):
    """The profile of expression to use. More samples matter most, then sequencing.

    Scaled values only say how a tumor compares with others, so they are the last choice.
    """
    choices = [c for c in choices if not c["scaled"]] or choices
    if len(choices) > 1:
        for c in choices[:6]:
            rows = await patiently(
                client,
                f"molecular-profiles/{c['id']}/gene-panel-data/fetch",
                {"sampleListId": accession + "_all"},
            )
            c["samples"] = sum(bool(r.get("profiled")) for r in rows)
        most = max(c.get("samples", 0) for c in choices)
        choices = [c for c in choices if c.get("samples", 0) >= 0.7 * most]
        choices.sort(key=lambda c: ("rna_seq_v2" not in c["id"], "rna_seq" not in c["id"]))
    return choices[0]


def labels(attributes):
    """The name of each recorded fact, as the portal shows it. Two facts never share one.

    The portal calls the clinical and the pathologic stage by the same name, with “.1” behind one of
    them. Only their keys tell them apart, so the name gets the words that differ in the keys.
    """
    shared = {}
    for a in attributes:
        name = plain(a.get("displayName"), 100) or a["clinicalAttributeId"]
        shared.setdefault(re.sub(r"\.\d$", "", name).casefold(), []).append((a, name))
    used, found = {"sample", PATIENT.casefold()}, {}
    for base, alike in shared.items():
        keys = [a["clinicalAttributeId"].split("_") for a, _ in alike]
        common = set.intersection(*map(set, keys))
        for (a, name), key in zip(alike, keys, strict=True):
            own = " ".join(w if len(w) < 3 else w.lower() for w in key if w not in common)
            if len(alike) > 1:
                name = name[: len(base)] + (f" ({own})" if own and own.casefold() != base else "")
            if name.casefold() in used:
                name = f"{name} ({a['clinicalAttributeId']})"
            used.add(name.casefold())
            found[a["clinicalAttributeId"]] = name
    return found


async def clinical(client, study, kind, ids, facts, names):
    """Add what is recorded for patients or samples to their facts, in a few answers."""
    field = "patientId" if kind == "PATIENT" else "sampleId"
    size = max(100, VALUES // max(1, len(names)))
    for at in range(0, len(ids), size):
        rows = await patiently(
            client,
            f"studies/{study}/clinical-data/fetch?clinicalDataType={kind}&projection=SUMMARY",
            {"ids": ids[at : at + size], "attributeIds": list(names)},
        )
        for row in rows:
            value = " ".join(str(row.get("value") or "").split())[:MAX_CELL]
            key = row["clinicalAttributeId"]
            if value and row[field] in facts and key in names:
                facts[row[field]][names[key]] = CODES.get(key, {}).get(value, value)


async def read_study(client, accession):
    """The record of a study: its patients and samples, and what can be saved for named genes."""
    study = await patiently(client, f"studies/{accession}?projection=DETAILED")
    if study.get("studyId") != accession or not study.get("publicStudy"):
        raise Unusable("missing")
    if (study.get("allSampleCount") or 0) > MAX_SAMPLES:
        raise Unusable("many")
    attributes = await patiently(client, f"studies/{accession}/clinical-attributes")
    profiles = await patiently(client, f"studies/{accession}/molecular-profiles")
    rows = await patiently(
        client, f"studies/{accession}/samples?projection=SUMMARY&pageSize={MAX_SAMPLES + 1}"
    )
    if not rows:
        raise Unusable("empty")
    if len({r["sampleId"] for r in rows}) != len(rows) or len(rows) > MAX_SAMPLES:
        raise Unusable("record")
    attributes.sort(key=lambda a: (not a.get("patientAttribute"), a["clinicalAttributeId"]))
    names = labels(attributes)
    own = {a["clinicalAttributeId"] for a in attributes if a.get("patientAttribute")}
    people = {r["patientId"]: {} for r in rows}
    found = {r["sampleId"]: {} for r in rows}
    of_people = {k: v for k, v in names.items() if k in own}
    of_samples = {k: v for k, v in names.items() if k not in own}
    if of_people:
        await clinical(client, accession, "PATIENT", list(people), people, of_people)
    if of_samples:
        await clinical(client, accession, "SAMPLE", list(found), found, of_samples)
    samples = [
        {
            "sample": r["sampleId"],
            "facts": {PATIENT: r["patientId"], **people[r["patientId"]], **found[r["sampleId"]]},
        }
        for r in rows
    ]
    held = {name for s in samples for name in s["facts"]}
    use = suitable(profiles)
    if choices := use.pop("choices", None):
        use["expression"] = await best(client, accession, choices)
    often = await mutated(client, accession, use) if "mutations" in use else []
    pubmed = [p for p in re.split(r"\D+", str(study.get("pmid") or "")) if p]
    return {
        "accession": accession,
        "collection": CBIO,
        "title": plain(study.get("name"), 500),
        "summary": plain(study.get("description")),
        "design": " ".join(
            f"{p['name'].rstrip(' .')}: {p['said'].rstrip(' .')}."
            for p in use.values()
            if p["said"]
        )[:MAX_TEXT],
        "kinds": measured(study, profiles),
        "organisms": ["Homo sapiens"],
        "released": "",
        "updated": "",
        "year": year(study),
        "paper": plain(study.get("citation"), 200),
        "pubmed": pubmed[:10],
        "holds": [],
        "partOf": [],
        "facts": [n for n in [PATIENT, *names.values()] if n in held],
        # Facts that describe the patient and repeat for each of their samples.
        "of_person": [n for n in of_people.values() if n in held],
        "often": often,
        "samples": samples,
        "tables": [
            {
                "source": "portal",
                "url": "https://www.cbioportal.org/study/summary?id=" + accession,
                "platform": "",
                "samples": [s["sample"] for s in samples],
                "lacking": [],
                "size": 0,
                "use": use,
            }
        ],
        "problem": "",
    }


async def mutated(client, accession, use):
    """The genes with a mutation in most samples, as the portal counts them."""
    try:
        rows = await ask(client, "mutated-genes/fetch", {"studyIds": [accession]})
    except (httpx.HTTPError, Unusable):
        # The study is complete without this list.
        return []
    # A gene that few samples were tested for would come first by chance.
    most = max((r.get("numberOfProfiledCases") or 0 for r in rows), default=0)
    rows = [
        r
        for r in rows
        if r.get("hugoGeneSymbol") and (r.get("numberOfProfiledCases") or 0) > most / 4
    ]
    rows.sort(key=lambda r: -r["numberOfAlteredCases"] / r["numberOfProfiledCases"])
    return [
        [r["hugoGeneSymbol"], r["numberOfAlteredCases"], r["numberOfProfiledCases"]]
        for r in rows[:60]
    ]


# Chosen genes


SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9.@-]{0,24}")


async def genes_named(client, names):
    """The genes with these names, and the names that the portal doesn't know."""
    names = list(dict.fromkeys(n.strip().upper().replace("ORF", "orf") for n in names))
    if any(not SYMBOL.fullmatch(n) for n in names):
        raise Unusable("genes")
    if not names:
        return [], []
    path = "genes/fetch?geneIdType=HUGO_GENE_SYMBOL&projection=SUMMARY"
    rows = await patiently(client, path, names)
    known = {r["hugoGeneSymbol"].upper(): r for r in rows}
    found, unknown = {}, []
    for name in names:
        row = known.get(name.upper())
        if not row:
            # An older or common name, such as HER2. It has to mean one gene only.
            others = await patiently(client, f"genes?alias={name}&projection=SUMMARY&pageSize=5")
            row = others[0] if len(others) == 1 else None
        if row:
            found[row["entrezGeneId"]] = row["hugoGeneSymbol"]
        else:
            unknown.append(name)
    return [{"id": k, "name": v} for k, v in found.items()], unknown


async def tested(client, profile, everyone, known):
    """For each sample of a profile, the genes that were looked at. None stands for all genes."""
    rows = await patiently(
        client, f"molecular-profiles/{profile}/gene-panel-data/fetch", {"sampleListId": everyone}
    )
    panels, found = {}, {}
    for row in rows:
        if not row.get("profiled") or row["sampleId"] not in known:
            continue
        panel = row.get("genePanelId")
        if panel and panel not in panels:
            about = await patiently(client, f"gene-panels/{panel}")
            panels[panel] = frozenset(g["entrezGeneId"] for g in about["genes"])
        found[row["sampleId"]] = panels.get(panel)
    return found


def changed(row):
    """One mutation in a few words, such as 'R175H missense'."""
    kind = str(row.get("mutationType") or "").replace("_", " ").strip().lower()
    kind = kind.removesuffix(" mutation")
    said = [plain(row.get("proteinChange"), 60), kind]
    if "germline" in str(row.get("mutationStatus") or "").casefold():
        said.append("germline")
    return " ".join(s for s in said if s and s.upper() not in ("NA", ".")) or "mutation"


async def values(client, record, genes, progress=None):
    """What was measured for these genes in each sample.

    Returns {"mutations": {gene: {sample: [changes]}}, "copies": …, "expression": …} with only what
    the study has, and for the first two which samples were tested for which genes.
    """
    use, accession = record["tables"][0]["use"], record["accession"]
    everyone, known = accession + "_all", {s["sample"] for s in record["samples"]}
    wanted = {g["id"]: g["name"] for g in genes}
    found, looked = {}, {}
    if not genes:
        return found, looked
    size = max(1, VALUES // len(known))
    parts = [list(wanted)[at : at + size] for at in range(0, len(wanted), size)]
    steps, done = len(parts) * len(use), 0
    for what, profile in use.items():
        path = f"molecular-profiles/{profile['id']}/"
        path += "mutations" if what == "mutations" else "molecular-data"
        if what != "expression":
            looked[what] = await tested(client, profile["id"], everyone, known)
        found[what] = {name: {} for name in wanted.values()}
        for part in parts:
            rows = await patiently(
                client,
                f"{path}/fetch?projection=SUMMARY",
                {"entrezGeneIds": part, "sampleListId": everyone},
            )
            for row in rows:
                name, sample = wanted.get(row["entrezGeneId"]), row["sampleId"]
                if name is None or sample not in known:
                    continue
                if what == "mutations":
                    changes = found[what][name].setdefault(sample, [])
                    if (said := changed(row)) not in changes:
                        changes.append(said)
                elif (value := number(row.get("value"))) is not None:
                    found[what][name][sample] = value
            done += 1
            if progress:
                await progress(done, steps)
    return found, looked


def number(value):
    """A value as the portal writes it, or None for one that is missing."""
    text = str(value if value is not None else "").strip()
    try:
        return text if math.isfinite(float(text)) else None
    except ValueError:
        return None


def was_tested(looked, sample, gene):
    if sample not in looked:
        return False
    return looked[sample] is None or gene in looked[sample]


def with_genes(record, genes, found, looked):
    """The record with a fact for each gene: whether it is mutated, how, and its copy number.

    A blank means that the sample wasn't tested for the gene.
    """
    samples, names = [dict(s, facts=dict(s["facts"])) for s in record["samples"]], []

    def said(sample, name, value):
        sample["facts"][name] = value

    if "mutations" in found:
        names.append("Sequenced for mutations")
        for s in samples:
            said(s, names[-1], "yes" if s["sample"] in looked["mutations"] else "no")
    if "copies" in found:
        names.append("Tested for copy number")
        for s in samples:
            said(s, names[-1], "yes" if s["sample"] in looked["copies"] else "no")
    if "expression" in found:
        names.append("Expression measured")
        has = {s for values in found["expression"].values() for s in values}
        for s in samples:
            said(s, names[-1], "yes" if s["sample"] in has else "no")
    for gene in genes:
        name = gene["name"]
        if "mutations" in found:
            mutated, how = f"{name} mutated", f"{name} mutations"
            names += [mutated, how]
            for s in samples:
                changes = found["mutations"][name].get(s["sample"])
                if changes:
                    said(s, mutated, "yes")
                    said(s, how, "; ".join(changes)[:MAX_CELL])
                elif was_tested(looked["mutations"], s["sample"], gene["id"]):
                    said(s, mutated, "no")
        if "copies" in found:
            level = f"{name} copy number"
            names.append(level)
            for s in samples:
                value = found["copies"][name].get(s["sample"])
                if value is not None:
                    said(s, level, LEVELS.get(value.removesuffix(".0"), value))
    held = {n for s in samples for n in s["facts"]}
    return {
        **record,
        "facts": [*record["facts"], *(n for n in names if n in held)],
        "samples": samples,
    }


def unmeasured(genes, found, looked):
    """The names of those genes for which no sample of the study has a value of any kind."""
    sequenced = looked.get("mutations", {})

    def known(gene):
        return any(was_tested(sequenced, s, gene["id"]) for s in sequenced) or any(
            values[gene["name"]] for values in found.values()
        )

    return [g["name"] for g in genes if not known(g)]


def expression(record, genes, found):
    """The rows of a table of expression, or None. Samples without any value are left out."""
    measured = found.get("expression", {})
    has = {s for values in measured.values() for s in values}
    if not has:
        return None
    columns = [s["sample"] for s in record["samples"] if s["sample"] in has]
    rows = [["gene_id", "gene", *columns]]
    for gene in genes:
        values = measured[gene["name"]]
        if values:
            rows.append([gene["id"], gene["name"], *(values.get(c, "") for c in columns)])
    return rows
