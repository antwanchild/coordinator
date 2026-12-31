"""Promote curated Unreleased notes without rewriting published history."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re

SECTIONS = ("Added", "Changed", "Fixed", "Removed", "Security", "Docs")


def parse_fragment(text: str) -> dict[str, list[str]]:
    """Parse a fragment containing category headings and single-line bullets."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("### "):
            current = line[4:]
            if current not in SECTIONS or current in sections:
                raise ValueError(f"Invalid or duplicate category: {current}")
            sections[current] = []
        elif current is not None and line.startswith("- ") and line[2:].strip():
            sections[current].append(line)
        else:
            raise ValueError("Expected a ### category or a non-empty single-line bullet")
    if not sections or any(not entries for entries in sections.values()):
        raise ValueError("Fragments must contain non-empty categories")
    return sections


def read_fragments(directory: Path) -> dict[Path, dict[str, list[str]]]:
    """Validate every fragment before any release files are changed."""
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Expected a fragment directory: {directory}")
    fragments = {}
    for path in sorted(directory.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix != ".md":
            raise ValueError(f"Expected a regular Markdown fragment: {path}")
        if path.name == "README.md":
            continue
        try:
            fragments[path] = parse_fragment(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    return fragments


def merge_fragments(text: str, fragments: dict[Path, dict[str, list[str]]]) -> str:
    if not fragments:
        return text
    # Validate the changelog structure before locating its pending notes.
    headings = list(re.finditer(r"^## \[([^\]\n]+)\][^\n]*$", text, re.MULTILINE))
    if not headings or headings[0].group(1) != "Unreleased":
        raise ValueError("The first release section must be ## [Unreleased]")
    start = headings[0].end()
    end = headings[1].start() if len(headings) > 1 else len(text)
    notes = text[start:end].strip()
    sections = parse_fragment(notes) if notes else {}
    for fragment in fragments.values():
        for category, entries in fragment.items():
            sections.setdefault(category, []).extend(entries)
    merged = "\n\n".join(
        f"### {category}\n\n" + "\n".join(sections[category])
        for category in SECTIONS
        if category in sections
    )
    return text[:start] + "\n\n" + merged + "\n\n" + text[end:]


def release_changelog(changelog: Path, directory: Path, version: str, date: str) -> None:
    fragments = read_fragments(directory)
    updated = promote_changelog(
        merge_fragments(changelog.read_text(encoding="utf-8"), fragments), version, date
    )
    # Replace the changelog only after all parsing and release validation succeeds.
    temporary = changelog.with_name(changelog.name + ".tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(changelog)
    for path in fragments:
        path.unlink()


def promote_changelog(text: str, version: str, release_date: str) -> str:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a semantic version such as 1.2.3")
    datetime.strptime(release_date, "%Y-%m-%d")
    headings = list(re.finditer(r"^## \[([^\]\n]+)\][^\n]*$", text, re.MULTILINE))
    if not headings or headings[0].group(1) != "Unreleased":
        raise ValueError("The first release section must be ## [Unreleased]")
    if sum(h.group(1) == "Unreleased" for h in headings) != 1:
        raise ValueError("Expected exactly one Unreleased section")
    if any(h.group(1).removeprefix("v") == version for h in headings):
        raise ValueError(f"Release {version} already exists")

    start = headings[0]
    end = headings[1].start() if len(headings) > 1 else len(text)
    notes = text[start.end() : end].strip()
    if not notes:
        notes = "No user-facing changes."
    return (
        text[: start.start()]
        + f"## [Unreleased]\n\n## [{version}] - {release_date}\n\n{notes}\n\n"
        + text[end:]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?")
    parser.add_argument(
        "--validate", action="store_true", help="Validate fragments without writing"
    )
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument("--fragments", type=Path, default=Path("changelog.d"))
    args = parser.parse_args()
    if not args.validate and not args.version:
        parser.error("A version is required unless --validate is used")
    try:
        if args.validate:
            read_fragments(args.fragments)
        else:
            release_changelog(
                args.changelog,
                args.fragments,
                args.version,
                datetime.now(timezone.utc).date().isoformat(),
            )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
