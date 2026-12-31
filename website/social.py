"""Render share cards offline with the site's own type, artwork and synthetic data."""

import json
import struct
import subprocess

from capture import HERE
from playwright.sync_api import sync_playwright

SITE = "https://robert-mcdermott.github.io/solvio/"
CARDS = {"social.png": (1200, 630), "social-github.png": (1280, 640)}
ALT = (
    "Solvio, open-source and self-hosted AI for biomedical research. "
    "Volcano plot comparing synthetic basal-like and luminal profiles across 600 genes."
)


DESCRIPTIONS = {
    "index": "Solvio is an open-source, self-hosted AI assistant for biomedical research. Ask a question about your data, see how the answer was checked and review the evidence.",
    "gallery": "Explore desktop screenshots of Solvio’s generated analyses, interactive plots, study reviews and lab projects with synthetic examples.",
    "research": "Try Solvio’s research skills with synthetic data. Explore a volcano plot, compare survival curves and ask about selected results in chat.",
    "search": "Search PubMed, read open papers whole, compare them in a table and see the passage or table row behind each citation in Solvio.",
    "chat-analysis": "Ask a question about a table. Solvio runs a built-in method or writes a program, checks the answer and shows how it got there.",
    "data-library": "Keep files for yourself, your lab or a project in Solvio. Use them in chat, ask about PDFs and pictures and see where a saved result came from.",
    "generated-analysis": "How Solvio runs a program that a model wrote, what it checks before and after the answer, and how a research task reaches its report.",
    "accuracy": "How often Solvio was right on published studies, sealed questions, made-up data and whole papers, and how to repeat the tests.",
    "code-isolation": "How Solvio contains programs that a model wrote: the container, limits, remaining risk, gVisor, files and restarts.",
    "workers": "Add your own Linux servers to Solvio with one command. See what each worker runs and how to update, pause or remove it.",
    "lab-compute": "Run approved analyses in the background for a lab’s projects and check each result in both R and Python.",
    "analysis": "Explore a CSV or TSV in your browser. Check missing values, compare groups, inspect correlations and export vector figures.",
    "public-datasets": "Import a teaching dataset into Solvio, check its source and license, then reproduce the calculation with the same table.",
    "scatter-pilot": "Review a NumPy simulation and explore synthetic coordinates in a rotating 3D scatter plot with Solvio’s optional Podman runner.",
    "bootstrap-pilot": "Configure the optional container runner for reviewed bootstrap calculations and reopen completed runs in Data Chat.",
    "visit-pilot": "Compare pooled visits with participant means in an optional container, using a synthetic dataset.",
    "anndata": "Inspect an AnnData file with Solvio’s optional Podman runner. Check donor coverage and compare measurements across visits.",
    "system": "Install Solvio with local accounts and SQLite. Configure models, optional analysis runners, lab access and organization branding.",
    "models": "Configure model providers and reasoning levels in Solvio. Review context limits and choose a model to check citations.",
    "architecture": "See how Solvio handles research conversations, background jobs, lab membership and access to shared projects.",
    "oidc": "Set up optional OpenID Connect sign-in for Solvio and review how it works alongside local accounts.",
    "entra": "Configure optional Microsoft Entra ID sign-in for a self-hosted Solvio installation.",
    "postgres": "Configure PostgreSQL for Solvio and test the optional row-level security policies for lab and project data.",
    "activity": "Review lab events, project data access and exports in the Solvio activity log.",
    "retention": "Configure chat retention, daily cleanup and holds for a Solvio lab workspace.",
    "analysis-environments": "Build an optional analysis environment for Data Chat and review a bootstrap histogram with Seaborn.",
    "execution-portability": "Compare Solvio’s browser and container execution options, including rootless Podman and the Linux Docker adapter.",
    "hpc-testing": "Test a synthetic Nextflow pipeline on a disposable Slurm node in Podman. See what Solvio can run in chat and what an institutional cluster still needs.",
}


def render_cards(assets, template):
    example = json.loads(
        subprocess.check_output(["node", "--experimental-strip-types", "social.mjs"], cwd=HERE)
    )
    preview = assets / "social.html"
    preview.write_text(template.render(**example))
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(assets.as_uri() + "/")
                    else route.abort()
                ),
            )
            page.goto(preview.as_uri())
            page.evaluate("document.fonts.ready")
            if not page.evaluate("""() => document.images[0].naturalWidth > 0 &&
                [...document.fonts].every(font => font.status === 'loaded') &&
                document.querySelector('canvas').getContext('2d').getTransform().a === 2"""):
                raise ValueError("Incomplete artwork or fonts on social card")
            for filename, (width, height) in CARDS.items():
                page.set_viewport_size({"width": width, "height": height})
                image = page.screenshot(path=assets / filename)
                if struct.unpack(">II", image[16:24]) != (width, height):
                    raise ValueError(f"Unexpected social card dimensions: {filename}")
                if len(image) >= 1_000_000:
                    raise ValueError(f"Social card is too large: {filename}")
            browser.close()
    finally:
        preview.unlink()
