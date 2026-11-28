#!/usr/bin/env python3
"""Locate blank column-boundary pe milestones and encode their <metamark> glyphs.

In the Leningrad Codex, a blank initial or final line of a column with a
petuchah milestone is marked by one or two scribal פ (U+05E4) or inverted nun
׆ (U+05C6) characters. This script locates every blank column-initial or
column-final section milestone in edition/ and inserts the corresponding
<metamark> elements after the milestone.

It does not touch revisionDesc; use the update-revisiondesc skill for that.

Usage:
    python3 scripts/encode-pe-metamarks.py --dry-run
    python3 scripts/encode-pe-metamarks.py
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITION = ROOT / "edition"
NS = {"tei": "http://www.tei-c.org/ns/1.0"}
FOLIO = re.compile(r"^\d{3}[AB]$")

# Per-folio encoding verified against manuscript images in data/images/:
# (char, rends) where char is 'פ' (U+05E4) or '׆' (U+05C6)
# and rends is a tuple of 'start', 'center', or 'end'.
MARKERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "044A": ("פ", ("start", "end")),
    "066A": ("פ", ("start",)),
    "067A": ("פ", ("start", "end")),
    "070B": ("פ", ("start", "end")),
    "085B": ("פ", ("start", "end")),
    "102A": ("פ", ("start",)),
    "136A": ("פ", ("center",)),
    "144B": ("פ", ("start",)),
    "151B": ("פ", ("center",)),
    "157B": ("פ", ("start", "end")),
    "178B": ("פ", ("center",)),
    "181B": ("פ", ("start", "end")),
    "198A": ("פ", ("center",)),
    "246A": ("׆", ("start", "end")),
    "255A": ("פ", ("center",)),
    "261A": ("׆", ("start", "end")),
    "267B": ("פ", ("start",)),
    "278B": ("פ", ("start", "end")),
    "282B": ("׆", ("start", "end")),
    "291B": ("פ", ("center",)),
    "305B": ("׆", ("start", "end")),
    "332A": ("פ", ("start", "end")),
    "353A": ("פ", ("center",)),
    "359A": ("פ", ("start", "end")),
    "410A": ("פ", ("start", "end")),
    "410B": ("פ", ("center",)),
    "411B": ("פ", ("center",)),
    "412A": ("פ", ("start", "end")),
}


def find_blank_boundary_milestones(path: Path) -> list[str]:
    """Return xml:ids of blank column-initial or column-final section milestones."""
    tree = ET.parse(path)
    ab = tree.find(".//tei:ab", NS)
    if ab is None:
        return []

    cols: list[list[list[tuple[str, dict[str, str]]]]] = []
    cur_col: list[list[tuple[str, dict[str, str]]]] = []
    cur_line: list[tuple[str, dict[str, str]]] | None = None

    for ch in ab:
        tag = ch.tag.split("}")[-1]
        if tag == "cb":
            if cur_line is not None:
                cur_col.append(cur_line)
                cur_line = None
            if cur_col:
                cols.append(cur_col)
                cur_col = []
        elif tag == "lb":
            if cur_line is not None:
                cur_col.append(cur_line)
            cur_line = []
        elif cur_line is not None:
            cur_line.append((tag, dict(ch.attrib)))

    if cur_line is not None:
        cur_col.append(cur_line)
    if cur_col:
        cols.append(cur_col)

    found: list[str] = []
    for col in cols:
        for li, elems in enumerate(col):
            if li not in (0, len(col) - 1):
                continue
            has_text = any(t in ("w", "pc", "del", "unclear") for t, _ in elems)
            if has_text:
                continue
            for tag, attr in elems:
                if tag == "milestone" and attr.get("unit") == "section":
                    xml_id = attr.get("{http://www.w3.org/XML/1998/namespace}id", "")
                    if xml_id:
                        found.append(xml_id)
    return found


def encode_folio(path: Path, dry_run: bool) -> int:
    """Insert <metamark> elements for blank column-boundary milestones in one folio."""
    milestone_ids = find_blank_boundary_milestones(path)
    if not milestone_ids:
        return 0

    folio = path.stem
    if folio not in MARKERS:
        raise ValueError(
            f"Unmapped blank column-boundary milestone in {folio}: {milestone_ids}"
        )

    glyph, rends = MARKERS[folio]
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    inserted = 0

    for ms_id in milestone_ids:
        marker_needle = f'xml:id="{ms_id}"'
        idx = next(
            (
                i
                for i, line in enumerate(lines)
                if "<milestone" in line and marker_needle in line
            ),
            None,
        )
        if idx is None:
            raise ValueError(f"Could not find milestone {ms_id} in {path}")
        # Skip if already encoded
        if (
            idx + 1 < len(lines)
            and "<metamark" in lines[idx + 1]
            and f'target="#{ms_id}"' in lines[idx + 1]
        ):
            continue
        indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
        new_lines = [
            f'{indent}<metamark target="#{ms_id}" place="inline" rend="{rend}">{glyph}</metamark>\n'
            for rend in rends
        ]
        lines[idx + 1 : idx + 1] = new_lines
        inserted += len(new_lines)

    if inserted and not dry_run:
        updated = "".join(lines)
        ET.fromstring(updated)
        path.write_text(updated, encoding="utf-8")

    if inserted:
        print(f"{folio}: {milestone_ids} -> {glyph} {list(rends)}")
    return inserted


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", "--dry-run", action="store_true", help="report, do not write")
    args = ap.parse_args()

    paths = sorted(p for p in EDITION.glob("*.xml") if FOLIO.match(p.stem))
    total_files = 0
    total_marks = 0
    for path in paths:
        count = encode_folio(path, args.dry_run)
        if count:
            total_files += 1
            total_marks += count

    verb = "would insert" if args.dry_run else "inserted"
    print(f"{verb} {total_marks} metamark(s) in {total_files} file(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
