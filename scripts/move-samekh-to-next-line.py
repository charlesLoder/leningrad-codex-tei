#!/usr/bin/env python3
"""Move a samekh that ends a full line onto the next line when the open space falls there.

When a samekh milestone is the last element of a full line and the scribe left
no space there, the open space appears on the following line (after the first
word or two of the new section). This script moves the samekh milestone to the
start of that following line, immediately after its opening <lb>. The following
line can be line 1 of the next column. See issue #1074.

Detection uses Masoretica verse-zone widths per column where available (full
line >= 80% of column width, next line <= 72%), falling back to consonantal
character counts relative to the column median when zones are unavailable.

The edition files hold one element per line, so the script moves lines of
text and leaves the rest of each file as is. It does not touch the
revisionDesc; use the update-revisiondesc skill for that.

Usage:
    python3 scripts/move-samekh-to-next-line.py --dry-run
    python3 scripts/move-samekh-to-next-line.py
    python3 scripts/move-samekh-to-next-line.py 238A 240B
"""

import argparse
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITION = ROOT / "edition"

NS = {"tei": "http://www.tei-c.org/ns/1.0"}
TAG = re.compile(r"^\s*<(/?)([a-zA-Z]+)")
SAMEKH = 'unit="section" subtype="samekh"'
SECTION = 'unit="section"'
VERSE = 'unit="verse"'
SOF_PASUQ = "sof-pasuq"
FOLIO = re.compile(r"^\d{3}[AB]$")
COL_ATTR = re.compile(r'n="(\d+)"')
FACS_ATTR = re.compile(r'facs="#([^"]+)"')
ID_ATTR = re.compile(r'xml:id="([^"]+)"')
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"

FULL_LINE_MIN = 0.80
SHORT_NEXT_MAX = 0.72


def kind(line: str) -> str:
    m = TAG.match(line)
    if not m:
        return ""
    return m.group(1) + m.group(2)


def is_samekh(line: str) -> bool:
    return kind(line) == "milestone" and SAMEKH in line


def strip_cons(text: str) -> str:
    plain = re.sub(r"<[^>]+>", "", text)
    return "".join(c for c in plain if "\u05d0" <= c <= "\u05ea")


def build_metrics(
    text: str, lines: list[str]
) -> tuple[
    dict[int, str | None],
    dict[int, list[tuple[int, int]]],
    dict[str | None, int],
    dict[str | None, float],
]:
    """Compute per-line zone boxes, column widths, and column median consonant counts."""
    root = ET.fromstring(text)
    zones: dict[str, list[tuple[int, int]]] = {}
    for z in root.findall('.//tei:zone[@type="verse"]', NS):
        zid = z.attrib[XML_ID]
        zones[zid] = [
            (int(sz.attrib["ulx"]), int(sz.attrib["lrx"]))
            for sz in z.findall("tei:zone", NS)
        ]

    col: str | None = None
    cur_lb: int | None = None
    col_of_lb: dict[int, str | None] = {}
    lbs_data: list[tuple[int, list[tuple[str, str]]]] = []
    col_lens: dict[str | None, list[int]] = {}
    cur_len = 0
    in_line = False

    for i, line in enumerate(lines):
        kd = kind(line)
        if kd == "cb":
            m = COL_ATTR.search(line)
            if m:
                col = m.group(1)
        elif kd == "lb":
            if in_line and cur_len > 0:
                col_lens.setdefault(col, []).append(cur_len)
            cur_len = 0
            in_line = True
            cur_lb = i
            col_of_lb[cur_lb] = col
            lbs_data.append((cur_lb, []))
        elif kd == "/ab":
            if in_line and cur_len > 0:
                col_lens.setdefault(col, []).append(cur_len)
            in_line = False
            cur_lb = None
        else:
            if kd == "w" and in_line:
                cur_len += len(strip_cons(line))
            if cur_lb is not None:
                lbs_data[-1][1].append((kd, line))

    col_med = {c: statistics.median(v) for c, v in col_lens.items() if v}

    cur_v: str | None = None
    v_lbs: dict[str, list[int]] = {}
    for lb_i, elems in lbs_data:
        added_cur = False
        for kd, line in elems:
            if kd == "w":
                if not added_cur and cur_v is not None:
                    v_lbs.setdefault(cur_v, []).append(lb_i)
                    added_cur = True
            elif kd == "milestone" and VERSE in line:
                fm = FACS_ATTR.search(line)
                cur_v = fm.group(1) if fm else None
                if cur_v is not None:
                    v_lbs.setdefault(cur_v, []).append(lb_i)
                    added_cur = True
        if not added_cur and cur_v is not None and any(kd == "w" for kd, _ in elems):
            v_lbs.setdefault(cur_v, []).append(lb_i)

    col_segs: dict[str | None, list[tuple[int, int]]] = {}
    lb_box: dict[int, list[tuple[int, int]]] = {}
    for zid, lbs in v_lbs.items():
        segs = zones.get(zid, [])
        if len(lbs) == len(segs):
            for lb_i, seg in zip(lbs, segs):
                col_segs.setdefault(col_of_lb[lb_i], []).append(seg)
                lb_box.setdefault(lb_i, []).append(seg)

    col_width: dict[str | None, int] = {}
    for c, segs in col_segs.items():
        if len(segs) < 5:
            continue
        ws = sorted(s[1] - s[0] for s in segs)
        col_width[c] = ws[int(len(ws) * 0.85)]

    return col_of_lb, lb_box, col_width, col_med


