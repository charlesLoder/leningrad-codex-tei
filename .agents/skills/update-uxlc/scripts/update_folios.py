#!/usr/bin/env python3
"""Update word elements, milestones, parashah spaces, and UXLC stamps across TEI folio documents in edition/.

Walks through every folio page in edition/ in codex order, matches each <w>
element by atom number to the UXLC source, and:
- Updates <w> text (including <c rend="large|small|superscript"> elements) and
  trailing <pc> punctuation in place.
- Emits book, chapter, parashah, and verse milestones with type="start" and
  type="continuation" (with sameAs, prev/next, edRef, subtype, and facs).
- Inserts horizontal <space/> elements at setuma parashah breaks.
- Updates the UXLC version stamp in the source-uxlc respStmt header.
- Preserves columns (<cb>), lines (<lb>), <metamark>, <unclear>, erasures
  (<del rend="erasure">), <damageSpan>/<anchor>, and <facsimile> verse zones.

Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

EDITION_DIR = Path("edition")
DEFAULT_UXLC_DIR = Path("data/uxlc")
FOLIO_RE = re.compile(r"^\d{3}[AB]$")

SOF_PASUQ = "\u05c3"
PASEQ = "\u05c0"
NUN_HAFUKHA = "\u05c6"

PUNCT_TYPES = {
    SOF_PASUQ: "sof-pasuq",
    PASEQ: "paseq",
}

S_REND_MAP = {
    "large": "large",
    "small": "small",
    "suspended": "superscript",
}

CANONICAL_BOOK_ORDER = [
    "Genesis",
    "Exodus",
    "Leviticus",
    "Numbers",
    "Deuteronomy",
    "Joshua",
    "Judges",
    "Samuel_1",
    "Samuel_2",
    "Kings_1",
    "Kings_2",
    "Isaiah",
    "Jeremiah",
    "Ezekiel",
    "Hosea",
    "Joel",
    "Amos",
    "Obadiah",
    "Jonah",
    "Micah",
    "Nahum",
    "Habakkuk",
    "Zephaniah",
    "Haggai",
    "Zechariah",
    "Malachi",
    "Psalms",
    "Proverbs",
    "Job",
    "Song_of_Songs",
    "Ruth",
    "Lamentations",
    "Ecclesiastes",
    "Esther",
    "Daniel",
    "Ezra",
    "Nehemiah",
    "Chronicles_1",
    "Chronicles_2",
]

REVISION_OPEN_RE = re.compile(r"^([ \t]*)<revisionDesc>[ \t]*\n", re.MULTILINE)
FIRST_CHANGE_RE = re.compile(r"^([ \t]*)<change\b", re.MULTILINE)
RESP_STMT_RE = re.compile(
    r"^([ \t]*)<respStmt\b.*?</respStmt>[ \t]*\n", re.MULTILINE | re.DOTALL
)
W_ID_RE = re.compile(r'<w\s+xml:id="f(\d{3}[AB])-w-(\d+)">(.*?)</w>', re.DOTALL)
PC_RE = re.compile(
    r'<pc\s+type="([^"]+)"\s+xml:id="f(\d{3}[AB])-pc-(\d+)(?:-(\d+))?">([^<]*)</pc>'
)
LB_ID_RE = re.compile(r'<lb\s+xml:id="f\d{3}[AB]-lb-(\d+)-(\d+)"')
VERSE_MS_RE = re.compile(r'<milestone\b[^>]*unit="verse"[^>]*>')
VERSE_N_ATTR_RE = re.compile(r'\bn="([^"]+)"')
FACS_ATTR_RE = re.compile(r'\bfacs="([^"]+)"')
ZONE_ID_RE = re.compile(r'<zone\s+xml:id="(f\d{3}[AB]-zone-[^"]+)"\s+type="verse"')
TAG_RE = re.compile(r"^\s*<(/?)([a-zA-Z]+)")


def line_kind(line: str) -> str:
    m = TAG_RE.match(line)
    return (m.group(1) + m.group(2)) if m else ""


def git_config(key: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "config", key],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    val = proc.stdout.strip()
    return val if proc.returncode == 0 and val else None


def contributor_xml_id(name: str | None, email: str | None) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or email or "contributor").lower()).strip(
        "-"
    )
    return f"contrib-{base}" if base else "contrib-unknown"


def split_trailing_punct(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split trailing sof-pasuq / paseq off an atom string.

    Returns (base_text, [(char, punct_type), ...]) in document order.
    """
    marks: list[tuple[str, str]] = []
    cut = len(text)
    while cut > 0 and (text[cut - 1] in PUNCT_TYPES or text[cut - 1].isspace()):
        char = text[cut - 1]
        if char in PUNCT_TYPES:
            marks.append((char, PUNCT_TYPES[char]))
        cut -= 1
    marks.reverse()
    if not marks:
        return text, marks
    return text[:cut], marks


