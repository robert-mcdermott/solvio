"""Give programs on workers the stored files that are too large to travel inside a job.

A question refers to such a file by its library version. The worker that runs a program asks for the
files of that one job, checks each against its checksum and keeps a copy for later questions. The
program sees only its own files, read-only. A copy goes when the file is deleted.
"""

import json
import re
from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, Field, RootModel

from . import code_files
from . import library_storage as storage
from .models import CodeInput, CodeRun, ComputeAgent, LibraryVersion, Turn

# Sent to a worker at a time. Keep in step with deploy/worker/files.go.
PART = 16 << 20
READER = Path(__file__).with_name("large_tables.py")
PURPOSE = "describe"
CELLS = ".h5ad"
MAX_KEPT = 1000
# A worker without the files waits this long for one that has them.
PREFER = timedelta(seconds=20)
# Bytes per second that a worker may fetch, to compare with waiting for a busy one.
FETCHED = 50 * 10**6
DELETED = "A file that this question reads was deleted."
NOT_READ = "The worker couldn’t read the files. "
# Why a worker couldn't fetch the files of a job.
FAILURES = {
    "space": "The worker doesn’t have enough free disk space for these files.",
    "damaged": "A stored file doesn’t match its checksum, so it wasn’t used. Upload it again.",
    "unavailable": "Solvio couldn’t read a stored file. Ask an administrator to check the storage.",
}
NO_WORKER = (
    "No worker has room for files this large. An administrator can update a worker, or give it more "
    "space for files, on the Workers page."
)
NO_CELLS = (
    "No worker can open single-cell files yet. An administrator can update a worker on the Workers "
    "page."
)
NONE = "No worker is available here. An administrator can add one on the Workers page."
SAVE_FIRST = "Save it on the Files page first, then type @ to use it."


class CannotRead(Exception):
    """Said to the person who asked."""


def mounts(files):
    """The files that a worker fetches by itself. The others travel with the job."""
    return [
        {k: f[k] for k in ("name", "size", "sha256", "version")} for f in files if f.get("mounted")
    ]


def path(file):
    """Where a program finds a file. Its own folder has a link with the name of the file."""
    return "/files/" + file["sha256"]


def total(files):
    return sum({f["sha256"]: f["size"] for f in files}.values())


def stays(version):
    """Whether only a worker can read this file: it is large, or in a format of its own."""
    own = (".parquet", CELLS)
    return version.size > code_files.MAX_INPUT or version.file.name.lower().endswith(own)


def single(files):
    """The single-cell files among these."""
    return [f for f in files if f["name"].lower().endswith(CELLS)]


def refused(workers, files):
    """Why no worker can read these files, or None. workers comes from code_runs.available."""
    if not workers:
        return NONE
    if single(files) and not workers["cells"]:
        return NO_CELLS
    space = workers["cells" if single(files) else "space"]
    return NO_WORKER if total(files) > space else None


def attach(user, lab, version, reuse=True):
    """Refer to a stored file for a question. Its contents stay where they are."""
    before = CodeInput.objects.filter(owner=user, lab=lab, version=version.pk).defer("data")
    # A small Parquet file that a worker turned into CSV today is ready to use.
    if reuse and (made := next((i for i in before if i.profile.get("converted")), None)):
        CodeInput.objects.filter(pk=made.pk).update(created=timezone.now())
        return made
    return CodeInput.objects.create(
        owner=user,
        lab=lab,
        name=version.file.name,
        size=version.size,
        sha256=version.sha256,
        profile=dict(known(version.sha256, version.file.name), mounted=True),
        version=version.pk,
        data=b"",
    )


def called(item):
    """The name of what a program gets. A file that was unpacked or converted is a plain table."""
    if not item.profile.get("converted"):
        return item.name
    return re.sub(r"(?i)\.parquet$", ".csv", re.sub(r"(?i)\.gz$", "", item.name))


def lift(items, versions):
    """Read the largest library files on a worker, if a question's files are too large to send.

    items are the inputs in their order, and versions those that this person can open, by ID.
    """
    items = list(items)

    def light():
        sent = [i for i in items if not i.profile.get("mounted")]
        packed = code_files.stored(CodeInput.objects.filter(pk__in=[i.pk for i in sent]))
        size = sum(i.size for i in sent)
        return size <= code_files.MAX_INPUT and packed <= code_files.MAX_PACKED

    for item in sorted(items, key=lambda i: -i.size):
        if light():
            break
        if item.version in versions and not item.profile.get("mounted"):
            found = versions[item.version]
            items[items.index(item)] = attach(item.owner, item.lab, found, reuse=False)
    return items


