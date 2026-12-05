#!/usr/bin/env python3
"""Convert end-of-parashah section milestones to start-of-parashah milestones.

Replaces each:
    <milestone unit="section" subtype="pe|samekh" xml:id="..."/>
at the end of a parashah with:
    <milestone unit="parashah" subtype="petuchah|setuma" xml:id="f{folio}-p-{verse}"/>
at the beginning of that parashah. See issue #1177.

The script scans all folio files in edition/ to match each parashah's start
with its closing marker (which may fall on a later folio), then updates the
selected folios (or all folios if none are specified).

It does not touch the revisionDesc; use the update-revisiondesc skill for that.

Usage:
    python3 scripts/update-parashah-milestones.py --dry-run
    python3 scripts/update-parashah-milestones.py 001B
    python3 scripts/update-parashah-milestones.py
"""

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITION = ROOT / "edition"

FOLIO = re.compile(r"^\d{3}[AB]$")
TAG = re.compile(r"^\s*<(/?)([a-zA-Z]+)")
VERSE_N = re.compile(r'unit="verse"\s+n="([^"]+)"')
SECTION_SUBTYPE = re.compile(r'unit="section"\s+subtype="(pe|samekh)"')
PARASHAH_LINE = re.compile(r'unit="parashah"')

SUBTYPE_MAP = {
    "pe": "petuchah",
    "samekh": "setuma",
}

SKIP_KINDS = frozenset(
    {"lb", "cb", "pb", "ab", "/ab", "/div", "/body", "/text", "/TEI"}
)


@dataclass
class ParashahStart:
    folio: str
    line_idx: int
    verse_id: str
    subtype: str | None = None


def kind(line: str) -> str:
    m = TAG.match(line)
    if not m:
        return ""
    return m.group(1) + m.group(2)


def is_section(line: str) -> str | None:
    if kind(line) != "milestone":
        return None
    m = SECTION_SUBTYPE.search(line)
    return m.group(1) if m else None


def is_verse(line: str) -> str | None:
    if kind(line) != "milestone":
        return None
    m = VERSE_N.search(line)
    return m.group(1) if m else None


def scan_edition(
    paths: list[Path],
) -> tuple[dict[str, list[ParashahStart]], dict[str, list[int]]]:
    """Scan all folios and return parashah starts and section line indices per folio."""
    starts_by_folio: dict[str, list[ParashahStart]] = {p.stem: [] for p in paths}
    removals_by_folio: dict[str, list[int]] = {p.stem: [] for p in paths}
    seen_ids: set[str] = set()

    current_book: str | None = None
    current_verse: str | None = None
    open_starts: list[ParashahStart] = []
    waiting_for_start = True

    for path in paths:
        folio = path.stem
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        in_ab = False
        # If a parashah is already open from the previous folio, it also gets
        # a milestone at the start of this folio (like verse milestones).
        need_folio_start = bool(open_starts)

        for idx, line in enumerate(lines):
            k = kind(line)
            if k == "ab":
                in_ab = True
                continue
            if k == "/ab":
                in_ab = False
                continue
            if not in_ab:
                continue

            sec = is_section(line)
            if sec is not None:
                removals_by_folio[folio].append(idx)
                for ps in open_starts:
                    ps.subtype = SUBTYPE_MAP[sec]
                open_starts = []
                waiting_for_start = True
                need_folio_start = False
                continue

            if k in SKIP_KINDS:
                continue

            verse = is_verse(line)
            if verse is not None:
                book = verse.split("-", 1)[0]
                if current_book is not None and book != current_book:
                    # Previous book ended without an explicit section milestone;
                    # do not add a parashah milestone that was not there.
                    open_starts = []
                    waiting_for_start = True
                    need_folio_start = False
                current_book = book
                current_verse = verse

            if waiting_for_start or need_folio_start:
                vid = verse if verse is not None else current_verse
                if vid is None:
                    raise ValueError(
                        f"{path.name}:{idx + 1}: cannot determine verse for parashah start"
                    )
                xml_id = f"f{folio}-p-{vid}"
                if xml_id in seen_ids:
                    suffix = 2
                    while f"{xml_id}-{suffix}" in seen_ids:
                        suffix += 1
                    xml_id = f"{xml_id}-{suffix}"
                seen_ids.add(xml_id)

                ps = ParashahStart(folio=folio, line_idx=idx, verse_id=xml_id)
                starts_by_folio[folio].append(ps)
                open_starts.append(ps)
                waiting_for_start = False
                need_folio_start = False

    # Drop any unclosed trailing parashah at the end of the edition, and keep
    # only starts that were closed by an existing section milestone.
    for folio, starts in starts_by_folio.items():
        starts_by_folio[folio] = [s for s in starts if s.subtype is not None]

    return starts_by_folio, removals_by_folio


def update_folio(
    path: Path,
    starts: list[ParashahStart],
    removals: list[int],
) -> tuple[str, int, int]:
    """Return updated text, count of inserted parashiyot, and count of removed sections."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    insert_at = {s.line_idx: s for s in starts}
    remove_set = set(removals)

    new_lines: list[str] = []
    for idx, line in enumerate(lines):
        if idx in insert_at:
            s = insert_at[idx]
            assert s.subtype is not None
            indent = line[: len(line) - len(line.lstrip())]
            new_lines.append(
                f'{indent}<milestone unit="parashah" subtype="{s.subtype}" xml:id="{s.verse_id}"/>\n'
            )
        if idx in remove_set:
            continue
        new_lines.append(line)

    return "".join(new_lines), len(starts), len(removals)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folios", nargs="*", help="folio sides (e.g. 001B); default all")
    ap.add_argument("-n", "--dry-run", action="store_true", help="report, do not write")
    args = ap.parse_args()

    all_paths = sorted(p for p in EDITION.glob("*.xml") if FOLIO.match(p.stem))
    if not all_paths:
        print("No folio files found in edition/", file=sys.stderr)
        return 1

    if args.folios:
        bad = [f for f in args.folios if not FOLIO.match(f)]
        if bad:
            ap.error(f"not a folio side: {', '.join(bad)}")
        target_paths = [EDITION / f"{f}.xml" for f in args.folios]
    else:
        target_paths = all_paths

    starts_by_folio, removals_by_folio = scan_edition(all_paths)

    total_ins = 0
    total_rem = 0
    changed_files = 0
    for path in target_paths:
        folio = path.stem
        starts = starts_by_folio[folio]
        removals = removals_by_folio[folio]
        if not starts and not removals:
            continue
        new_text, ins, rem = update_folio(path, starts, removals)
        total_ins += ins
        total_rem += rem
        changed_files += 1
        if args.dry_run:
            print(f"{path.name}: +{ins} parashah, -{rem} section")
        else:
            path.write_text(new_text, encoding="utf-8")

    verb = "would update" if args.dry_run else "updated"
    print(
        f"{verb} {changed_files} file(s): +{total_ins} parashah, -{total_rem} section"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