def _strip_trailing_chars_from_xml(xml_str: str, count: int) -> str:
    """Remove `count` trailing plain-text characters from `xml_str`, preserving tags."""
    if count <= 0:
        return xml_str
    tokens = re.split(r"(<[^>]+>)", xml_str)
    rem = count
    for i in range(len(tokens) - 1, -1, -1):
        tok = tokens[i]
        if not tok or tok.startswith("<"):
            continue
        if len(tok) <= rem:
            rem -= len(tok)
            tokens[i] = ""
        else:
            tokens[i] = tok[: len(tok) - rem]
            rem = 0
            break
    result = "".join(tokens)
    # Drop any empty <c ...></c> if its entire text was punctuation
    result = re.sub(r"<c\b[^>]*></c>", "", result)
    return result


def extract_uxlc_word(w_el: ET.Element) -> tuple[str, str, str, list[tuple[str, str]]]:
    """Extract (full_text, base_text, base_xml, marks) from a UXLC <w> or <k> element."""
    plain_parts: list[str] = [w_el.text or ""]
    xml_parts: list[str] = [escape(w_el.text or "")]

    for sub in w_el:
        stag = sub.tag.rsplit("}", 1)[-1]
        if stag == "x":
            tail = sub.tail or ""
            plain_parts.append(tail)
            xml_parts.append(escape(tail))
        elif stag == "s":
            rend = S_REND_MAP.get(sub.attrib.get("t", ""))
            stext = "".join(sub.itertext())
            plain_parts.append(stext)
            if rend:
                xml_parts.append(f'<c rend="{rend}">{escape(stext)}</c>')
            else:
                xml_parts.append(escape(stext))
            tail = sub.tail or ""
            plain_parts.append(tail)
            xml_parts.append(escape(tail))
        else:
            stext = "".join(sub.itertext())
            plain_parts.append(stext)
            xml_parts.append(escape(stext))
            tail = sub.tail or ""
            plain_parts.append(tail)
            xml_parts.append(escape(tail))

    full_text = "".join(plain_parts).strip()
    full_xml = "".join(xml_parts).strip()
    base, marks = split_trailing_punct(full_text)
    if marks:
        exp_text = base if base else full_text
        base_xml = (
            _strip_trailing_chars_from_xml(full_xml, len(full_text) - len(base))
            if base
            else full_xml
        )
    else:
        exp_text = full_text
        base_xml = full_xml
    return full_text, exp_text, base_xml, marks


def parse_edition_from_xml(xml_bytes: bytes) -> dict[str, str]:
    root = ET.fromstring(xml_bytes)
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "editionStmt":
            for child in el:
                if child.tag.rsplit("}", 1)[-1] == "edition":
                    fields = {}
                    for sub in child:
                        stag = sub.tag.rsplit("}", 1)[-1]
                        txt = (sub.text or "").strip()
                        if txt:
                            fields[stag] = txt
                    return fields
    return {}


