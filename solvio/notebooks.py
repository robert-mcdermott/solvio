"""Turn a saved run into a Jupyter notebook that shows its results and can carry on from them."""

import base64
import json

# Embedded figures make the file a third larger than the images themselves.
MAX_FIGURES = 4_000_000
SAVED = "saved_result.json"

CHECK = {
    "python": """import hashlib
from pathlib import Path

files = {files}
Path("out").mkdir(exist_ok=True)
for name, wanted in files.items():
    path = Path("in") / name
    if not path.exists():
        print(name, "is missing. Put it in the folder named in.")
    elif hashlib.sha256(path.read_bytes()).hexdigest() != wanted:
        print(name, "is not the file that the saved result came from.")
    else:
        print(name, "is the same file.")""",
    "r": """files <- c({files})
dir.create("out", showWarnings = FALSE)
for (name in names(files)) {{
  path <- file.path("in", name)
  if (!file.exists(path)) {{
    cat(name, "is missing. Put it in the folder named in.\\n")
  }} else if (requireNamespace("digest", quietly = TRUE) &&
             digest::digest(path, algo = "sha256", file = TRUE) != files[[name]]) {{
    cat(name, "is not the file that the saved result came from.\\n")
  }} else {{
    cat(name, "is there.\\n")
  }}
}}""",
}
SHOW = {
    "python": """from IPython.display import Image, display

for name in {names}:
    display(Image("out/" + name))""",
    "r": """for (name in c({names})) {{
  IRdisplay::display_png(file = file.path("out", name))
}}""",
}
COMPARE = {
    "python": """import json
import math
from pathlib import Path

before = json.loads(Path("saved_result.json").read_text())["estimates"]
now = {e["name"]: e["value"] for e in json.loads(Path("out/result.json").read_text())["estimates"]}
for e in before:
    a, b = e["value"], now.get(e["name"])
    same = a == b or None not in (a, b) and math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-12)
    print("same   " if same else "DIFFERS", e["name"], "| before:", a, "| now:", b)""",
    "r": """before <- jsonlite::fromJSON("saved_result.json", simplifyVector = FALSE)$estimates
now <- jsonlite::fromJSON("out/result.json", simplifyVector = FALSE)$estimates
for (e in before) {
  a <- e$value
  b <- NULL
  for (n in now) if (identical(n$name, e$name)) b <- n$value
  same <- identical(a, b) ||
    (!is.null(a) && !is.null(b) && abs(a - b) <= max(1e-12, 1e-6 * max(abs(a), abs(b))))
  cat(if (same) "same   " else "DIFFERS", e$name, "| before:", format(a), "| now:", format(b), "\\n")
}""",
}
KERNELS = {
    "python": dict(
        kernelspec=dict(name="python3", display_name="Python 3", language="python"),
        language_info=dict(name="python"),
    ),
    "r": dict(
        kernelspec=dict(name="ir", display_name="R", language="R"), language_info=dict(name="R")
    ),
}


def stream(name, text):
    return [dict(output_type="stream", name=name, text=text)] if text.strip() else []


def picture(data):
    image = base64.b64encode(data).decode()
    return dict(output_type="display_data", data={"image/png": image}, metadata={})


def build(title, answer, about, language, program, files, reply):
    """A notebook as text. Its outputs are those of the saved run."""
    cells = []

    def add(kind, source, outputs=()):
        cell = dict(id=f"cell-{len(cells) + 1}", cell_type=kind, metadata={}, source=source)
        if kind == "code":
            cell.update(execution_count=None, outputs=list(outputs))
        cells.append(cell)

    quoted = ", ".join(f"{json.dumps(f['name'])} = {json.dumps(f['sha256'])}" for f in files)
    listed = {
        "python": json.dumps({f["name"]: f["sha256"] for f in files}, indent=4),
        "r": quoted,
    }
    add("markdown", f"# {title}\n\n{answer}")
    add(
        "markdown",
        "## Before you run it\n\nThe outputs below are from the saved run, so you can read them without "
        "running anything. To run it, put the input files in a folder named `in` beside this notebook. "
        f"The files in `out` are then replaced.\n\n{about}",
    )
    add("code", CHECK[language].format(files=listed[language]))
    add("markdown", "## Program")
    add(
        "code",
        program.rstrip("\n"),
        [*stream("stdout", reply.stdout), *stream("stderr", reply.stderr)],
    )
    figures = [f for f in reply.files if f.name.lower().endswith(".png")]
    if figures:
        names = ", ".join(json.dumps(f.name) for f in figures)
        fits = sum(f.size for f in figures) <= MAX_FIGURES
        add("markdown", "## Figures")
        add(
            "code",
            SHOW[language].format(names=f"[{names}]" if language == "python" else names),
            [picture(f.content()) for f in figures] if fits else [],
        )
    if any(f.name == "result.json" for f in reply.files):
        add("markdown", "## Compare with the saved result\n\nRun this after the program.")
        add("code", COMPARE[language])
    add("markdown", "## Continue\n\nThe program’s variables are still there for the next step.")
    add("code", "")
    book = dict(nbformat=4, nbformat_minor=5, metadata=KERNELS[language], cells=cells)
    return json.dumps(book, ensure_ascii=False, indent=1) + "\n"
