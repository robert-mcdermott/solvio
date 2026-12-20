"""Bind a chart question to saved public evidence in the current chat."""

from . import pathway_tables
from .cohort_reviews import digest
from .publications import pmid


def identify(topics, sources):
    for topic in topics:
        for kind in ("tableRows", "estimates"):
            for row in topic.get(kind, []):
                source = sources[row["ref"] - 1]
                fields = {k: v for k, v in row.items() if k != "point"}
                row["point"] = digest([topic["name"], kind, source["key"], fields])


def panel(row):
    return tuple(row.get(k) for k in ("geneSet", "measure", "endpoint", "adjusted"))


def selection(topics, sources, point):
    for topic in topics:
        for kind in ("tableRows", "estimates"):
            rows = topic.get(kind, [])
            selected = next((r for r in rows if r["point"] == point), None)
            if not selected:
                continue
            # Retain only observations in the selected panel. Number the selected
            # article first, and never count multiple rows as separate papers.
            table = kind == "tableRows"
            related = [r for r in rows if r != selected and panel(r) == panel(selected)]
            records = {}
            for row in [selected, *related]:
                source = sources[row["ref"] - 1]
                if source.get("publicationAlerts") or not pmid(source):
                    return None
                excerpt = pathway_tables.line(row) if table else row["quote"]
                if excerpt not in source["excerpt"]:
                    return None
                key = source["key"]
                if key not in records:
                    records[key] = {k: v for k, v in source.items() if k != "pathwayRows"}
                    records[key]["excerpt"] = ""
                record = records[key]
                if table:
                    record.setdefault("pathwayRows", []).append(
                        {k: row[k] for k in pathway_tables.TableRow.model_fields}
                    )
                prefix = pathway_tables.MARKER if table else "RESULTS: "
                record["excerpt"] += (
                    (" " if record["excerpt"] else prefix) + excerpt + ("." if table else "")
                )
            first = sources[selected["ref"] - 1]
            label = f"PMID {pmid(first)} · " + (
                f"{selected['table']} row {selected['row']}" if table else selected["measure"]
            )
            detail = pathway_tables.line(selected) if table else selected["quote"]
            status = (
                "Machine transcription for inspection"
                if table
                else "Citation-checked Results passage"
            )
            text = f"{topic['name']} · {status}\nSelected observation from {label}\n{detail}"
            return {"name": label + ".txt", "text": text}, list(records.values())
    return None


def resolve(thread, origin, point, policy):
    from .claim_audit import attach

    saved = (
        thread.turns.filter(
            pk=origin, project_origin=thread.project_id, status="complete", mode="investigation"
        )
        .values("status", "plan", "sources", "review", "answer", "searches")
        .first()
    )
    if (
        not saved
        or saved["plan"].get("policy") != policy
        or saved["plan"].get("checkpoint") != "approved"
    ):
        return None
    attach(saved)
    topics = saved.get("cohortDiscussion", {}).get("pathways", [])
    return selection(topics, saved["sources"], point)