def load_word_stream_from_json(path: Path) -> tuple[dict[int, dict], dict[str, str]]:
    """Load atom map and edition info from word_stream.json."""
    data = json.loads(path.read_text(encoding="utf-8"))
    edition = data.get("uxlc_edition") or {}
    atom_map: dict[int, dict] = {}
    for w in data.get("words", []):
        atom = w["atom"]
        text = w["text"]
        base, marks = split_trailing_punct(text)
        if w.get("inverted_nun"):
            marks.append((NUN_HAFUKHA, "inverted-nun"))
        exp_text = base if (base or not marks) else text
        atom_map[atom] = {
            "text": text,
            "base": exp_text,
            "base_xml": escape(exp_text),
            "marks": marks,
            "inverted_nun": bool(w.get("inverted_nun")),
            "book": w.get("book"),
            "chapter": w.get("chapter"),
            "verse": w.get("verse"),
            "parashah_start": None,
        }
    return atom_map, edition


def parse_uxlc_source(source_path: Path) -> tuple[dict[int, dict], dict[str, str]]:
    """Parse UXLC book XML files from a directory or zip archive into an atom map."""
    books_data: dict[str, bytes] = {}

    if source_path.is_file() and zipfile.is_zipfile(source_path):
        with zipfile.ZipFile(source_path, "r") as zf:
            for name in zf.namelist():
                base = Path(name).name
                if base.endswith(".xml") and ".DH." not in base:
                    stem = base[:-4]
                    books_data[stem] = zf.read(name)
    elif source_path.is_dir():
        for p in source_path.glob("*.xml"):
            if ".DH." not in p.name:
                books_data[p.stem] = p.read_bytes()
    else:
        msg = f"invalid UXLC source: {source_path}"
        raise ValueError(msg)

    # Inspect editionStmt
    edition_info: dict[str, str] = {}
    for stem in CANONICAL_BOOK_ORDER:
        if stem in books_data:
            edition_info = parse_edition_from_xml(books_data[stem])
            if edition_info:
                break

    atom_map: dict[int, dict] = {}
    atom = 0

    for stem in CANONICAL_BOOK_ORDER:
        if stem not in books_data:
            continue
        root = ET.fromstring(books_data[stem])
        open_parashah_atom: int | None = None
        waiting_for_parashah = True

        for c_el in root.iter():
            if c_el.tag.rsplit("}", 1)[-1] != "c":
                continue
            chapter = int(c_el.attrib["n"])
            for v_el in c_el:
                if v_el.tag.rsplit("}", 1)[-1] != "v":
                    continue
                verse = int(v_el.attrib["n"])
                in_verse = 0
                for child in v_el:
                    tag = child.tag.rsplit("}", 1)[-1]
                    if tag in ("pe", "samekh"):
                        if open_parashah_atom is not None:
                            subtype = "petuchah" if tag == "pe" else "setuma"
                            atom_map[open_parashah_atom]["parashah_start"] = subtype
                            open_parashah_atom = None
                        waiting_for_parashah = True
                        continue
                    if tag == "reversednun":
                        if in_verse and atom in atom_map:
                            atom_map[atom]["inverted_nun"] = True
                            atom_map[atom]["marks"].append(
                                (NUN_HAFUKHA, "inverted-nun")
                            )
                        continue
                    if tag not in ("w", "k"):
                        continue
                    in_verse += 1
                    atom += 1

                    full_text, exp_text, base_xml, marks = extract_uxlc_word(child)
                    atom_map[atom] = {
                        "text": full_text,
                        "base": exp_text,
                        "base_xml": base_xml,
                        "marks": marks,
                        "inverted_nun": False,
                        "book": stem,
                        "chapter": chapter,
                        "verse": verse,
                        "parashah_start": None,
                    }
                    if waiting_for_parashah:
                        open_parashah_atom = atom
                        waiting_for_parashah = False

        # A book end closes the last parashah as petuchah. UXLC has no
        # pe/samekh marker there; the next book begins implicitly open.
        # Psalms has no parashah divisions, so it gets no implicit close.
        if stem != "Psalms" and open_parashah_atom is not None:
            atom_map[open_parashah_atom]["parashah_start"] = "petuchah"
            open_parashah_atom = None

    return atom_map, edition_info


