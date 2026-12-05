#!/usr/bin/env python3
"""Locate blank column-boundary petuchah lines and encode their <metamark> glyphs.

In the Leningrad Codex, a blank initial or final line of a column with a
petuchah break is marked by one or two scribal פ (U+05E4) or inverted nun
׆ (U+05C6) characters. This script locates each blank column-initial or
column-final line in MARKERS that is immediately followed by a parashah
milestone and inserts the corresponding <metamark> elements on that blank line.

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
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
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


def parse_columns(
    path: Path,
) -> list[list[tuple[str, list[tuple[str, dict[str, str]]]]]]:
    """Return columns of (lb_id, [(tag, attrs), ...]) for one folio."""
    tree = ET.parse(path)
    ab = tree.find(".//tei:ab", NS)
    if ab is None:
        return []

    cols: list[list[tuple[str, list[tuple[str, dict[str, str]]]]]] = []
    cur_col: list[tuple[str, list[tuple[str, dict[str, str]]]]] = []
    cur_line: tuple[str, list[tuple[str, dict[str, str]]]] | None = None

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
            cur_line = (ch.attrib.get(XML_ID, ""), [])
        elif cur_line is not None:
            cur_line[1].append((tag, dict(ch.attrib)))

    if cur_line is not None:
        cur_col.append(cur_line)
    if cur_col:
        cols.append(cur_col)
    return cols


def find_blank_boundary_lines(
    paths: list[Path],
) -> dict[str, list[tuple[str, str]]]:
    """Return {folio: [(lb_id, target_ref), ...]} for blank boundary lines."""
    all_lines: list[tuple[str, int, int, str, list[tuple[str, dict[str, str]]]]] = []
    for path in paths:
        for col in parse_columns(path):
            for li, (lb_id, elems) in enumerate(col):
                all_lines.append((path.stem, li, len(col), lb_id, elems))

    found: dict[str, list[tuple[str, str]]] = {}
    for i, (folio, li, clen, lb_id, elems) in enumerate(all_lines):
        if folio not in MARKERS:
            continue
        if li not in (0, clen - 1):
            continue
        if any(t in ("w", "pc", "del", "unclear") for t, _ in elems):
            continue
        if i + 1 >= len(all_lines):
            continue
        next_folio, _, _, _, next_elems = all_lines[i + 1]
        if (
            next_elems
            and next_elems[0][0] == "milestone"
            and next_elems[0][1].get("unit") == "parashah"
        ):
            ms_id = next_elems[0][1].get(XML_ID, "")
            if ms_id:
                target = (
                    f"#{ms_id}" if next_folio == folio else f"{next_folio}.xml#{ms_id}"
                )
                found.setdefault(folio, []).append((lb_id, target))
    return found


def encode_folio(path: Path, hits: list[tuple[str, str]], dry_run: bool) -> int:
    """Insert <metamark> elements on blank column-boundary lines in one folio."""
    folio = path.stem
    glyph, rends = MARKERS[folio]
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    inserted = 0

    for lb_id, target in hits:
        lb_needle = f'xml:id="{lb_id}"'
        idx = next(
            (i for i, line in enumerate(lines) if "<lb" in line and lb_needle in line),
            None,
        )
        if idx is None:
            raise ValueError(f"Could not find line {lb_id} in {path}")
        # Skip if already encoded
        if (
            idx + 1 < len(lines)
            and "<metamark" in lines[idx + 1]
            and f'target="{target}"' in lines[idx + 1]
        ):
            continue
        lb_indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
        indent = lb_indent + "  "
        new_lines = [
            f'{indent}<metamark target="{target}" place="inline" rend="{rend}">{glyph}</metamark>\n'
            for rend in rends
        ]
        lines[idx + 1 : idx + 1] = new_lines
        inserted += len(new_lines)

    if inserted and not dry_run:
        updated = "".join(lines)
        ET.fromstring(updated)
        path.write_text(updated, encoding="utf-8")

    if inserted:
        print(f"{folio}: {hits} -> {glyph} {list(rends)}")
    return inserted


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", "--dry-run", action="store_true", help="report, do not write")
    args = ap.parse_args()

    paths = sorted(p for p in EDITION.glob("*.xml") if FOLIO.match(p.stem))
    by_folio = find_blank_boundary_lines(paths)

    missing = sorted(set(MARKERS) - set(by_folio))
    if missing:
        raise ValueError(f"Missing blank boundary lines for: {missing}")

    total_files = 0
    total_marks = 0
    for path in paths:
        hits = by_folio.get(path.stem)
        if not hits:
            continue
        count = encode_folio(path, hits, args.dry_run)
        if count:
            total_files += 1
            total_marks += count

    verb = "would insert" if args.dry_run else "inserted"
    print(
        f"{verb} {total_marks} metamark(s) in {total_files} file(s)",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
