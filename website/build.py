"""Generate a standalone, project-path-safe documentation site."""

import argparse
import hashlib
import json
import re
import shutil
import struct
import tempfile
import tomllib
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from capture import CACHE, HERE, ROOT, SCENES, SIZES, capture, stamp
from diagrams import draw, drawn
from jinja2 import Environment, FileSystemLoader
from markdown_it import MarkdownIt
from social import ALT, DESCRIPTIONS, SITE, render_cards

REPO = "https://github.com/robert-mcdermott/solvio"
OUT = ROOT / "output/site/solvio"
GROUPS = {
    "Researcher guide": {
        "research": "Your first analysis",
        "search": "Search and citations",
        "chat-analysis": "Data Chat",
        "data-library": "Research files",
        "analysis": "Tables and figures",
        "public-datasets": "Public datasets",
        "scatter-pilot": "Synthetic 3D plots",
        "bootstrap-pilot": "Bootstrap in containers",
        "visit-pilot": "Repeated visits",
        "anndata": "Inspect AnnData",
        "generated-analysis": "How generated analyses work",
        "accuracy": "How accurate it is",
    },
    "System guide": {
        "system": "Install Solvio",
        "models": "Models and reasoning",
        "workers": "Workers",
        "lab-compute": "Shared pipelines",
        "code-isolation": "How generated code is contained",
        "architecture": "Services and labs",
        "oidc": "OpenID Connect",
        "entra": "Microsoft Entra ID",
        "postgres": "PostgreSQL policies",
        "activity": "Lab activity",
        "retention": "Retention",
        "analysis-environments": "Figure environments",
        "execution-portability": "Execution options",
        "hpc-testing": "Research computing & HPC",
    },
}
PAGES = {k: v for pages in GROUPS.values() for k, v in pages.items()}


class Feature(NamedTuple):
    title: str
    anchor: str
    category: str