@dataclass
class FolioPlan:
    folio: str
    # atom_id -> list of XML lines (unindented) to emit right before that <w>
    before_atom: dict[int, list[str]]


def build_edition_plan(
    folio_paths: list[Path],
    atom_map: dict[int, dict],
) -> dict[str, FolioPlan]:
    """Scan all folios in codex order to compute milestones and setuma spaces."""
    # 1. Extract per-folio atom sequence and facs map
    folio_atoms: list[tuple[str, list[int], dict[str, str]]] = []
    for path in folio_paths:
        folio = path.stem
        content = path.read_text(encoding="utf-8")
        atoms = [int(m.group(2)) for m in W_ID_RE.finditer(content)]
        facs_map: dict[str, str] = {}
        for vm in VERSE_MS_RE.finditer(content):
            tag = vm.group(0)
            nm = VERSE_N_ATTR_RE.search(tag)
            fm = FACS_ATTR_RE.search(tag)
            if nm and fm:
                facs_map[nm.group(1)] = fm.group(1)
        for zm in ZONE_ID_RE.finditer(content):
            zid = zm.group(1)
            # f001B-zone-Genesis-1-1 -> Genesis-1-1
            vkey = zid.split("-zone-", 1)[1]
            facs_map.setdefault(vkey, f"#{zid}")
        folio_atoms.append((folio, atoms, facs_map))

    # 2. First pass across folios to determine verse continuations (for `next` links)
    verse_next: dict[tuple[str, str], str] = {}
    prev_folio_last_verse: tuple[str, str] | None = None
    for folio, atoms, _ in folio_atoms:
        if not atoms:
            continue
        first_info = atom_map.get(atoms[0])
        last_info = atom_map.get(atoms[-1])
        if first_info and first_info.get("book") is not None:
            first_v = (
                f"{first_info['book']}-{first_info['chapter']}-{first_info['verse']}"
            )
            if prev_folio_last_verse and prev_folio_last_verse[1] == first_v:
                prev_f = prev_folio_last_verse[0]
                verse_next[(prev_f, first_v)] = f"{folio}.xml#f{folio}-v-{first_v}"
        if last_info and last_info.get("book") is not None:
            last_v = f"{last_info['book']}-{last_info['chapter']}-{last_info['verse']}"
            prev_folio_last_verse = (folio, last_v)

    # 3. Second pass across folios to build exact milestones & parashah spaces
    plans: dict[str, FolioPlan] = {}
    cur_book: str | None = None
    cur_book_ref: str | None = None
    cur_chapter: tuple[str, int] | None = None
    cur_chapter_ref: str | None = None
    cur_parashah_subtype: str | None = None
    cur_parashah_ref: str | None = None
    cur_verse: str | None = None
    cur_verse_ref: str | None = None

    for folio, atoms, facs_map in folio_atoms:
        before_atom: dict[int, list[str]] = {}
        used_p_ids: set[str] = set()
        is_folio_start = True

        for atom in atoms:
            info = atom_map.get(atom)
            if not info or info.get("book") is None:
                is_folio_start = False
                continue

            book = info["book"]
            chapter = info["chapter"]
            verse_num = info["verse"]
            verse_key = f"{book}-{chapter}-{verse_num}"
            p_subtype = info.get("parashah_start")

            lines_to_emit: list[str] = []

            book_changed = book != cur_book
            chapter_changed = (book, chapter) != cur_chapter
            verse_changed = verse_key != cur_verse

            if book_changed:
                cur_parashah_subtype = None
                cur_parashah_ref = None
                b_id = f"f{folio}-b-{book}"
                lines_to_emit.append(
                    f'<milestone unit="book" type="start" n="{book}" xml:id="{b_id}"/>'
                )
                cur_book = book
                cur_book_ref = f"{folio}.xml#{b_id}"
            elif is_folio_start and cur_book_ref:
                lines_to_emit.append(
                    f'<milestone unit="book" type="continuation" n="{book}" sameAs="{cur_book_ref}"/>'
                )

            if chapter_changed:
                c_id = f"f{folio}-c-{book}-{chapter}"
                lines_to_emit.append(
                    f'<milestone unit="chapter" type="start" n="{chapter}" edRef="#source-uxlc" xml:id="{c_id}"/>'
                )
                cur_chapter = (book, chapter)
                cur_chapter_ref = f"{folio}.xml#{c_id}"
            elif is_folio_start and cur_chapter_ref:
                lines_to_emit.append(
                    f'<milestone unit="chapter" type="continuation" n="{chapter}" edRef="#source-uxlc" sameAs="{cur_chapter_ref}"/>'
                )

            if p_subtype is not None:
                if cur_parashah_subtype == "setuma" and cur_parashah_ref is not None:
                    # Placeholder resolved to f{folio}-sp-{col}-{line} during folio rewrite
                    corresp = (
                        f"#{cur_parashah_ref.split('#', 1)[1]}"
                        if cur_parashah_ref.startswith(f"{folio}.xml#")
                        else cur_parashah_ref
                    )
                    lines_to_emit.append(
                        f'__SETUMA_SPACE__ corresp="{corresp}" dim="horizontal"/>'
                    )
                p_base = f"f{folio}-p-{verse_key}"
                p_id = p_base
                suffix = 1
                while p_id in used_p_ids:
                    suffix += 1
                    p_id = f"{p_base}-{suffix}"
                used_p_ids.add(p_id)
                lines_to_emit.append(
                    f'<milestone unit="parashah" type="start" subtype="{p_subtype}" xml:id="{p_id}"/>'
                )
                cur_parashah_subtype = p_subtype
                cur_parashah_ref = f"{folio}.xml#{p_id}"
            elif is_folio_start and cur_parashah_subtype and cur_parashah_ref:
                lines_to_emit.append(
                    f'<milestone unit="parashah" type="continuation" subtype="{cur_parashah_subtype}" sameAs="{cur_parashah_ref}"/>'
                )

            if verse_changed or is_folio_start:
                v_id = f"f{folio}-v-{verse_key}"
                attrs = [
                    'unit="verse"',
                    f'type="{"continuation" if not verse_changed else "start"}"',
                    f'n="{verse_key}"',
                    f'xml:id="{v_id}"',
                ]
                if not verse_changed and cur_verse_ref:
                    attrs.append(f'prev="{cur_verse_ref}"')
                if (folio, verse_key) in verse_next:
                    attrs.append(f'next="{verse_next[(folio, verse_key)]}"')
                if verse_key in facs_map:
                    attrs.append(f'facs="{facs_map[verse_key]}"')
                lines_to_emit.append(f"<milestone {' '.join(attrs)}/>")
                cur_verse = verse_key
                cur_verse_ref = f"{folio}.xml#{v_id}"

            if lines_to_emit:
                before_atom[atom] = lines_to_emit
            is_folio_start = False

        plans[folio] = FolioPlan(folio=folio, before_atom=before_atom)

    return plans


