"""Stage only generated files in a dedicated, clean Pages worktree."""

import shutil
import subprocess
from pathlib import Path

from capture import ROOT


def git(directory, *args):
    return subprocess.check_output(["git", *args], cwd=directory, text=True).strip()


def publish(preview, dest):
    if dest == ROOT or dest.is_relative_to(ROOT) or ROOT.is_relative_to(dest):
        raise ValueError("Choose a separate gh-pages worktree")
    for path, branch in ((ROOT, "main"), (dest, "gh-pages")):
        if (
            Path(git(path, "rev-parse", "--show-toplevel")).resolve() != path
            or git(path, "branch", "--show-current") != branch
        ):
            raise ValueError(f"Expected a {branch} checkout at {path}")
        if git(path, "status", "--porcelain", "--untracked-files=all"):
            raise ValueError(f"Review local changes in {path} before publishing")
    remote = git(ROOT, "remote", "get-url", "--push", "origin")
    if remote != git(dest, "remote", "get-url", "--push", "origin"):
        raise ValueError("The publishing checkout must use the same origin as main")
    if git(dest, "ls-files", "--others", "--ignored", "--exclude-standard"):
        raise ValueError("Unexpected ignored files in gh-pages")
    print("Publishing to origin/gh-pages")
    refs = {
        line.split()[1]: line.split()[0]
        for line in git(
            ROOT, "ls-remote", remote, "refs/heads/main", "refs/heads/gh-pages"
        ).splitlines()
    }
    if refs.get("refs/heads/main") != git(ROOT, "rev-parse", "HEAD"):
        raise ValueError("Push the reviewed main revision before publishing")
    previous = refs.get("refs/heads/gh-pages")
    if previous and git(dest, "rev-parse", "HEAD") != previous:
        raise ValueError("Sync gh-pages with its remote before publishing")
    if (
        not previous
        and subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "HEAD"], cwd=dest, stdout=subprocess.DEVNULL
        ).returncode
        == 0
    ):
        raise ValueError("Use an empty orphan gh-pages worktree for the first publication")
    old = set(git(dest, "ls-files", "-z").strip("\0").split("\0")) - {""}
    files = {str(p.relative_to(preview)) for p in preview.rglob("*") if p.is_file()}
    if old and (".nojekyll" not in old or "index.html" not in old):
        raise ValueError("The branch does not look like generated output")
    if any(
        (dest / p).is_symlink()
        or not (dest / p).is_file()
        or p not in files
        and not (p.startswith("assets/") or p.endswith(".html"))
        for p in old
    ):
        raise ValueError("Unexpected files in gh-pages. Review them before publishing.")
    for name in old - files:
        (dest / name).unlink()
    shutil.copytree(preview, dest, dirs_exist_ok=True)
    git(dest, "add", "--all")
    tree = git(dest, "write-tree")
    summary = git(dest, "diff", "--cached", "--stat")
    if not summary:
        print("No publication changes.")
        return
    print(summary)
    print("Review with git diff --cached in", dest)
    if (
        input("Type publish to commit and push gh-pages, or press Enter to leave it staged. ")
        != "publish"
    ):
        return
    if git(dest, "write-tree") != tree or git(dest, "branch", "--show-current") != "gh-pages":
        raise ValueError("The publication changed during review")
    git(
        dest,
        "commit",
        "-m",
        "Publish Solvio documentation for " + git(ROOT, "rev-parse", "--short", "HEAD"),
    )
    if git(dest, "rev-parse", "HEAD^{tree}") != tree:
        raise ValueError("The committed files changed during review")
    git(dest, "push", remote, "HEAD:refs/heads/gh-pages")
    if git(dest, "ls-remote", remote, "refs/heads/gh-pages").split()[0] != git(
        dest, "rev-parse", "HEAD"
    ):
        raise RuntimeError("Could not confirm the deployed revision")
    print("Remote gh-pages verified. Check the live site after Pages finishes building.")