FEATURES = {
    "curves": Feature(
        "Ask for an analysis no menu covers", "write-code-for-a-question", "Generated analyses"
    ),
    "workbook": Feature("Attach an Excel workbook", "use-an-excel-workbook", "Generated analyses"),
    "trial": Feature("Ask about several tables", "ask-about-several-tables", "Generated analyses"),
    "approve": Feature(
        "Approve before anything runs", "write-code-for-a-question", "Generated analyses"
    ),
    "task": Feature(
        "Research a question in steps",
        "research-a-question-in-several-steps",
        "Generated analyses",
    ),
    "together": Feature(
        "See each finding as it comes in",
        "research-a-question-in-several-steps",
        "Generated analyses",
    ),
    "report": Feature(
        "Share a report that says how certain it is",
        "research-a-question-in-several-steps",
        "Generated analyses",
    ),
    "lookup": Feature(
        "Look up what a finding means",
        "look-up-genes-drugs-trials-and-datasets",
        "Generated analyses",
    ),
    "counted": Feature(
        "See which results hold up",
        "allowing-for-the-number-of-tests",
        "Generated analyses",
    ),
    "genes": Feature("Compare sequencing counts", "sequencing-counts", "Generated analyses"),
    "method": Feature(
        "Save a method and use it again", "save-a-method-and-use-it-again", "Generated analyses"
    ),
    "workers": Feature(
        "See which workers are connected", "see-which-workers-are-connected", "Workspace"
    ),
    "fleet": Feature("Manage your workers", "step-1-open-the-workers-page", "Workspace"),
    "addworker": Feature("Add a worker", "step-2-fill-in-the-form", "Workspace"),
    "workercommand": Feature("Set it up with one command", "step-3-run-the-command", "Workspace"),
    "record": Feature(
        "Build on what you already found",
        "continue-a-study-over-several-chats",
        "Generated analyses",
    ),
    "repeated": Feature(
        "Repeat a finding on new data", "repeat-a-finding-on-new-data", "Generated analyses"
    ),
    "noticed": Feature(
        "Spot problems in the data first", "problems-in-the-data", "Generated analyses"
    ),
    "checks": Feature(
        "See how an answer was checked", "what-the-checks-tell-you", "Generated analyses"
    ),
    "cells": Feature("Catch a doubtful result", "how-well-the-checks-work", "Generated analyses"),
    "wholepaper": Feature("Read whole papers", "read-whole-papers", "Papers"),
    "papertable": Feature("Compare papers in a table", "compare-papers", "Papers"),
    "ownpaper": Feature("Ask about your own PDFs", "ask-about-your-pdfs", "Papers"),
    "papervalue": Feature("Use a value from a paper", "values-from-papers", "Papers"),
    "datasets": Feature("Find public datasets", "find-public-datasets", "Public data"),
    "samples": Feature("Confirm the groups", "ask-about-a-public-study", "Public data"),
    "publicstudy": Feature(
        "Answer from a published study", "ask-about-a-public-study", "Public data"
    ),
    "filespage": Feature("Keep files for your lab", "keep-files-in-one-place", "Files"),
    "cellfile": Feature("Look inside single-cell data", "ask-about-single-cell-data", "Files"),
    "donors": Feature("Compare donors, not cells", "ask-about-single-cell-data", "Files"),
    "picture": Feature("Ask about a picture", "ask-about-a-picture", "Files"),
    "origin": Feature(
        "See where a result came from", "save-results-and-see-where-they-came-from", "Files"
    ),
    "suggested": Feature(
        "Let the model suggest files", "research-a-question-in-several-steps", "Files"
    ),
    "bigupload": Feature("Upload large files", "upload-a-large-file", "Files"),
    "genechat": Feature("Ask about a gene in chat", "explore-a-saved-chart", "Plots"),
    "expression": Feature(
        "Differential expression volcano plot", "explore-differential-expression", "Plots"
    ),
    "gwas": Feature("Manhattan and Q–Q plots", "explore-variant-associations", "Plots"),
    "survival": Feature("Kaplan–Meier curves", "estimate-survival-over-time", "Plots"),
    "regression": Feature(
        "Adjusted estimates and sensitivity", "adjust-for-multiple-variables", "Plots"
    ),
    "forest": Feature("Forest plot of study estimates", "compare-reported-estimates", "Plots"),
    "protein": Feature("Protein abundance", "compare-protein-abundance", "Plots"),
    "paired": Feature("Paired fatigue scores", "measure-within-person-change", "Plots"),
    "donorchat": Feature("AnnData donor comparisons", "discuss-an-anndata-result", "Plots"),
    "fit": Feature("Linear regression and residuals", "fit-a-line-in-the-browser", "Plots"),
    "figure": Feature("Scatter and correlation", "inspect-the-plot", "Plots"),
    "groups": Feature("Group comparisons", "compare-groups", "Plots"),
    "distribution": Feature("Score distributions", "try-a-reproducible-example", "Plots"),
    "bootstrap": Feature("Bootstrap intervals", "browser-bootstrap", "Plots"),
    "cox": Feature("Log-rank test and Cox regression", "compare-survival-across-cohorts", "Plots"),
    "proof": Feature("Publication figure", "publication-figures", "Plots"),
    "comparison": Feature("Cross-study checks", "compare-study-results", "Evidence"),
    "synthesis": Feature("Research synthesis", "prepare-a-research-synthesis", "Evidence"),
    "grantpapers": Feature(
        "Papers shared by funded projects", "screen-linked-publications-across-projects", "Evidence"
    ),
    "reviewed": Feature("Review evidence", "save-and-review-evidence", "Evidence"),
    "cohort": Feature(
        "Baseline comparisons and visit coverage",
        "compare-baseline-characteristics-and-visit-coverage",
        "Data Chat",
    ),
    "workflow": Feature("Multi-step analysis", "plan-a-table-workflow", "Data Chat"),
    "python": Feature("Review Python", "python-drafts", "Data Chat"),
    "nfcore": Feature("Compare nf-core releases", "browse-nf-core-pipelines", "Data Chat"),
    "nfcoreplot": Feature(
        "Explore a verified pipeline result", "open-a-verified-result-in-chat", "Plots"
    ),
    "rerun": Feature("Compare workflow runs", "reuse-a-workflow-across-tables", "Data Chat"),
    "files": Feature("Find a dataset", "find-and-manage-datasets-in-chat", "Data Chat"),
    "library": Feature("Project library", "keep-a-project-record", "Workspace"),
    "models": Feature("Models and reasoning", "configure-multiple-providers", "Workspace"),
    "branding": Feature("Organization branding", "organization-branding", "Workspace"),
    "results": Feature("Find a saved result", "find-a-saved-result", "Data Chat"),
    "resultchat": Feature("Analysis follow-ups", "bring-a-result-to-chat", "Data Chat"),
    "skillchat": Feature("Start a skill in chat", "start-a-skill-in-chat", "Data Chat"),
    "prompts": Feature("Research questions", "plan-the-next-review", "Evidence"),
    "timeline": Feature("Publication timeline", "publication-timeline", "Evidence"),
    "papers": Feature("Compare papers", "compare-publications", "Evidence"),
    "evidence": Feature("Inspect a citation", "read-the-evidence", "Evidence"),
    "citations": Feature("Check quantitative claims", "check-quantitative-claims", "Evidence"),
    "sitecontext": Feature("Check site coverage", "check-for-overclaims", "Evidence"),
    "watches": Feature("PubMed watches", "monitor-pubmed", "Evidence"),
    "funding": Feature("Research funding", "research-funding", "Evidence"),
    "web": Feature("Web citations", "general-web-search", "Evidence"),
    "sources": Feature("Choose search sources", "review-a-search-plan", "Evidence"),
    "review": Feature("Review an analysis", "check-the-inputs", "Data Chat"),
    "sample": Feature("Ask about a table", "ask-about-a-table", "Data Chat"),
    "table": Feature("Inspect input rows", "prepare-a-table", "Data Chat"),
    "history": Feature("Analysis history", "keep-a-record", "Data Chat"),
    "saved": Feature("Saved analysis versions", "save-to-a-project", "Data Chat"),
    "appearance": Feature("Dark mode", "workspace-appearance", "Workspace"),
    "adjudication": Feature("Independent review", "resolve-reviewer-disagreements", "Evidence"),
    "screening": Feature("Screen studies", "screen-studies", "Evidence"),
    "outcomes": Feature("Outcomes and follow-up", "compare-outcomes-and-follow-up", "Evidence"),
    "studyreview": Feature("Study review", "study-review", "Evidence"),
    "skills": Feature("Research skills", "choose-a-research-skill", "Data Chat"),
    "studies": Feature("Evidence table", "build-an-evidence-table", "Evidence"),
    "fields": Feature("Custom evidence fields", "custom-evidence-fields", "Evidence"),
    "templates": Feature("Evidence templates", "reuse-evidence-templates", "Evidence"),
    "reviewer": Feature("Choose a citation reviewer", "choose-a-citation-reviewer", "Evidence"),
}
EXTRA_SHOTS = {
    "chat-analysis": {"paired": "paired-measurements"},
    "analysis": {"figure": "scatter-plots-and-correlation"},
    "system": {"models": "offer-more-than-one-model"},
}
ENV = Environment(loader=FileSystemLoader(HERE), autoescape=True)