def add_resp_stmt(
    text: str, xml_id: str, name: str, email: str | None, resp: str
) -> str:
    stmts = list(RESP_STMT_RE.finditer(text))
    if not stmts:
        msg = "no respStmt found; cannot add contributor"
        raise ValueError(msg)
    last = stmts[-1]
    indent = last.group(1)
    ref = f" ref={quoteattr('mailto:' + email)}" if email else ""
    block = (
        f'{indent}<respStmt xml:id="{xml_id}">\n'
        f"{indent}  <resp>{escape(resp)}</resp>\n"
        f"{indent}  <persName{ref}>{escape(name)}</persName>\n"
        f"{indent}</respStmt>\n"
    )
    return text[: last.end()] + block + text[last.end() :]


def add_change(text: str, when: str, xml_id: str, desc: str) -> str:
    opener = REVISION_OPEN_RE.search(text)
    if opener is None:
        msg = "no <revisionDesc> found"
        raise ValueError(msg)
    first = FIRST_CHANGE_RE.search(text, opener.end())
    indent = first.group(1) if first else opener.group(1) + "  "
    block = (
        f'{indent}<change when="{when}" who="#{xml_id}">\n'
        f"{indent}{escape(desc)}\n"
        f"{indent}</change>\n"
    )
    return text[: opener.end()] + block + text[opener.end() :]


