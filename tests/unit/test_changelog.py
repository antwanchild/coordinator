from pathlib import Path
import tempfile
import unittest

from scripts.promote_changelog import (
    parse_fragment,
    promote_changelog,
    read_fragments,
    release_changelog,
)


class ChangelogTests(unittest.TestCase):
    def test_promotes_notes_and_preserves_published_history(self):
        history = "## [1.0.0] - 2026-01-01\n\n### Fixed\n\n- Old entry\n"
        notes = "### Added\n\n- Export both sheets.\n\n### Fixed\n\n- Restore drafts."
        original = f"# Changelog\n\n## [Unreleased]\n\n{notes}\n\n{history}"
        self.assertEqual(
            promote_changelog(original, "1.1.0", "2026-11-24"),
            f"# Changelog\n\n## [Unreleased]\n\n## [1.1.0] - 2026-11-24\n\n{notes}\n\n{history}",
        )

    def test_empty_notes_get_an_explicit_fallback(self):
        result = promote_changelog("# Changelog\n\n## [Unreleased]\n", "1.0.0", "2026-11-24")
        self.assertIn("## [1.0.0] - 2026-11-24\n\nNo user-facing changes.", result)

    def test_rejects_missing_misplaced_or_duplicate_unreleased(self):
        for text in (
            "# Changelog\n",
            "## [1.0.0]\n\n## [Unreleased]\n",
            "## [Unreleased]\n\n## [Unreleased]\n",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                promote_changelog(text, "1.1.0", "2026-11-24")

    def test_rejects_duplicate_release_including_v_prefix(self):
        for version in ("1.0.0", "v1.0.0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                promote_changelog(
                    f"## [Unreleased]\n\n## [{version}] - 2026-01-01\n",
                    "1.0.0",
                    "2026-11-24",
                )

    def test_rejects_invalid_version_or_date(self):
        for version, date in (("v1.0.0", "2026-11-24"), ("1.0.0", "2026-02-30")):
            with self.subTest(version=version, date=date), self.assertRaises(ValueError):
                promote_changelog("## [Unreleased]\n", version, date)


class FragmentTests(unittest.TestCase):
    def test_rejects_malformed_fragments(self):
        for text in (
            "",
            "### Fixed",
            "### Unknown\n- Entry",
            "- Entry",
            "### Fixed\n- ",
            "### Fixed\n- Entry\n### Fixed\n- Again",
            "### Fixed\nSome prose",
            "### Fixed\n- Entry\n  - Nested",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_fragment(text)

    def test_release_collects_sorted_fragments_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "changelog.d"
            directory.mkdir()
            readme = directory / "README.md"
            readme.write_text("Contributor documentation")
            (directory / "b.md").write_text("### Fixed\n- Second fix\n")
            (directory / "a.md").write_text(
                "\ufeff### Fixed\n- First fix\n### Added\n- New feature\n", encoding="utf-8"
            )
            history = "## [1.0.0] - 2026-01-01\n\n### Legacy category\n\n- Old entry\n"
            changelog = root / "CHANGELOG.md"
            changelog.write_text(
                "# Changelog\n\n## [Unreleased]\n\n### Fixed\n\n- Pending fix\n\n" + history
            )
            release_changelog(changelog, directory, "1.1.0", "2026-12-31")
            result = changelog.read_text()
            self.assertIn("## [Unreleased]\n\n## [1.1.0] - 2026-12-31", result)
            self.assertIn(
                "### Added\n\n- New feature\n\n### Fixed\n\n- Pending fix\n- First fix\n- Second fix",
                result,
            )
            self.assertTrue(result.endswith(history))
            self.assertEqual(list(directory.iterdir()), [readme])

    def test_validation_does_not_consume_pending_notes(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fragment = directory / "pending.md"
            fragment.write_text("### Docs\n- Explain imports\n")
            self.assertEqual(len(read_fragments(directory)), 1)
            self.assertEqual(fragment.read_text(), "### Docs\n- Explain imports\n")

    def test_invalid_release_leaves_changelog_and_fragments_untouched(self):
        for failure in ("malformed", "duplicate", "version"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                directory = root / "changelog.d"
                directory.mkdir()
                fragment = directory / "a.md"
                fragment.write_text("### Fixed\n- A fix\n")
                bad = directory / "z.md"
                bad.write_text("Bad prose" if failure == "malformed" else "### Added\n- Feature")
                changelog = root / "CHANGELOG.md"
                original = "## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n\n- History\n"
                changelog.write_text(original)
                version = "invalid" if failure == "version" else "1.0.0"
                with self.assertRaises(ValueError):
                    release_changelog(changelog, directory, version, "2026-12-31")
                self.assertEqual(changelog.read_text(), original)
                self.assertTrue(fragment.exists())
                self.assertTrue(bad.exists())

    def test_rejects_unexpected_files_directories_and_symlinks(self):
        for kind in ("file", "directory", "symlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                path = directory / "unexpected"
                if kind == "directory":
                    path.mkdir()
                elif kind == "symlink":
                    path.symlink_to(directory / "missing")
                else:
                    path.write_text("unexpected")
                with self.assertRaises(ValueError):
                    read_fragments(directory)

    def test_release_without_fragments_keeps_empty_release_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "changelog.d"
            directory.mkdir()
            changelog = root / "CHANGELOG.md"
            changelog.write_text("## [Unreleased]\n")
            release_changelog(changelog, directory, "1.0.0", "2026-12-31")
            self.assertIn("No user-facing changes.", changelog.read_text())