def known(sha256, name):
    """What a worker found in this file before, if anything."""
    found = LibraryVersion.objects.filter(sha256=sha256, profile__isnull=False)
    if name.lower().endswith(CELLS):
        # The same contents under another name were read as something else.
        found = found.filter(profile__has_key="cells")
    return found.values_list("profile", flat=True).first() or {}


def limits(files):
    """The least that a program gets on a worker with room for these files."""
    from .worker_setup import full

    agents = ComputeAgent.objects.filter(
        enabled=True, file_space__gte=total(files), seen__gt=timezone.now() - timedelta(days=1)
    )
    found = [full(f.get("limits") or {}) for f in agents.values_list("facts", flat=True)]
    found = found or [full({})]
    return {k: min(f[k] for f in found) for k in ("seconds", "memoryMB")}


def guide(files, seconds):
    """What a model has to know to write a program for files that stay on the worker."""
    cells = "".join(cells_guide(f) for f in single(files))
    large = mounts([f for f in files if f not in single(files)])
    if not large:
        return cells
    held = limits(large)
    names = " and ".join(f"in/{f['name']} ({gigabytes(f['size'])})" for f in large)
    minutes = min(seconds, held["seconds"]) // 60
    return (
        f"\n\nLarge files: {names}. Do not load such a file whole. The program has "
        f"{held['memoryMB'] / 1024:.3g} GB of memory in all, which includes what it writes to its "
        "folder. Read only the columns that the question needs, in pieces, and add up as you go. In "
        "Python use pandas.read_csv(path, usecols=[...], dtype={...}, chunksize=1_000_000), or "
        "pyarrow.dataset.dataset(path, format=...).to_batches(columns=[...], filter=...), which is "
        "faster and also reads Parquet. In R use readr::read_csv_chunked, or read_csv with col_select. "
        "R can't read Parquet here. Keep columns with few values as categories. A run may take a few "
        f"minutes, and stops after {minutes}. Read the file once if you can. The files can't be "
        "changed. After the program, Solvio counts the rows of each group in the file, so give "
        "“where” for every group that column values can define." + cells
    )


def whole(file):
    """What a single-cell file takes in memory, what a program has, in GB, and whether it fits."""
    about = file.get("cells") or {}
    loads = about.get("loads", file["size"] * 3) / 2**30
    memory = limits([file])["memoryMB"] / 1024
    # Programs copy the matrix at least once, and need room for their own work.
    return loads, memory, 2.5 * loads < memory


def cells_guide(file):
    """The same for a single-cell file. A program can load a small one and reads others in pieces."""
    about = file.get("cells") or {}
    loads, memory, fits = whole(file)
    size = f"{loads:.1f}" if loads >= 0.1 else "under 0.1"
    who = about.get("patient")
    return (
        f"\n\nSingle-cell file: in/{file['name']}, an AnnData file. Its rows are cells and “columns” "
        "are the labels of cells, in obs. “single_cell” says what else it holds: the matrix with raw "
        "counts, the labels with their number of cells and donors, the column that names the donor "
        "or sample, the columns that describe donors, and the stored maps in obsm. Write Python, "
        "because R can’t open the file. Python can run edgeR or DESeq2 with subprocess and Rscript.\n"
        f"- Its matrices take {size} GB in memory. The program has {memory:.3g} GB in all. "
        + (
            "It can load the file with anndata.read_h5ad(path), without backed.\n"
            if fits
            else "Never load it whole. Read obs and var with anndata.io.read_elem(f[“obs”]) on an "
            "h5py.File. Read the matrix in slices of about 5,000 cells with "
            "anndata.io.sparse_dataset(f[path])[start:stop], keep the genes and cells that you need, "
            "and add up as you go. For a new map or clustering, take a random subset of at most "
            "30,000 cells and say so.\n"
        )
        + "- Cells of one donor are alike, so they are not independent. "
        + (
            f"Compare groups of donors with one value for each {who}, never with one for each cell: "
            "add up the raw counts of its cells in each cell type, or work out its share of each cell "
            "type. That holds for tests, intervals and models. "
            if who
            else "No column seems to name the donor. If one does, use one value for each donor when "
            "you compare groups. If none does, say in the answer that cells were compared as if they "
            "were independent, and that this makes a result look more certain than it is. "
        )
        + "Differences between cell types inside the same donors can be described cell by cell.\n"
        "- Leave “shuffle” out. Solvio doesn’t shuffle the values in these files.\n"
        "- In “rows”, count cells: read is every cell of the file, and used those behind the result.\n"
        "- In “groups”, where can hold any labels, such as the disease and the cell type. If n counts "
        "donors, name their column in “each”, and in “least” the fewest cells that a donor needed: "
        '{"label": "patients, B cells", "file": "f.h5ad", "where": {"disease": "asthma", '
        '"cell_type": "B cell"}, "each": "donor_id", "least": 10, "n": 6}. Solvio counts them again.\n'
        "- Use the stored labels and maps. Cluster again, or make a new map, only if the question asks "
        "for it. scanpy, igraph and leidenalg are installed.\n"
        "- Name genes by symbol. Labels such as an unknown cell type are not blanks: say what you did "
        "with them."
    )