def picture_size(name):
    """The width and height in the header of a captured PNG."""
    return struct.unpack(">II", (CACHE / f"{name}-desktop.png").read_bytes()[16:24])


ENV.globals["picture_size"] = picture_size
MD = MarkdownIt("commonmark", {"html": False}).enable("table")


EXAMPLES = (
    "synthetic-dose-response.csv",
    "synthetic-combination-trial.csv",
    "synthetic-crp.csv",
    "synthetic-air-quality.csv",
    "synthetic-visits.csv",
    "synthetic-imaging.csv",
    "synthetic-spirometry.csv",
    "synthetic-lymphocytes.csv",
    "synthetic-trial.xlsx",
)


def link(href):
    destination, sep, fragment = href.partition("#")
    if not destination or urlsplit(destination).scheme:
        return href
    if destination in {f"examples/{name}" for name in EXAMPLES}:
        return f"assets/{Path(destination).name}"
    if destination == "../README.md" and fragment == "run-locally":
        return "system.html#run-locally"
    if destination.endswith(".md") and destination[:-3] in PAGES:
        return destination[:-3] + ".html" + sep + fragment
    path = (ROOT / "docs" / destination).resolve()
    if not path.is_relative_to(ROOT) or not path.exists():
        raise ValueError(f"Missing repository reference {href}")
    kind = "tree" if path.is_dir() else "blob"
    return f"{REPO}/{kind}/main/{path.relative_to(ROOT)}{sep}{fragment}"