def update_folio_xml(
    content: str,
    folio: str,
    atom_map: dict[int, dict],
    new_stamp: str | None = None,
    plan: FolioPlan | None = None,
) -> tuple[str, list[tuple[int, str, str]], list[tuple[int, str, str]]]:
    """Update word text, punctuation marks, milestones, spaces, and header stamp in folio XML.

    Returns:
        (updated_content, word_changes, pc_changes)
    """
    w_changes: list[tuple[int, str, str]] = []
    pc_changes: list[tuple[int, str, str]] = []

    # 1. Update milestones and setuma spaces inside <ab>...</ab> if a plan is provided
    if plan is not None:
        lines = content.splitlines(keepends=True)
        out_lines: list[str] = []
        in_ab = False
        sp_base: str | None = None
        used_sp_ids: set[str] = set()

        for line in lines:
            kd = line_kind(line)
            if kd == "ab":
                in_ab = True
                out_lines.append(line)
                continue
            if kd == "/ab":
                in_ab = False
                out_lines.append(line)
                continue
            if not in_ab:
                out_lines.append(line)
                continue

            if kd == "lb":
                lm = LB_ID_RE.search(line)
                if lm:
                    sp_base = f"f{folio}-sp-{lm.group(1)}-{lm.group(2)}"
                out_lines.append(line)
                continue

            if kd == "milestone":
                continue
            if kd == "space" and 'dim="horizontal"' in line:
                continue

            wm = W_ID_RE.search(line)
            if wm and wm.group(1) == folio:
                atom = int(wm.group(2))
                for item in plan.before_atom.get(atom, []):
                    indent = line[: len(line) - len(line.lstrip())]
                    if item.startswith("__SETUMA_SPACE__ "):
                        if sp_base is None:
                            msg = f"f{folio}: setuma space before atom {atom} has no preceding <lb>"
                            raise ValueError(msg)
                        sp_id = sp_base
                        suffix = 1
                        while sp_id in used_sp_ids:
                            suffix += 1
                            sp_id = f"{sp_base}-{suffix}"
                        used_sp_ids.add(sp_id)
                        rest = item[len("__SETUMA_SPACE__ ") :]
                        out_lines.append(f'{indent}<space xml:id="{sp_id}" {rest}\n')
                    else:
                        out_lines.append(f"{indent}{item}\n")

            out_lines.append(line)

        content = "".join(out_lines)

    # 2. Update <w> elements (including <c rend="...">)
    def repl_w(m: re.Match) -> str:
        full_tag = m.group(0)
        atom = int(m.group(2))
        cur_inner = m.group(3)
        if atom not in atom_map:
            return full_tag
        exp_inner = atom_map[atom].get("base_xml", escape(atom_map[atom]["base"]))
        if cur_inner != exp_inner:
            w_changes.append((atom, cur_inner, exp_inner))
            return f'<w xml:id="f{folio}-w-{atom}">{exp_inner}</w>'
        return full_tag

    w_pattern = re.compile(rf'<w\s+xml:id="f({folio})-w-(\d+)">(.*?)</w>', re.DOTALL)
    content = w_pattern.sub(repl_w, content)

    # 3. Update <pc> elements
    def repl_pc(m: re.Match) -> str:
        full_tag = m.group(0)
        cur_type = m.group(1)
        atom = int(m.group(2))
        idx_str = m.group(3)
        idx = int(idx_str) if idx_str else 1
        cur_char = m.group(4)
        if atom not in atom_map:
            return full_tag
        marks = atom_map[atom]["marks"]
        mark_idx = idx - 1
        if 0 <= mark_idx < len(marks):
            exp_char, exp_type = marks[mark_idx]
            if cur_char != exp_char or cur_type != exp_type:
                pc_id = (
                    f"f{folio}-pc-{atom}"
                    if not idx_str
                    else f"f{folio}-pc-{atom}-{idx}"
                )
                pc_changes.append(
                    (atom, f"{cur_type}:{cur_char}", f"{exp_type}:{exp_char}")
                )
                return f'<pc type="{exp_type}" xml:id="{pc_id}">{escape(exp_char)}</pc>'
        return full_tag

    pc_pattern = re.compile(
        rf'<pc\s+type="([^"]+)"\s+xml:id="f{folio}-pc-(\d+)(?:-(\d+))?">([^<]*)</pc>'
    )
    content = pc_pattern.sub(repl_pc, content)

    # 4. Update header UXLC version stamp
    if new_stamp:
        stamp_pattern = re.compile(
            r'(<respStmt xml:id="source-uxlc">\s*<resp>Base biblical text from the Unicode/XML Leningrad Codex \(UXLC\))\s*\([^)]*\)'
        )
        content = stamp_pattern.sub(rf"\1 ({new_stamp})", content)

    return content, w_changes, pc_changes


