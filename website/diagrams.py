"""Draw the Mermaid diagrams of the guides as SVG, so that the site needs no script for them."""

import argparse
import base64
import hashlib
import json
import re
import subprocess

from capture import HERE, ROOT

DRAWN = HERE / "diagrams"
MERMAID = "13.0.0"
FONT = "frontend/node_modules/@fontsource-variable/dm-sans/files/dm-sans-latin-wght-normal.woff2"
FENCE = re.compile(r"^```mermaid\n(.*?)^```$", re.M | re.S)
THEME = {
    "fontFamily": "DM Sans, DM, sans-serif",
    "fontSize": "16px",
    "primaryColor": "#edf7f4",
    "primaryBorderColor": "#006c64",
    "primaryTextColor": "#102f36",
    "lineColor": "#475f66",
    "edgeLabelBackground": "#ffffff",
}
CONFIG = {
    "startOnLoad": False,
    "securityLevel": "strict",
    "theme": "base",
    "themeVariables": THEME,
    "htmlLabels": False,
    "flowchart": {"htmlLabels": False, "nodeSpacing": 36, "rankSpacing": 52, "padding": 14},
}


def digest(source):
    settings = json.dumps([MERMAID, CONFIG], sort_keys=True)
    return hashlib.sha256((settings + source).encode()).hexdigest()[:16]


def path(page, number):
    return DRAWN / f"{page}-{number}.svg"


def drawn(page, number, source):
    """The saved drawing of a diagram, or None if its text has changed."""
    file = path(page, number)
    if file.is_file():
        svg = file.read_text()
        if f'data-source="{digest(source)}"' in svg:
            return svg.strip()


def library():
    folder = ROOT / "output/mermaid" / MERMAID
    script = folder / "node_modules/mermaid/dist/mermaid.min.js"
    if not script.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "package.json").write_text('{"private": true}')
        command = ["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund"]
        subprocess.run([*command, f"mermaid@{MERMAID}"], cwd=folder, check=True)
    return script


def draw(pages):
    """Draw what is missing or has changed, and remove drawings that no guide uses."""
    from playwright.sync_api import sync_playwright

    wanted = {}
    for page in pages:
        text = (ROOT / f"docs/{page}.md").read_text()
        for number, source in enumerate(FENCE.findall(text), 1):
            if "accTitle:" not in source or "accDescr:" not in source:
                raise ValueError(f"Diagram {number} in {page}.md needs accTitle and accDescr")
            wanted[page, number] = source
    DRAWN.mkdir(exist_ok=True)
    for file in set(DRAWN.glob("*.svg")) - {path(*key) for key in wanted}:
        file.unlink()
    todo = {key: source for key, source in wanted.items() if not drawn(*key, source)}
    if not todo:
        return
    font = base64.b64encode((ROOT / FONT).read_bytes()).decode()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        tab = browser.new_page()
        tab.set_content(
            "<style>@font-face{font-family:'DM Sans';font-weight:100 1000;"
            f"src:url(data:font/woff2;base64,{font})}}body{{font-family:'DM Sans'}}</style><p>Text"
        )
        tab.add_script_tag(path=library())
        tab.evaluate(
            "async config => {await document.fonts.load('16px \"DM Sans\"'); mermaid.initialize(config)}",
            CONFIG,
        )
        for (page, number), source in todo.items():
            svg = tab.evaluate(
                "async ([id, source]) => (await mermaid.render(id, source)).svg",
                [f"diagram-{page}-{number}", source],
            )
            width = re.search(r'viewBox="\S+ \S+ (\S+) ', svg)[1]
            svg = svg.replace("<svg ", f'<svg data-source="{digest(source)}" ', 1)
            svg = re.sub(r'width="100%"', f'width="{round(float(width))}"', svg, count=1)
            path(page, number).write_text(svg + "\n")
            print("Drew", path(page, number).relative_to(ROOT))
        browser.close()


if __name__ == "__main__":
    from build import PAGES

    argparse.ArgumentParser(description=__doc__).parse_args()
    draw(PAGES)