def article(page, search):
    tokens = MD.parse((ROOT / f"docs/{page}.md").read_text())
    headings = []
    seen = set()
    sections = []
    diagrams = 0
    for idx, t in enumerate(tokens):
        if t.type == "fence" and t.info.strip() == "mermaid":
            diagrams += 1
            svg = drawn(page, diagrams, t.content)
            if not svg:
                raise ValueError(
                    f"Diagram {diagrams} in {page}.md has changed. Rebuild the website."
                )
            t.type = "html_block"
            wide = " wide" if int(re.search(r' width="(\d+)"', svg)[1]) > 500 else ""
            t.content = f'<figure class="diagram{wide}">{svg}</figure>\n'
        if t.type == "heading_open":
            name = tokens[idx + 1].content.replace("`", "")
            slug = re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", name.lower())).strip("-")
            original = slug
            n = 0
            while slug in seen:
                n += 1
                slug = f"{original}-{n}"
            seen.add(slug)
            t.attrSet("id", slug)
            if t.tag == "h2":
                headings.append((slug, name))
            if t.tag in {"h1", "h2", "h3"}:
                sections.append(
                    {"title": name, "page": PAGES[page], "href": f"{page}.html#{slug}", "text": ""}
                )
        if t.type == "inline":
            for child in t.children:
                if child.type == "link_open":
                    child.attrSet("href", link(child.attrGet("href")))
                if child.type in {"text", "code_inline"} and sections:
                    sections[-1]["text"] += child.content + " "
    search.extend(sections)
    html = MD.renderer.render(tokens, MD.options, {})
    shots = {name: f.anchor for name, f in FEATURES.items() if SCENES[name][0] == page}
    shots.update(EXTRA_SHOTS.get(page, {}))
    # Each picture goes right after its heading, so the last one placed comes first.
    for name, slug in reversed(shots.items()):
        marker = re.search(rf'<h[23] id="{slug}">.*?</h[23]>(?:\s*<p>.*?</p>)?', html, re.S)
        if not marker:
            raise ValueError(f"Missing screenshot section {page}#{slug}")
        picture = ENV.get_template("figure.html").render(name=name, scenes=SCENES)
        html = html[: marker.end()] + picture + html[marker.end() :]
    return html, headings


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                raise ValueError(f"Repeated id {a['id']}")
            self.ids.add(a["id"])
        if tag == "img" and "alt" not in a:
            raise ValueError("Missing image description")
        for key in ("href", "src", "srcset"):
            if key in a:
                self.links.append(a[key])


def check(folder):
    pages = {}
    for path in folder.glob("*.html"):
        doc = Links()
        doc.feed(path.read_text())
        pages[path.name] = doc
    index = json.loads((folder / "assets/search.json").read_text())
    pages["index.html"].links.extend(item["href"] for item in index)
    errors = []
    for name, doc in pages.items():
        for href in doc.links:
            url = urlsplit(href)
            if url.scheme in ("https", "http"):
                continue
            target = unquote(url.path) or name
            if (
                url.scheme
                or url.netloc
                or target.startswith("/")
                or ".." in Path(target).parts
                or not (folder / target).is_file()
                or (
                    url.fragment
                    and (target not in pages or unquote(url.fragment) not in pages[target].ids)
                )
            ):
                errors.append(f"{name} → {href}")
    if errors:
        raise ValueError("Broken site references\n" + "\n".join(errors))
    print(
        f"Checked {len(pages)} pages, {len(index)} search entries and {sum(len(p.links) for p in pages.values())} references"
    )


def stale():
    current = stamp()
    for name in SCENES:
        try:
            manifest = json.loads((CACHE / f"{name}.json").read_text())
            if manifest["source"] == current and all(
                hashlib.sha256((CACHE / f"{name}-{s}.png").read_bytes()).hexdigest()
                == manifest["images"][s]
                for s in SIZES
            ):
                continue
        except (OSError, KeyError, ValueError):
            pass
        yield name