def fix(text: str, lines: list[str]) -> tuple[list[str], list[str]]:
    """Return the new lines and the xml:id of each moved samekh."""
    col_of_lb, lb_box, col_width, col_med = build_metrics(text, lines)
    moved: list[str] = []

    # Collect target moves using original line indices, then apply in reverse
    # order so precomputed lb indices remain valid throughout.
    moves: list[tuple[int, int, str]] = []
    i = 0
    while i < len(lines):
        if not is_samekh(lines[i]):
            i += 1
            continue
        # the samekh must follow text on its line, not sit on a blank line
        prev = i - 1
        while prev >= 0 and kind(lines[prev]) == "milestone":
            prev -= 1
        if prev < 0 or kind(lines[prev]) not in ("w", "pc"):
            i += 1
            continue
        # the samekh must be the last element of its line
        j = i + 1
        if j >= len(lines) or kind(lines[j]) not in ("lb", "cb"):
            i += 1
            continue
        # find the <lb> that opens the next line
        k = j + (1 if kind(lines[j]) == "cb" else 0)
        if k >= len(lines) or kind(lines[k]) != "lb":
            i += 1
            continue
        # find the <lb> that opens the current line
        p_idx = i - 1
        while p_idx >= 0 and kind(lines[p_idx]) != "lb":
            p_idx -= 1
        if p_idx < 0:
            i += 1
            continue
        # scan the next line up to its closing <lb>, <cb>, or </ab>
        end = k + 1
        has_sof = False
        has_sec = False
        l1_cons = 0
        has_word = False
        while end < len(lines) and kind(lines[end]) not in ("lb", "cb", "/ab"):
            nkd = kind(lines[end])
            if nkd == "pc" and SOF_PASUQ in lines[end]:
                has_sof = True
            elif nkd == "milestone" and SECTION in lines[end]:
                has_sec = True
            elif nkd == "w":
                has_word = True
                l1_cons += len(strip_cons(lines[end]))
            end += 1
        if end >= len(lines) or not has_word or has_sof or has_sec:
            i += 1
            continue

        c_l = col_of_lb.get(p_idx)
        c_n = col_of_lb.get(k)
        b_l = lb_box.get(p_idx)
        b_n = lb_box.get(k)
        if c_l in col_width and c_n in col_width and b_l and b_n:
            l_ratio = (max(s[1] for s in b_l) - min(s[0] for s in b_l)) / col_width[c_l]
            n_ratio = (max(s[1] for s in b_n) - min(s[0] for s in b_n)) / col_width[c_n]
            match = l_ratio >= FULL_LINE_MIN and n_ratio <= SHORT_NEXT_MAX
        else:
            l_cons = sum(
                len(strip_cons(lines[q]))
                for q in range(p_idx + 1, i)
                if kind(lines[q]) == "w"
            )
            mc = col_med.get(c_l, 16)
            mc1 = col_med.get(c_n, 16)
            match = l_cons >= FULL_LINE_MIN * mc and l1_cons <= SHORT_NEXT_MAX * mc1

        if match:
            m = ID_ATTR.search(lines[i])
            moves.append((i, k, m.group(1) if m else lines[i].strip()))
            i = end
        else:
            i += 1

    for src, target_lb, label in reversed(moves):
        samekh = lines.pop(src)
        lines.insert(target_lb, samekh)  # target_lb shifts down by one after the pop
        moved.append(label)

    moved.reverse()
    return lines, moved


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folios", nargs="*", help="folio sides (e.g. 238A); default all")
    ap.add_argument("-n", "--dry-run", action="store_true", help="report, do not write")
    args = ap.parse_args()

    if args.folios:
        bad = [f for f in args.folios if not FOLIO.match(f)]
        if bad:
            ap.error(f"not a folio side: {', '.join(bad)}")
        paths = [EDITION / f"{f}.xml" for f in args.folios]
    else:
        paths = sorted(p for p in EDITION.glob("*.xml") if FOLIO.match(p.stem))

    files = total = 0
    for path in paths:
        text = path.read_text(encoding="utf-8")
        lines, moved = fix(text, text.splitlines(keepends=True))
        if not moved:
            continue
        files += 1
        total += len(moved)
        print(f"{path.stem}: {', '.join(moved)}")
        if not args.dry_run:
            path.write_text("".join(lines), encoding="utf-8")

    verb = "would move" if args.dry_run else "moved"
    print(f"{verb} {total} samekh marker(s) in {files} file(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
