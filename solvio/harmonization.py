"""Validate immutable, chat-scoped registrations before accepting a held-out result."""

from .models import LibraryVersion


def referenced(value, keys):
    if isinstance(value, dict):
        return any(referenced(v, keys) for v in value.values())
    if isinstance(value, list):
        return any(referenced(v, keys) for v in value)
    return isinstance(value, str) and value in keys


def test_conflict(test, thread, project):
    # The caller holds the conversation row lock. Include all saved analyses,
    # even those no longer loaded or visible after context compaction.
    if not thread:
        return "Lock the test in the original conversation."
    saved = thread.turns.filter(project_origin=project, status="complete", plan__savedAnalysis=True)

    def prior(pk, key):
        attachment = saved.filter(pk=pk).values_list("attachment", flat=True).first()
        return (attachment or {}).get(key)

    run = prior(test.runId, "mappingRun")
    if not test.matches_run(run):
        return "Select the original harmonized comparison with comparable scores."
    review = prior(run["reviewId"], "dictionaryReview")
    if not review or not any(
        r["a"] in test.factors and r["decision"] in ("Convert", "Recode") for r in review["rows"]
    ):
        return "The reviewed predictors have no unit or coding change to test."
    others = thread.turns.exclude(attachment=None)
    if e := test.evaluation:
        if not test.matches_lock(prior(e.lockId, "mappingTest")):
            return "The saved plan or threshold changed. Reopen the original lock."
        others = others.exclude(pk=e.lockId)
    pin = test.sources[-1]
    if f := test.followup:
        parent = test.model_dump(exclude={"followup"}, exclude_unset=True)
        if prior(f.parentId, "mappingTest") != parent:
            return "Register from the original replication investigation in this chat."
        if result := f.result:
            expected = test.model_dump(exclude={"followup": {"result"}}, exclude_unset=True)
            if prior(result.planId, "mappingTest") != expected:
                return "Use the unchanged registered explanation plan."
            others = others.exclude(pk=result.planId)
        if others.filter(attachment__mappingTest__followup__parentId=f.parentId).exists():
            return "This investigation already has a registered follow-up. Reopen the original plan or result."
        pin = f.fresh
    versions = LibraryVersion.objects.filter(
        file_id=LibraryVersion.objects.filter(pk=pin.id).values("file_id")[:1]
    )
    keys = {pin.sha256, pin.id}
    for pk, digest in versions.values_list("id", "sha256"):
        keys.update((str(pk), digest))
    for (attachment,) in others.values_list("attachment").iterator(chunk_size=50):
        if referenced(attachment, keys):
            return "This cohort was already used or reserved in this chat. Use the original locked test or choose a fresh cohort."
    return None
