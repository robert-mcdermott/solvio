"""Run with uv run --group website website/test_site.py. Uses only temporary local remotes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish
from build import PAGES, ROOT, article, check, link
from diagrams import FENCE, drawn
from publish import git


class TestSite(unittest.TestCase):
    def test_references(self):
        self.assertEqual(link("../README.md#run-locally"), "system.html#run-locally")
        self.assertEqual(link("search.md#notifications"), "search.html#notifications")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "assets/search.json").write_text("[]")
            for href in ["/assets/search.json", "../file", "index.html#missing", "missing.html"]:
                (root / "index.html").write_text(f'<a href="{href}">Read</a>')
                with self.assertRaises(ValueError):
                    check(root)

    def test_diagrams_are_drawn(self):
        pages = {page: FENCE.findall((ROOT / f"docs/{page}.md").read_text()) for page in PAGES}
        self.assertTrue(any(pages.values()))
        for page, sources in pages.items():
            html, _ = article(page, [])
            self.assertNotIn("language-mermaid", html)
            self.assertEqual(html.count('<figure class="diagram'), len(sources))
            for number, source in enumerate(sources, 1):
                self.assertIsNone(drawn(page, number, source + "    A --> Z\n"))

    def test_first_publication_and_update(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            main = root / "src"
            dest = root / "pages"
            remote = root / "remote.git"
            preview = root / "site"
            preview.mkdir()
            (preview / ".nojekyll").touch()
            (preview / "index.html").write_text("Test")
            (preview / "old.html").write_text("Old")
            git(root, "init", "--bare", "--initial-branch=main", str(remote))
            git(root, "init", "-b", "main", str(main))
            git(main, "remote", "add", "origin", str(remote))
            git(main, "commit", "--allow-empty", "-m", "Initial revision")
            git(main, "push", "origin", "main")
            git(root, "clone", "--no-checkout", str(remote), str(dest))
            with (
                patch.object(publish, "ROOT", main),
                patch("builtins.input", return_value="publish"),
            ):
                with self.assertRaisesRegex(ValueError, "gh-pages"):
                    publish.publish(preview, dest)
                git(dest, "switch", "--orphan", "gh-pages")
                publish.publish(preview, dest)
                self.assertEqual(git(remote, "show", "gh-pages:index.html"), "Test")
                (dest / "local").touch()
                with self.assertRaisesRegex(ValueError, "local changes"):
                    publish.publish(preview, dest)
                (dest / "local").unlink()
                (preview / "old.html").unlink()
                (preview / "index.html").write_text("Revised")
                publish.publish(preview, dest)
                self.assertEqual(git(remote, "show", "gh-pages:index.html"), "Revised")
                self.assertEqual(
                    git(remote, "ls-tree", "--name-only", "gh-pages"), ".nojekyll\nindex.html"
                )
                self.assertEqual(git(main, "status", "--porcelain"), "")


if __name__ == "__main__":
    with patch.dict(
        "os.environ",
        dict(
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_AUTHOR_NAME="Test",
            GIT_COMMITTER_NAME="Test",
            GIT_COMMITTER_EMAIL="test@example.invalid",
            GIT_AUTHOR_EMAIL="test@example.invalid",
        ),
    ):
        unittest.main()