def generate(folder):
    assets = folder / "assets"
    assets.mkdir()
    for file in ("style.css", "site.js", "helix.js"):
        shutil.copyfile(HERE / file, assets / file)
    style_version = hashlib.sha256((assets / "style.css").read_bytes()).hexdigest()[:12]
    shutil.copyfile(ROOT / "frontend/src/mark.svg", assets / "mark.svg")
    for font in ("dm-sans", "source-serif-4"):
        module = ROOT / f"frontend/node_modules/@fontsource-variable/{font}"
        shutil.copyfile(module / f"files/{font}-latin-wght-normal.woff2", assets / f"{font}.woff2")
        shutil.copyfile(module / "LICENSE", assets / f"{font}-LICENSE.txt")
    render_cards(assets, ENV.get_template("social.html"))
    for name in SCENES:
        for size in SIZES:
            file = f"{name}-{size}.png"
            shutil.copyfile(CACHE / file, assets / file)
    (folder / ".nojekyll").touch()
    sample = re.search(
        r"export const sampleTable = `([^`]+)`",
        (ROOT / "frontend/src/dataset.ts").read_text(),
    )
    if not sample:
        raise ValueError("Could not find the built-in oncology example")
    (assets / "synthetic-oncology-fatigue.csv").write_text(sample[1])
    for example in EXAMPLES:
        shutil.copyfile(ROOT / "docs/examples" / example, assets / example)
    search = []
    if FEATURES.keys() != SCENES.keys():
        raise ValueError(f"Gallery and captures disagree on {FEATURES.keys() ^ SCENES.keys()}")
    pages = {
        "index": "AI assistant for biomedical research",
        "gallery": "Screenshot gallery",
        **PAGES,
    }
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    for page, title in pages.items():
        body, toc = article(page, search) if page in PAGES else ("", [])
        group = next((g for g, items in GROUPS.items() if page in items), None)
        result = ENV.get_template("layout.html").render(
            repo=REPO,
            version=version,
            canonical=SITE if page == "index" else f"{SITE}{page}.html",
            preview_image=SITE + "assets/social.png",
            preview_alt=ALT,
            style_version=style_version,
            description=DESCRIPTIONS[page],
            page=page,
            title=title,
            features=FEATURES,
            toc=toc,
            article=body,
            scenes=SCENES,
            groups=GROUPS,
            group=group,
        )
        (folder / f"{page}.html").write_text(result)
    for name, feature in FEATURES.items():
        search.append(
            {
                "title": feature.title,
                "page": "Gallery",
                "href": f"gallery.html#shot-{name}",
                "text": " ".join(SCENES[name][1:]),
            }
        )
    (assets / "search.json").write_text(json.dumps(search, ensure_ascii=False))
    check(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail on missing or stale captures and check the generated preview",
    )
    parser.add_argument(
        "--publish",
        type=Path,
        metavar="GH_PAGES",
        help="Review and publish from a separate gh-pages checkout",
    )
    args = parser.parse_args()
    if args.publish and args.check:
        parser.error("--check cannot publish")
    if not args.check:
        draw(PAGES)
    missing = list(stale())
    if missing:
        print("Missing or stale captures:", ", ".join(missing))
        if args.check:
            raise SystemExit(1)
        capture(missing)
    if args.check:
        from verify import verify

        check(OUT)
        with tempfile.TemporaryDirectory() as tmp:
            expected = Path(tmp)
            generate(expected)
            for path in expected.rglob("*"):
                if (
                    path.is_file()
                    and (OUT / path.relative_to(expected)).read_bytes() != path.read_bytes()
                ):
                    raise ValueError(f"Stale preview file {path.name}. Rebuild the website.")
        verify(OUT)
        return
    OUT.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=OUT.parent) as tmp:
        stage = Path(tmp) / "build"
        stage.mkdir()
        generate(stage)
        if OUT.exists():
            shutil.rmtree(OUT)
        stage.rename(OUT)
    print("Preview", OUT / "index.html")
    if args.publish:
        from publish import publish
        from verify import verify

        verify(OUT)
        publish(OUT, args.publish.resolve())


if __name__ == "__main__":
    main()
