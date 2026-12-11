#!/usr/bin/env python3
"""Add a <space/> element where a setuma parashah ends.

When the preceding parashah in the same folio is setuma, the script inserts
one horizontal space immediately before the milestone of the next parashah,
of any type. If the next parashah starts mid-line, the space is mid-line. If
it starts a new line or a new column, the space is at the start of that line,
before the milestone.

No space follows a petuchah parashah. No space precedes the first parashah
milestone in a folio, because each folio begins with a parashah milestone.
A repeated milestone for the same parashah gets no space.

The space id uses the column and line of its <lb>: f006B-sp-1-18. A second
space on the same line gets the suffix -2, then -3, and so on. @corresp
points to the preceding parashah milestone.

The edition files hold one element per line, so the script works on lines
of text and leaves the rest of each file as is. It does not touch the
revisionDesc; use the update-revisiondesc skill for that.

Usage:
    python3 scripts/add-setuma-spaces.py --dry-run
    python3 scripts/add-setuma-spaces.py
    python3 scripts/add-setuma-spaces.py 006B
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITION = ROOT / "edition"

TAG = re.compile(r"^\s*<(/?)([a-zA-Z]+)")
FOLIO = re.compile(r"^\d{3}[AB]$")
PARASHAH_SUBTYPE = re.compile(r'unit="parashah"\s+subtype="(setuma|petuchah)"')
ID_ATTR = re.compile(r'xml:id="([^"]+)"')
LB_ID = re.compile(r"^(f\d{3}[AB])-lb-(\d+)-(\d+)$")
SPACE_ID = re.compile(r"<space\b[^>]*xml:id=\"([^\"]+)\"")


def kind(line: str) -> str:
    m = TAG.match(line)
    if not m:
        return ""
    return m.group(1) + m.group(2)


def verse_key(xml_id: str) -> str:
    return xml_id.split("-p-", 1)[1] if "-p-" in xml_id else xml_id


def fix(
    lines: list[str],
) -> tuple[list[str], list[str]]:
    """Return the new lines and the xml:id of each added <space/>."""
    used_ids = {m.group(1) for line in lines for m in SPACE_ID.finditer(line)}
    # (verse key, subtype, xml:id) of the preceding parashah in this folio
    prev: tuple[str, str, str] | None = None
    # "f006B-sp-1-18" base for the current line, from its <lb> xml:id
    sp_base: str | None = None
    out: list[str] = []
    added: list[str] = []

    for line in lines:
        kd = kind(line)
        if kd == "lb":
            m = ID_ATTR.search(line)
            lb = LB_ID.match(m.group(1)) if m else None
            if lb:
                sp_base = f"{lb.group(1)}-sp-{lb.group(2)}-{lb.group(3)}"
            out.append(line)
            continue

        subtype = None
        xml_id = None
        if kd == "milestone" and 'unit="parashah"' in line:
            sm = PARASHAH_SUBTYPE.search(line)
            im = ID_ATTR.search(line)
            if sm and im:
                subtype, xml_id = sm.group(1), im.group(1)

        if subtype is None or xml_id is None:
            out.append(line)
            continue

        key = verse_key(xml_id)
        is_repeat = prev is not None and prev[0] == key
        already = (
            (
                bool(out)
                and kind(out[-1]) == "space"
                and f'corresp="#{prev[2]}"' in out[-1]
            )
            if prev
            else False
        )
        if prev is not None and prev[1] == "setuma" and not is_repeat and not already:
            if sp_base is None:
                raise ValueError(f"parashah milestone {xml_id} has no preceding <lb>")
            sp_id = sp_base
            suffix = 1
            while sp_id in used_ids:
                suffix += 1
                sp_id = f"{sp_base}-{suffix}"
            used_ids.add(sp_id)
            indent = line[: len(line) - len(line.lstrip())]
            out.append(
                f'{indent}<space xml:id="{sp_id}" corresp="#{prev[2]}"'
                f' dim="horizontal"/>\n'
            )
            added.append(sp_id)

        if not is_repeat:
            prev = (key, subtype, xml_id)
        out.append(line)

    return out, added


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folios", nargs="*", help="folio sides (e.g. 006B); default all")
    ap.add_argument("-n", "--dry-run", action="store_true", help="report, do not write")
    args = ap.parse_args()

    if args.folios:
        bad = [f for f in args.folios if not FOLIO.match(f)]
        if bad:
            ap.error(f"not a folio side: {', '.join(bad)}")
        paths = [EDITION / f"{f}.xml" for f in args.folios]
        missing = [p.name for p in paths if not p.exists()]
        if missing:
            ap.error(f"no such folio file(s): {', '.join(missing)}")
    else:
        paths = sorted(p for p in EDITION.glob("*.xml") if FOLIO.match(p.stem))

    files = total = 0
    for path in paths:
        text = path.read_text(encoding="utf-8")
        try:
            lines, added = fix(text.splitlines(keepends=True))
        except ValueError as exc:
            print(f"{path.name}: {exc}", file=sys.stderr)
            return 1
        if not added:
            continue
        new_text = "".join(lines)
        ET.fromstring(new_text)
        files += 1
        total += len(added)
        print(f"{path.stem}: {', '.join(added)}")
        if not args.dry_run:
            path.write_text(new_text, encoding="utf-8")

    verb = "would add" if args.dry_run else "added"
    print(f"{verb} {total} space(s) in {files} file(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