def gigabytes(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{max(1, round(size / 1e6))} MB"


def counted(run):
    """The rows of each group in large files, as Solvio's reader counted them, by file."""
    from .code_runs import opened

    if not run.plan.get("mounts"):
        return {}
    reply = opened(run)
    saved = next((f for f in reply.files if f.name == code_files.COUNTS), None) if reply else None
    try:
        return Counts.model_validate_json(saved.content()).root if saved else {}
    except ValueError:
        return {}


class Counted(BaseModel):
    """One group: the rows that match in any spelling and exactly, and those without blanks."""

    where: dict[str, str]
    each: str = ""
    least: int = 1
    alike: int | None = None
    exact: int = 0
    filled: list[tuple[list[str], int]] = Field(default_factory=list, max_length=60)
    # Columns that the file does not have.
    unknown: list[str] = Field(default_factory=list, max_length=200)


class Counts(RootModel):
    root: dict[str, list[Counted]]


# Reading a file before the first question about it


def unread(plan):
    return [f for f in plan.get("files", ()) if f.get("mounted") and "columns" not in f]


def prepare(turn):
    """Have a worker describe the files that nobody has read yet.

    Return the program to run with its input, True to wait, or False when nothing is left to do. A
    file that can't be read raises CannotRead.
    """
    plan = turn.plan["generated"]
    if not unread(plan):
        return False
    run = turn.code_runs.filter(plan__purpose=PURPOSE).order_by("-created").first()
    if run and run.state in ("queued", "running"):
        return True
    if run:
        learn(turn, plan, run)
    for f in unread(plan):
        if about := known(f["sha256"], f["original"]):
            settle(f, about)
    waiting = unread(plan)
    if not waiting:
        # A later step or a restart finds the columns with the question.
        mine = Turn.objects.filter(pk=turn.pk, status="running", started=turn.started)
        return not mine.update(plan=turn.plan)
    if run:
        raise CannotRead(NOT_READ + run.note)
    asked = {f["sha256"]: [f["name"], path(f)] for f in waiting}
    return READER.read_text(), {"solvio_describe.json": json.dumps(asked).encode()}


def reported(run):
    """What the reader found in each file, by checksum, and the files that it wrote."""
    from . import code_runs

    reply = code_runs.result(run)
    outputs = {o.name: o for o in reply.files} if reply else {}
    try:
        found = json.loads(outputs["files.json"].content())
    except (KeyError, ValueError):
        return {}, {}
    return {k: v for k, v in found.items() if isinstance(v, dict)}, outputs


def learn(turn, plan, run):
    """Keep what the worker found, so that the next question starts at once."""
    found, outputs = reported(run)
    for f in unread(plan):
        about = found.get(f["sha256"])
        if not about:
            continue
        if why := about.get("unreadable"):
            raise CannotRead(f"{f['original']}: {str(why)[:200]}")
        rows = with_columns(f["sha256"], about)
        text = outputs.get(f["sha256"] + ".csv.gz") if about.pop("plain", False) else None
        if text and convert(plan, f, text.content()):
            continue
        rows.update(profile=about)
        settle(f, about)


def with_columns(sha256, about):
    """The versions with these contents. An upload finds no columns in a file of this kind."""
    rows = LibraryVersion.objects.filter(sha256=sha256)
    empty = rows.filter(Q(columns=None) | Q(columns=[]))
    empty.update(columns=[c["name"] for c in about["columns"]])
    return rows


def settle(file, about):
    file.update(about)
    CodeInput.objects.filter(pk=file["input"]).update(profile=dict(about, mounted=True))


def convert(plan, file, packed):
    """Continue with a small Parquet file as CSV, which every check and R can read."""
    from . import code_data
    from .code_chat import pinned, simple_name

    item = CodeInput.objects.get(pk=file["input"])
    try:
        data = code_files.unpacked(packed)
        about = code_data.described("table.csv", data)
    except (ValueError, OverflowError):
        return False
    about["notes"] = [f"{file['original']} was read as CSV."]
    about["converted"] = dict(sha256=file["sha256"], size=file["size"])
    item.size, item.sha256 = len(data), storage.digest(data)
    item.profile, item.data = about, packed
    item.save()
    name = simple_name(called(item), [f["name"] for f in plan["files"] if f is not file])
    made = pinned(item, name)
    file.clear()
    file.update(made)
    return True


# Previews of single-cell files, which only a worker can open


def previews(version):
    recent = timezone.now() - timedelta(days=1)
    runs = CodeRun.objects.filter(plan__preview__sha256=version.sha256, created__gt=recent)
    return runs.defer("transfer", "output").order_by("-created")


def seen(user, lab, version):
    """What the Files page can show of a single-cell file now."""
    from . import code_runs

    if about := known(version.sha256, CELLS):
        file = dict(name=CELLS, size=version.size, sha256=version.sha256, cells=about["cells"])
        loads, memory, fits = whole(file)
        return dict(
            kind="cells",
            rows=about["rows"],
            columns=[c["name"] for c in about["columns"]],
            loads=round(loads, 1),
            memory=round(memory, 1),
            fits=fits,
            **{k: v for k, v in about["cells"].items() if k != "loads"},
        )
    run = previews(version).first()
    if run and run.state in ("queued", "running"):
        waits = run.state == "queued"
        return dict(kind="reading", stage="Waiting for a worker" if waits else run.note)
    why = refused(code_runs.available(user, lab), [dict(name=CELLS, sha256="", size=version.size)])
    if why:
        return dict(
            kind=None, why="There is no preview, because a worker has to open this file. " + why
        )
    return dict(kind=None, why=run.note, again=True) if run else dict(kind="unread")


def preview(user, lab, version):
    """Have a worker describe a single-cell file, unless one did or does."""
    from . import code_runs
    from .compute_backend import PolicyError
    from .models import Lab
    from .worker_pool import policy

    now = seen(user, lab, version)
    if now["kind"] != "unread" and not now.get("again"):
        return now
    file = dict(name="file" + CELLS, size=version.size, sha256=version.sha256)
    file["version"] = str(version.pk)
    asked = {version.sha256: [file["name"], path(file)]}
    try:
        code_runs.submit(
            user,
            Lab.objects.get(pk=policy().lab),
            "python",
            READER.read_text(),
            {"solvio_describe.json": json.dumps(asked).encode()},
            purpose=PURPOSE,
            mounts=[file],
            preview=dict(sha256=version.sha256, lab=str(lab.pk) if lab else ""),
        )
    except PolicyError as exc:
        return dict(kind=None, why=str(exc))
    return seen(user, lab, version)


def added(user, lab, version):
    """Describe a new single-cell file at once, if a worker can."""
    from .code_runs import supported

    if version.suffix == CELLS and supported():
        transaction.on_commit(lambda: preview(user, lab, version), robust=True)


def previewed(run):
    """Keep what a worker found in a file that nobody asked about yet."""
    sha256 = run.plan["preview"]["sha256"]
    about = reported(run)[0].get(sha256, {})
    if "columns" in about:
        with_columns(sha256, about).update(profile=about)
    elif run.state != "cancelled" and run.note != DELETED:
        CodeRun.objects.filter(pk=run.pk).update(
            note=str(about.get("unreadable") or NOT_READ + run.note)[:240]
        )


# Choosing a worker


def suits(agent, run, images):
    """Whether this worker should take the run. One that has the files already goes first.

    images are those that can run programs. Each type of processor has its own.
    """
    files = run.plan.get("mounts")
    if not files:
        return True
    if agent.file_space < total(files) or single(files) and not agent.cells:
        return False
    lacking = total([f for f in files if f["sha256"] not in agent.files])
    if not lacking:
        return True
    now = timezone.now()
    others = ComputeAgent.objects.filter(
        lab_id=agent.lab_id,
        enabled=True,
        paused=False,
        draining=False,
        code_image__in=images,
        file_space__gte=total(files),
        seen__gt=now - timedelta(seconds=20),
        **(dict(cells=True) if single(files) else {}),
    ).exclude(pk=agent.pk)
    for held, *jobs in others.values_list("files", "run", "code_run"):
        if total([f for f in files if f["sha256"] not in held]) < lacking:
            # Wait for a busy worker no longer than fetching the files may take.
            fetching = timedelta(seconds=lacking / FETCHED) if any(jobs) else PREFER
            if run.created > now - max(PREFER, fetching):
                return False
    return True


def present(run):
    """Whether the files of a run are all still stored."""
    wanted = {f["version"] for f in run.plan.get("mounts", ())}
    if not wanted:
        return True
    return LibraryVersion.objects.filter(pk__in=wanted, file__deleted=None).count() == len(wanted)


def listed(run):
    """What a worker needs to know to fetch the files of its job."""
    sizes = {f["sha256"]: f["size"] for f in run.plan["mounts"]}
    return json.dumps([dict(sha256=k, size=v) for k, v in sizes.items()]).encode()


def names(run):
    if "preview" in run.plan:
        return "the file"
    return " and ".join(f["name"] for f in run.plan["mounts"][:3])


# Requests from workers


@csrf_exempt
@require_GET
def part(request):
    """The next part of one file of the job that this worker has now."""
    from .code_runs import allowed, show
    from .worker_pool import PolicyError, current, identify

    agent, _ = identify(request)
    if not agent:
        return HttpResponse(status=403)
    sha256 = request.headers.get("X-Solvio-File", "")
    offset = request.headers.get("X-Solvio-Offset", "")
    if not re.fullmatch(r"[0-9]{1,15}", offset):
        return HttpResponse(status=400)
    run = (
        CodeRun.objects.select_related("author", "lab")
        .defer("transfer", "output")
        .filter(pk=agent.code_run_id, state="running")
        .first()
    )
    item = (
        next((f for f in run.plan.get("mounts", ()) if f["sha256"] == sha256), None)
        if run
        else None
    )
    if not item or run.plan.get("cancel_requested"):
        return HttpResponse(status=409)
    try:
        if not allowed(run, run.lab, current()):
            return HttpResponse(status=409)
    except PolicyError:
        return HttpResponse(status=503)
    start = int(offset)
    if start >= item["size"]:
        return HttpResponse(status=416)
    version = LibraryVersion.objects.filter(
        pk=item["version"], sha256=sha256, file__deleted=None
    ).first()
    if not version:
        return HttpResponse(status=410)
    # A long transfer holds no database connection and no lock while it reads the store.
    ComputeAgent.objects.filter(pk=agent.pk).update(seen=timezone.now())
    try:
        source = storage.open_at(version, start)
        try:
            data = read(source, min(PART, item["size"] - start))
        finally:
            source.close()
    except storage.ERRORS:
        return HttpResponse(status=503)
    before = sum(f["size"] for f in run.plan["mounts"][: run.plan["mounts"].index(item)])
    share = 100 * (before + start) // max(1, total(run.plan["mounts"]))
    show(run, f"Sending {names(run)} to the worker · {min(99, share)}%")
    return HttpResponse(
        data, content_type="application/octet-stream", headers={"Cache-Control": "no-store"}
    )


def read(source, size):
    """Exactly this many bytes. A bucket can return fewer at a time."""
    parts = []
    while size:
        data = source.read(size)
        if not data:
            raise OSError("Stored file is shorter than expected.")
        parts.append(data)
        size -= len(data)
    return b"".join(parts)


@csrf_exempt
@require_POST
@transaction.atomic
def kept(request):
    """Note which files a worker keeps, and answer with those that are no longer stored."""
    from .worker_pool import identify

    agent, _ = identify(request, lock=True)
    if not agent:
        return HttpResponse(status=403)
    try:
        said = json.loads(request.read(1_000_000))["files"]
        if not isinstance(said, list) or len(said) > MAX_KEPT:
            raise ValueError
        said = [s for s in said if isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s)]
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    stored = LibraryVersion.objects.filter(sha256__in=said, file__deleted=None)
    stored = set(stored.values_list("sha256", flat=True))
    agent.files, agent.recheck = [s for s in said if s in stored], False
    agent.save(update_fields=["files", "recheck"])
    gone = [s for s in said if s not in stored]
    return JsonResponse(dict(remove=gone), headers={"Cache-Control": "no-store"})


def recheck():
    """After a file was deleted, have each worker ask which of its copies are still stored."""
    from .code_runs import supported

    if supported():
        workers = ComputeAgent.objects.filter(enabled=True, file_space__gt=0)
        transaction.on_commit(lambda: workers.update(recheck=True), robust=True)


def forget(version):
    """Remove the copies of a file that was deleted for good, here and on workers."""
    from .code_runs import supported

    if supported():
        CodeInput.objects.filter(version=version.pk).delete()
        recheck()
