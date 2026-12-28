"""Context estimates, history selection and reviewed Fast chat checkpoints."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .sources import WEB


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    basis: list[UUID] = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1, max_length=4000)


def eligible(turn, project, route):
    return (
        turn.project_origin == project
        and turn.route == route.id
        and turn.route_fingerprint == route.fingerprint
        and not turn.project_context
        and turn.mode != "collection"
        and WEB not in turn.tools
        and not any(source.get("kind") == WEB for source in turn.sources)
        and not turn.plan.get("scatter")
        and not turn.plan.get("recoveredRef")
    )


def review_context(thread, route, data):
    """Validate client-selected history against the locked thread at submission."""
    recent = (
        thread.turns.filter(status="complete")
        .exclude(plan__has_key="reviewOf")
        .exclude(plan__has_key="savedAnalysis")
        .order_by("-created", "-id")
    )
    if data.fresh:
        return {"fresh": True}
    if data.brief:
        if data.brief.version != route.fingerprint or not data.brief.text.strip():
            raise ValueError
        basis = []
        for prior in recent[:20]:
            if not eligible(prior, thread.project_id, route):
                break
            basis.append(prior.pk)
            if prior.plan.get("brief") or prior.plan.get("fresh"):
                break
        if basis != data.brief.basis:
            raise ValueError
        return {"brief": data.brief.model_dump(mode="json")}
    latest = recent.first()
    if not latest or not eligible(latest, thread.project_id, route):
        raise ValueError
    ref = str(latest.pk) if latest.plan.get("brief") else latest.plan.get("briefRef")
    if (
        str(data.brief_ref) != ref
        or not recent.filter(
            pk=data.brief_ref,
            project_origin=thread.project_id,
            route=route.id,
            route_fingerprint=route.fingerprint,
            plan__has_key="brief",
            mode="chat",
        ).exists()
    ):
        raise ValueError
    return {"briefRef": ref}


def tokens(text):
    # Transparent estimate, independent of the provider's proprietary tokenizer.
    return (len(text.encode("utf-8")) + 2) // 3


# The most that one figure costs on current models. Larger ones are scaled down first.
IMAGE_TOKENS = 4800


def cost(system, messages):
    images = sum(len(m.get("images", ())) for m in messages)
    text = sum(12 + tokens(m["content"]) for m in messages)
    return 32 + tokens(system) + text + images * IMAGE_TOKENS


def fit_history(system, messages, window, reserve):
    """Keep the complete current request. Only evict whole, oldest user/answer pairs."""
    total = cost(system, messages)
    start = 0
    if window:
        while start + 2 < len(messages) and total + reserve > window:
            total -= sum(12 + tokens(m["content"]) for m in messages[start : start + 2])
            start += 2
    return messages[start:], dict(
        window=window,
        estimate=total,
        reserve=reserve,
        kept=(len(messages) - start) // 2,
        dropped=start // 2,
    )