def resolve_folio_files(args_files: list[str], edition_dir: Path) -> list[Path]:
    if args_files:
        paths = []
        for a in args_files:
            if FOLIO_RE.match(a):
                paths.append(edition_dir / f"{a}.xml")
            else:
                paths.append(Path(a))
        return paths
    return sorted(p for p in edition_dir.glob("*.xml") if FOLIO_RE.match(p.stem))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "folios",
        nargs="*",
        help="specific folio IDs (e.g. 001B 002A) or XML paths",
    )
    parser.add_argument(
        "--stream",
        type=Path,
        help="path to word_stream.json (fallback if --uxlc and data/uxlc are absent)",
    )
    parser.add_argument(
        "--uxlc",
        type=Path,
        help=f"path to UXLC directory or zip file (default: {DEFAULT_UXLC_DIR} if exists)",
    )
    parser.add_argument(
        "--edition-dir",
        type=Path,
        default=EDITION_DIR,
        help=f"edition directory (default: {EDITION_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print planned updates without modifying files",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="print summary statistics of words and folios updated",
    )
    parser.add_argument(
        "--add-change",
        action="store_true",
        help="add a <change> to revisionDesc for modified folios",
    )
    parser.add_argument(
        "--desc",
        help="description for the new revisionDesc change",
    )
    parser.add_argument(
        "--when",
        help="date for revisionDesc change (default: today YYYY-MM-DD)",
    )
    parser.add_argument(
        "--name",
        help="contributor name for revisionDesc (default: git user.name)",
    )
    parser.add_argument(
        "--email",
        help="contributor email for revisionDesc (default: git user.email)",
    )
    args = parser.parse_args()

    # Determine word stream source (prefer UXLC directory/zip for full milestones + <c> support)
    uxlc_source = args.uxlc or (
        DEFAULT_UXLC_DIR if not args.stream and DEFAULT_UXLC_DIR.is_dir() else None
    )
    if uxlc_source:
        print(f"parsing UXLC books from {uxlc_source} ...")
        atom_map, edition = parse_uxlc_source(uxlc_source)
    else:
        stream_path = args.stream or Path("data/word_stream.json")
        if not stream_path.exists():
            print(
                f"error: UXLC source not found; pass --uxlc or --stream",
                file=sys.stderr,
            )
            return 1
        print(f"loading word stream from {stream_path} ...")
        atom_map, edition = load_word_stream_from_json(stream_path)

    ver = edition.get("version", "").strip()
    build = edition.get("build", "").strip()
    date = edition.get("date", "").strip()

    new_stamp = None
    if ver:
        clean_ver = re.sub(r"^UXLC\s*", "", ver)
        parts = [f"version UXLC {clean_ver}"]
        if build:
            parts.append(f"build {build}")
        if date:
            parts.append(date)
        new_stamp = ", ".join(parts)
        print(f"target UXLC stamp: ({new_stamp})")

    # Contributor info if --add-change
    change_desc = args.desc
    if args.add_change and not change_desc:
        change_desc = f"Update base text to {ver or 'latest UXLC'}"
        if build:
            change_desc += f" (build {build})"

    when = args.when or dt.datetime.now(dt.UTC).date().isoformat()
    contrib_name = args.name or git_config("user.name")
    contrib_email = args.email or git_config("user.email")
    xml_id = contributor_xml_id(contrib_name, contrib_email) if args.add_change else ""

    all_folio_files = sorted(
        p for p in args.edition_dir.glob("*.xml") if FOLIO_RE.match(p.stem)
    )
    folio_files = resolve_folio_files(args.folios, args.edition_dir)
    if not folio_files:
        print("error: no folio files found to process", file=sys.stderr)
        return 1

    plans: dict[str, FolioPlan] | None = None
    if uxlc_source and all_folio_files:
        plans = build_edition_plan(all_folio_files, atom_map)

    print(f"processing {len(folio_files)} folio documents ...")
    total_w_changes = 0
    total_pc_changes = 0
    modified_files = 0
    failed_files = 0

    for path in folio_files:
        if not path.exists():
            print(f"warning: file not found: {path}", file=sys.stderr)
            continue
        folio = path.stem
        try:
            content = path.read_text(encoding="utf-8")
            plan = plans.get(folio) if plans else None
            new_content, w_diffs, pc_diffs = update_folio_xml(
                content, folio, atom_map, new_stamp, plan=plan
            )
            file_changed = content != new_content

            if file_changed and args.add_change:
                if f'xml:id="{xml_id}"' not in new_content:
                    new_content = add_resp_stmt(
                        new_content,
                        xml_id,
                        contrib_name or contrib_email or "Contributor",
                        contrib_email,
                        "TEI revision",
                    )
                new_content = add_change(new_content, when, xml_id, change_desc)

            # Validate well-formedness before saving
            ET.fromstring(new_content.encode("utf-8"))

        except (OSError, ValueError, ET.ParseError) as e:
            print(f"error processing {path}: {e}", file=sys.stderr)
            failed_files += 1
            continue

        if file_changed:
            modified_files += 1
            total_w_changes += len(w_diffs)
            total_pc_changes += len(pc_diffs)

            if args.dry_run:
                print(
                    f"[DRY RUN] {folio}: {len(w_diffs)} words, {len(pc_diffs)} punct updated"
                )
                for atom, old, new in w_diffs[:3]:
                    print(f"   atom {atom}: {old!r} -> {new!r}")
                if len(w_diffs) > 3:
                    print(f"   ... and {len(w_diffs) - 3} more words")
            else:
                path.write_text(new_content, encoding="utf-8")
                print(f"updated {folio}: {len(w_diffs)} words, {len(pc_diffs)} punct")

    print("\nSummary:")
    print(f"  Folios scanned: {len(folio_files)}")
    print(f"  Folios modified: {modified_files}")
    print(f"  Word updates: {total_w_changes}")
    print(f"  Punctuation updates: {total_pc_changes}")
    if failed_files:
        print(f"  Errors: {failed_files}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
