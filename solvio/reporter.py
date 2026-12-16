"""Read-only RePORTER project search. Keep each fiscal-year application distinct."""

import asyncio
import re
from datetime import date
from time import monotonic

from .sources import REPORTER, plain, record

PUBLICATION_PAGE = 500
PUBLICATION_REQUESTS = 4
PUBLICATION_LIMIT = PUBLICATION_PAGE * PUBLICATION_REQUESTS
_next_request = 0.0
CORE = r"[A-Z0-9]{3}[A-Z]{2}[0-9]{6}"


async def pace():
    global _next_request
    while (delay := _next_request - monotonic()) > 0:
        await asyncio.sleep(delay)
    _next_request = monotonic() + 1.05


def criteria(query, limit):
    return {
        "criteria": {
            "advanced_text_search": {
                "operator": "and",
                "search_field": "projecttitle,terms,abstracttext",
                "search_text": query,
            }
        },
        "include_fields": [
            "ApplId",
            "ProjectNum",
            "CoreProjectNum",
            "ProjectTitle",
            "FiscalYear",
            "Organization",
            "AwardAmount",
            "AgencyIcAdmin",
            "AgencyIcFundings",
            "ContactPiName",
            "AwardNoticeDate",
            "AbstractText",
            "SubprojectId",
        ],
        "limit": limit,
        "offset": 0,
        "sort_field": "award_notice_date",
        "sort_order": "desc",
    }


def text(value, limit):
    return plain(value, limit) if isinstance(value, str) else ""


def field(obj, key, limit):
    return text(obj.get(key), limit) if isinstance(obj, dict) else ""


def notice_date(value):
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.split("T")[0]).isoformat()
        except ValueError:
            pass
    return None


def project(row):
    if not isinstance(row, dict):
        return None
    uid = row.get("appl_id")
    number = row.get("project_num")
    year = row.get("fiscal_year")
    title = text(row.get("project_title"), 500)
    if (
        type(uid) is not int
        or not 0 < uid < 10**11
        or type(year) is not int
        or not 1900 <= year <= 2099
        or not isinstance(number, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,79}", number)
        or not title
    ):
        return None

    amount = row.get("award_amount")
    if type(amount) is not int or not 0 <= amount < 10**12:
        amount = None
    amount_label = f"${amount:,}" if amount is not None else "Amount unreported"
    org = field(row.get("organization"), "org_name", 200)
    pi = text(row.get("contact_pi_name"), 120)
    admin = field(row.get("agency_ic_admin"), "name", 160)
    agencies = row.get("agency_ic_fundings")
    funders = list(
        dict.fromkeys(
            name
            for item in (agencies if isinstance(agencies, list) else [])
            if isinstance(item, dict)
            and item.get("fy") == year
            and (name := field(item, "name", 160))
        )
    )[:10]
    notice = notice_date(row.get("award_notice_date"))
    subproject = bool(row.get("subproject_id"))
    label = "Subproject" if subproject else "Project"
    details = [
        f"{label} {number}. FY {year} award: {amount_label}.",
        f"Notice date: {notice}." if notice else "",
        f"Recipient: {org}." if org else "",
        f"Contact PI: {pi}." if pi else "",
        f"Administered by: {admin}." if admin else "",
        f"Reported funders: {' / '.join(funders)}." if funders else "",
    ]
    if abstract := text(row.get("abstract_text"), 2000):
        details.append("Project description: " + abstract)
    result = record(
        REPORTER,
        f"Application {uid}",
        f"https://reporter.nih.gov/project-details/{uid}",
        title,
        " ".join(filter(None, details)),
        f"FY {year} · {amount_label} · {number}",
        category=label + " funding record",
    )
    core = row.get("core_project_num")
    result["award"] = {
        **({"coreProject": core} if isinstance(core, str) and re.fullmatch(CORE, core) else {}),
        "applicationId": uid,
        "projectNumber": number,
        "fiscalYear": year,
        "amountUsd": amount,
        "noticeDate": notice,
        "institution": org,
        "contactPi": pi,
        "administrator": admin,
        "funders": funders,
        "subproject": subproject,
    }
    return result


def projects(data, limit):
    count = data["meta"]["total"]
    rows = data["results"]
    if type(count) is not int or count < 0 or not isinstance(rows, list):
        raise ValueError("Invalid RePORTER response")
    return count, [result for row in rows[:limit] if (result := project(row))]


def linked_pmids(data, core, limit):
    """Only exact core-project associations. A PMID may have many other funders."""
    count = data["meta"]["total"]
    rows = data["results"]
    if type(count) is not int or count < 0 or not isinstance(rows, list) or len(rows) > count:
        raise ValueError("Invalid RePORTER publication response")
    ids = []
    for row in rows[:limit]:
        if not isinstance(row, dict) or row.get("coreproject") != core:
            continue
        uid = row.get("pmid")
        if type(uid) is int and 0 < uid < 10**11 and str(uid) not in ids:
            ids.append(str(uid))
    return count, ids
