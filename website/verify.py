"""Check the built project subpath on loopback without saving browser images."""

import hashlib
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from capture import SCENES, SIZES, WORKERS
from playwright.sync_api import expect, sync_playwright
from social import ALT, DESCRIPTIONS, SITE


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check_preview(page, path):
    canonical = SITE if path.stem == "index" else SITE + path.name
    expect(page.locator('link[rel="canonical"]')).to_have_attribute("href", canonical)
    expected = {
        "og:site_name": "Solvio",
        "og:url": canonical,
        "og:type": "website" if path.stem in {"index", "gallery"} else "article",
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:type": "image/png",
        "twitter:card": "summary_large_image",
    }
    for key in ("og", "twitter"):
        expected.update(
            {
                f"{key}:title": page.title(),
                f"{key}:description": DESCRIPTIONS[path.stem],
                f"{key}:image": SITE + "assets/social.png",
                f"{key}:image:alt": ALT,
            }
        )
    for key, value in expected.items():
        attribute = "property" if key.startswith("og:") else "name"
        expect(page.locator(f'meta[{attribute}="{key}"]')).to_have_attribute("content", value)


def verify(folder):
    style_version = hashlib.sha256((folder / "assets/style.css").read_bytes()).hexdigest()[:12]
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Quiet, directory=str(folder.parent))
    ) as server:
        base = f"http://127.0.0.1:{server.server_port}/{folder.name}/"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page()
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "response",
                    lambda response: (
                        errors.append(response.url) if response.status >= 400 else None
                    ),
                )
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_() if route.request.url.startswith(base) else route.abort()
                    ),
                )
                for path in sorted(folder.glob("*.html")):
                    page.goto(base + path.name)
                    check_preview(page, path)
                    expect(page.locator('link[rel="stylesheet"]')).to_have_attribute(
                        "href", f"assets/style.css?v={style_version}"
                    )
                    page.evaluate("document.fonts.ready")
                    for width in [1366, 390]:
                        page.set_viewport_size({"width": width, "height": 850})
                        if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                            errors.append(f"{path.name} overflows at {width}px")
                page.goto(base)
                page.get_by_role("button", name="Menu").click()
                expect(page.get_by_role("navigation", name="Main")).to_be_visible()
                page.keyboard.press("Escape")
                page.locator('a[href="#hpc"]').click()
                for selector, background in (
                    ("thead", "rgb(29, 66, 73)"),
                    ("tbody", "rgb(21, 54, 61)"),
                ):
                    headers = page.locator(f"#hpc {selector} th")
                    expect(headers).to_have_count(3)
                    for cell in headers.all():
                        expect(cell).to_have_css("background-color", background)
                        expect(cell).to_have_css("color", "rgb(255, 255, 255)")
                page.locator('#hpc a[href="hpc-testing.html"]').click()
                expect(page.locator("article h1")).to_contain_text("Nextflow and Slurm")
                for term in ("Nextflow", "Slurm", "HPC"):
                    page.keyboard.press("/")
                    page.get_by_role("searchbox").fill(term)
                    expect(page.locator(".matches a").first).to_have_attribute(
                        "href", re.compile("^hpc-testing[.]html#")
                    )
                    page.keyboard.press("Escape")
                page.goto(base)
                # Keep every desktop capture discoverable from the overview, including
                # scenes behind disclosures and the controls in the guided example.
                shots = page.locator("main figure")
                expect(shots).to_have_count(len(SCENES))
                assert set(shots.evaluate_all("items => items.map(el => el.id)")) == {
                    "shot-" + name for name in SCENES
                }
                page.locator(".spotlight .expand").click()
                expect(page.locator(".viewer img")).to_have_attribute(
                    "src", base + "assets/curves-desktop.png"
                )
                page.keyboard.press("Escape")
                for section in (
                    "generated",
                    "checked",
                    "papers",
                    "files",
                    "analysis",
                    "evidence",
                    "workflows",
                    "labs",
                ):
                    group = page.locator("#" + section)
                    extra = group.locator("details.more")
                    if extra.count():
                        extra.locator("summary").click()
                        expect(extra.locator("figure").first).to_be_visible()
                    examples = group.locator("figure")
                    expect(group.locator("figcaption a")).to_have_count(examples.count())
                    examples.first.locator(".expand").click()
                    page.keyboard.press("ArrowLeft")
                    expect(page.locator(".viewer img")).to_have_attribute(
                        "src", base + examples.last.locator("img").get_attribute("src")
                    )
                    page.keyboard.press("Escape")
                    if extra.count():
                        extra.locator("summary").click()
                for label, scene in [
                    ("Review the data", "review"),
                    ("Explore the figure", "figure"),
                    ("Check a source", "evidence"),
                ]:
                    page.get_by_role("button", name=label).click()
                    link = page.locator(".tour").get_by_role("link", name="Enlarge screenshot")
                    expect(link).to_have_attribute(
                        "href",
                        f"assets/{scene}-desktop.png",
                    )
                    link.click()
                    img = page.locator(".viewer img")
                    expect(img).to_be_visible()
                    page.get_by_role("button", name="Actual size").click()
                    expect(img).to_have_class("full")
                    page.keyboard.press("Escape")
                page.keyboard.press("/")
                page.get_by_role("searchbox").fill("bootstrap")
                page.get_by_role("link", name="Data Chat Browser bootstrap").wait_for()
                page.keyboard.press("Enter")
                page.wait_for_url(base + "chat-analysis.html#browser-bootstrap")
                expect(page.locator("#browser-bootstrap")).to_be_in_viewport()
                page.set_viewport_size({"width": 1366, "height": 960})
                page.get_by_role("link", name="Gallery", exact=True).click()
                shots = page.locator(".tiles figure:visible")
                expect(shots).to_have_count(len(SCENES))
                dimensions = shots.locator("img").evaluate_all("""imgs => Promise.all(
                    imgs.map(async img => {
                        img.loading = "eager"
                        await img.decode()
                        return [img.naturalWidth, img.naturalHeight]
                    })
                )""")
                names = shots.evaluate_all("items => items.map(item => item.id.slice(5))")
                for name, size in zip(names, dimensions, strict=True):
                    # The Workers scenes show only their dialog.
                    assert name in WORKERS or tuple(size) == SIZES["desktop"]
                categories = (
                    "Generated analyses",
                    "Papers",
                    "Public data",
                    "Files",
                    "Workspace",
                    "Evidence",
                    "Data Chat",
                    "Plots",
                )
                for category in categories:
                    page.get_by_role("button", name=category, exact=True).click()
                    names = shots.evaluate_all("items => items.map(item => item.dataset.category)")
                    assert names and set(names) == {category}
                shots.first.locator(".expand").click()
                page.keyboard.press("ArrowRight")
                expect(img).to_have_attribute(
                    "src", base + shots.nth(1).locator("img").get_attribute("src")
                )
                page.get_by_role("button", name="Previous screenshot").click()
                expect(img).to_have_attribute(
                    "src", base + shots.first.locator("img").get_attribute("src")
                )
                page.keyboard.press("Escape")
                page.keyboard.press("/")
                page.get_by_role("searchbox").fill("project library")
                page.locator('a[href="gallery.html#shot-library"]').click()
                expect(page.locator("#shot-library")).to_be_in_viewport()
                expect(shots).to_have_count(len(SCENES))
                page.locator("#shot-library figcaption a").click()
                expect(page.locator("article #shot-library img")).to_be_visible()
                browser.close()
                if errors:
                    raise RuntimeError("\n".join(errors))
                print("Verified guide layouts, gallery, zoom, keyboard search and section links.")
        finally:
            server.shutdown()
            thread.join()
