"""Tests for the update-uxlc skill scripts."""

from __future__ import annotations

import importlib.util
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1] / ".agents" / "skills" / "update-uxlc" / "scripts"

# Dynamically import update_folios
spec_folios = importlib.util.spec_from_file_location(
    "update_folios", SKILL_DIR / "update_folios.py"
)
update_folios = importlib.util.module_from_spec(spec_folios)
sys.modules["update_folios"] = update_folios
spec_folios.loader.exec_module(update_folios)

# Dynamically import update_mirror
spec_mirror = importlib.util.spec_from_file_location(
    "update_mirror", SKILL_DIR / "update_mirror.py"
)
update_mirror = importlib.util.module_from_spec(spec_mirror)
sys.modules["update_mirror"] = update_mirror
spec_mirror.loader.exec_module(update_mirror)


def test_split_trailing_punct() -> None:
    # No punctuation
    base, marks = update_folios.split_trailing_punct("בְּרֵאשִׁ֖ית")
    assert base == "בְּרֵאשִׁ֖ית"
    assert marks == []

    # Sof-pasuq
    base, marks = update_folios.split_trailing_punct("הָאָֽרֶץ׃")
    assert base == "הָאָֽרֶץ"
    assert marks == [("׃", "sof-pasuq")]

    # Paseq
    base, marks = update_folios.split_trailing_punct("שָׁמַיִם ׀")
    assert base == "שָׁמַיִם"
    assert marks == [("׀", "paseq")]


def test_extract_uxlc_word_special_letters() -> None:
    # Large letter in middle
    el = ET.fromstring('<w>גָּח֜<s t="large">וֹ</s><x>5</x>ן</w>')
    full_text, base, base_xml, marks = update_folios.extract_uxlc_word(el)
    assert full_text == "גָּח֜וֹן"
    assert base == "גָּח֜וֹן"
    assert base_xml == 'גָּח֜<c rend="large">וֹ</c>ן'
    assert marks == []

    # Large letter with trailing sof-pasuq inside <s>
    el2 = ET.fromstring('<w>אֶחָֽ<s t="large">ד׃</s><x>5</x></w>')
    full_text, base, base_xml, marks = update_folios.extract_uxlc_word(el2)
    assert full_text == "אֶחָֽד׃"
    assert base == "אֶחָֽד"
    assert base_xml == 'אֶחָֽ<c rend="large">ד</c>'
    assert marks == [("׃", "sof-pasuq")]

    # Small and suspended (superscript) letters
    el3 = ET.fromstring('<w>אֹ֖רֶ<s t="small">ן</s><x>6</x></w>')
    _, _, base_xml3, _ = update_folios.extract_uxlc_word(el3)
    assert base_xml3 == 'אֹ֖רֶ<c rend="small">ן</c>'

    el4 = ET.fromstring('<w>מְ<s t="suspended">נַ</s><x>7</x>שֶּׁ֜ה</w>')
    _, _, base_xml4, _ = update_folios.extract_uxlc_word(el4)
    assert base_xml4 == 'מְ<c rend="superscript">נַ</c>שֶּׁ֜ה'


def test_update_folio_xml_words_and_stamp() -> None:
    sample_tei = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <respStmt xml:id="source-uxlc">
          <resp>Base biblical text from the Unicode/XML Leningrad Codex (UXLC) (version UXLC 2.5, build 27.6, 1 Apr 2026) <ptr target="https://www.tanach.us//Books/TEIHeaders/TanachHeader.TEI.html"/></resp>
          <persName>Christopher V. Kimball</persName>
        </respStmt>
      </titleStmt>
    </fileDesc>
  </teiHeader>
  <text>
    <body>
      <ab>
        <w xml:id="f001B-w-1">בְּרֵאשִׁ֖ית</w>
        <w xml:id="f001B-w-2">בָּרָ֣א</w>
        <pc type="sof-pasuq" xml:id="f001B-pc-2">׃</pc>
      </ab>
    </body>
  </text>
</TEI>"""

    # Atom map with atom 1 changed, atom 2 unchanged
    atom_map = {
        1: {
            "text": "בְּרֵאשִׁ֔ית",
            "base": "בְּרֵאשִׁ֔ית",
            "base_xml": "בְּרֵאשִׁ֔ית",
            "marks": [],
            "inverted_nun": False,
        },
        2: {
            "text": "בָּרָ֣א׃",
            "base": "בָּרָ֣א",
            "base_xml": "בָּרָ֣א",
            "marks": [("׃", "sof-pasuq")],
            "inverted_nun": False,
        },
    }

    new_stamp = "version UXLC 2.6, build 28.1, 18 Oct 2026"
    updated, w_changes, pc_changes = update_folios.update_folio_xml(
        sample_tei, "001B", atom_map, new_stamp=new_stamp
    )

    # Validate well-formedness
    root = ET.fromstring(updated.encode("utf-8"))
    assert root is not None

    # Check word updates
    assert len(w_changes) == 1
    assert w_changes[0] == (1, "בְּרֵאשִׁ֖ית", "בְּרֵאשִׁ֔ית")
    assert '<w xml:id="f001B-w-1">בְּרֵאשִׁ֔ית</w>' in updated
    assert '<w xml:id="f001B-w-2">בָּרָ֣א</w>' in updated

    # Check stamp update
    assert "(version UXLC 2.6, build 28.1, 18 Oct 2026)" in updated
    assert len(pc_changes) == 0


def test_update_folio_xml_punctuation() -> None:
    sample_tei = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <text>
    <body>
      <ab>
        <w xml:id="f001B-w-10">מֶלֶךְ</w>
        <pc type="sof-pasuq" xml:id="f001B-pc-10">׃</pc>
      </ab>
    </body>
  </text>
</TEI>"""

    # In new UXLC, atom 10 has paseq instead of sof-pasuq
    atom_map = {
        10: {
            "text": "מֶלֶךְ ׀",
            "base": "מֶלֶךְ",
            "base_xml": "מֶלֶךְ",
            "marks": [("׀", "paseq")],
            "inverted_nun": False,
        }
    }

    updated, w_changes, pc_changes = update_folios.update_folio_xml(
        sample_tei, "001B", atom_map
    )

    assert len(w_changes) == 0
    assert len(pc_changes) == 1
    assert pc_changes[0] == (10, "sof-pasuq:׃", "paseq:׀")
    assert '<pc type="paseq" xml:id="f001B-pc-10">׀</pc>' in updated


def test_milestones_spaces_and_preservation(tmp_path: Path) -> None:
    edition_dir = tmp_path / "edition"
    edition_dir.mkdir()

    f1 = edition_dir / "001B.xml"
    f1.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <text>
    <body>
      <div type="edition">
        <pb xml:id="f001B-pb-001B" n="001B"/>
        <ab>
        <cb xml:id="f001B-cb-1" n="1"/>
          <lb xml:id="f001B-lb-1-1" n="1"/>
            <milestone unit="verse" n="Genesis-1-1" xml:id="f001B-v-Genesis-1-1" facs="#f001B-zone-Genesis-1-1"/>
            <unclear reason="illegible"><w xml:id="f001B-w-1">א</w></unclear>
            <pc type="sof-pasuq" xml:id="f001B-pc-1">׃</pc>
            <milestone unit="section" subtype="samekh" xml:id="f001B-s-1"/>
            <milestone unit="verse" n="Genesis-1-2" xml:id="f001B-v-Genesis-1-2" facs="#f001B-zone-Genesis-1-2"/>
            <damageSpan agent="tape" spanTo="#f001B-tape-end-1-1"/>
            <w xml:id="f001B-w-2">ב</w>
            <anchor xml:id="f001B-tape-end-1-1"/>
            <del xml:id="f001B-del-1-1" rend="erasure"><w>ג</w></del>
        </ab>
      </div>
    </body>
  </text>
</TEI>
""",
        encoding="utf-8",
    )

    f2 = edition_dir / "002A.xml"
    f2.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <text>
    <body>
      <div type="edition">
        <pb xml:id="f002A-pb-002A" n="002A"/>
        <ab>
        <cb xml:id="f002A-cb-1" n="1"/>
          <lb xml:id="f002A-lb-1-1" n="1"/>
            <metamark target="#f002A-p-Genesis-2-1" place="inline" rend="start">פ</metamark>
          <lb xml:id="f002A-lb-1-2" n="2"/>
            <milestone unit="verse" n="Genesis-1-2" xml:id="f002A-v-Genesis-1-2" facs="#f002A-zone-Genesis-1-2"/>
            <w xml:id="f002A-w-3">ד</w>
            <pc type="sof-pasuq" xml:id="f002A-pc-3">׃</pc>
            <milestone unit="section" subtype="samekh" xml:id="f002A-s-2"/>
          <lb xml:id="f002A-lb-1-3" n="3"/>
            <milestone unit="verse" n="Genesis-2-1" xml:id="f002A-v-Genesis-2-1" facs="#f002A-zone-Genesis-2-1"/>
            <w xml:id="f002A-w-4">ה</w>
        </ab>
      </div>
    </body>
  </text>
</TEI>
""",
        encoding="utf-8",
    )

    atom_map = {
        1: {
            "text": "א׃",
            "base": "א",
            "base_xml": "א",
            "marks": [("׃", "sof-pasuq")],
            "inverted_nun": False,
            "book": "Genesis",
            "chapter": 1,
            "verse": 1,
            "parashah_start": "setuma",
        },
        2: {
            "text": "ב",
            "base": "ב",
            "base_xml": "ב",
            "marks": [],
            "inverted_nun": False,
            "book": "Genesis",
            "chapter": 1,
            "verse": 2,
            "parashah_start": "setuma",
        },
        3: {
            "text": "ד׃",
            "base": "ד",
            "base_xml": "ד",
            "marks": [("׃", "sof-pasuq")],
            "inverted_nun": False,
            "book": "Genesis",
            "chapter": 1,
            "verse": 2,
            "parashah_start": None,
        },
        4: {
            "text": "ה",
            "base": "ה",
            "base_xml": "ה",
            "marks": [],
            "inverted_nun": False,
            "book": "Genesis",
            "chapter": 2,
            "verse": 1,
            "parashah_start": "petuchah",
        },
    }

    plans = update_folios.build_edition_plan([f1, f2], atom_map)

    out1, _, _ = update_folios.update_folio_xml(
        f1.read_text(encoding="utf-8"), "001B", atom_map, plan=plans["001B"]
    )
    out2, _, _ = update_folios.update_folio_xml(
        f2.read_text(encoding="utf-8"), "002A", atom_map, plan=plans["002A"]
    )

    # 001B: start milestones + mid-line setuma space + next on Genesis-1-2 + preserved elements
    assert (
        '<milestone unit="book" type="start" n="Genesis" xml:id="f001B-b-Genesis"/>'
        in out1
    )
    assert (
        '<milestone unit="chapter" type="start" n="1" edRef="#source-uxlc" xml:id="f001B-c-Genesis-1"/>'
        in out1
    )
    assert (
        '<milestone unit="parashah" type="start" subtype="setuma" xml:id="f001B-p-Genesis-1-1"/>'
        in out1
    )
    assert (
        '<space xml:id="f001B-sp-1-1" corresp="#f001B-p-Genesis-1-1" dim="horizontal"/>'
        in out1
    )
    assert 'next="002A.xml#f002A-v-Genesis-1-2"' in out1
    assert '<unclear reason="illegible"><w xml:id="f001B-w-1">א</w></unclear>' in out1
    assert '<damageSpan agent="tape" spanTo="#f001B-tape-end-1-1"/>' in out1
    assert '<anchor xml:id="f001B-tape-end-1-1"/>' in out1
    assert '<del xml:id="f001B-del-1-1" rend="erasure"><w>ג</w></del>' in out1

    # 002A: continuation milestones + cross-folio setuma space + metamark preserved
    assert (
        '<milestone unit="book" type="continuation" n="Genesis" sameAs="001B.xml#f001B-b-Genesis"/>'
        in out2
    )
    assert (
        '<milestone unit="chapter" type="continuation" n="1" edRef="#source-uxlc" sameAs="001B.xml#f001B-c-Genesis-1"/>'
        in out2
    )
    assert (
        '<milestone unit="parashah" type="continuation" subtype="setuma" sameAs="001B.xml#f001B-p-Genesis-1-2"/>'
        in out2
    )
    assert (
        '<milestone unit="verse" type="continuation" n="Genesis-1-2" xml:id="f002A-v-Genesis-1-2" prev="001B.xml#f001B-v-Genesis-1-2" facs="#f002A-zone-Genesis-1-2"/>'
        in out2
    )
    assert (
        '<metamark target="#f002A-p-Genesis-2-1" place="inline" rend="start">פ</metamark>'
        in out2
    )
    assert (
        '<space xml:id="f002A-sp-1-3" corresp="001B.xml#f001B-p-Genesis-1-2" dim="horizontal"/>'
        in out2
    )
    assert (
        '<milestone unit="chapter" type="start" n="2" edRef="#source-uxlc" xml:id="f002A-c-Genesis-2"/>'
        in out2
    )
    assert (
        '<milestone unit="parashah" type="start" subtype="petuchah" xml:id="f002A-p-Genesis-2-1"/>'
        in out2
    )

    # Idempotency check
    out1_again, _, _ = update_folios.update_folio_xml(
        out1, "001B", atom_map, plan=plans["001B"]
    )
    out2_again, _, _ = update_folios.update_folio_xml(
        out2, "002A", atom_map, plan=plans["002A"]
    )
    assert out1_again == out1
    assert out2_again == out2


def test_parse_uxlc_source_book_end_closes_parashah(tmp_path: Path) -> None:
    src = tmp_path / "uxlc"
    src.mkdir()
    header = (
        "<teiHeader><fileDesc><editionStmt><edition>"
        "<version>UXLC 2.5</version><date>1 Apr 2026</date><build>27.6</build>"
        "</edition></editionStmt></fileDesc></teiHeader>"
    )
    (src / "Genesis.xml").write_text(
        f"<TEI>{header}<text><body>"
        '<div><c n="1">'
        '<v n="1"><w>א</w><w>ב</w><samekh/></v>'
        '<v n="2"><w>ג</w><w>ד</w></v>'
        "</c></div></body></text></TEI>",
        encoding="utf-8",
    )
    (src / "Exodus.xml").write_text(
        f"<TEI>{header}<text><body>"
        '<div><c n="1"><v n="1"><w>ה</w><w>ו</w></v></c></div>'
        "</body></text></TEI>",
        encoding="utf-8",
    )
    (src / "Psalms.xml").write_text(
        f"<TEI>{header}<text><body>"
        '<div><c n="1"><v n="1"><w>ז</w><w>ח</w></v></c></div>'
        "</body></text></TEI>",
        encoding="utf-8",
    )

    atom_map, _ = update_folios.parse_uxlc_source(src)

    # Closed by an explicit samekh in the source.
    assert atom_map[1]["parashah_start"] == "setuma"
    assert atom_map[1]["book"] == "Genesis"
    # Last parashah of Genesis has no closing marker. Book end closes it
    # implicitly as petuchah.
    assert atom_map[3]["parashah_start"] == "petuchah"
    assert atom_map[3]["verse"] == 2
    # Exodus is one parashah with no markers at all. Same implicit close.
    assert atom_map[5]["parashah_start"] == "petuchah"
    assert atom_map[5]["book"] == "Exodus"
    assert atom_map[6]["parashah_start"] is None
    # Psalms has no parashah divisions and gets no implicit close.
    assert atom_map[7]["book"] == "Psalms"
    assert atom_map[7]["parashah_start"] is None


def test_update_readme_content() -> None:
    existing = """# UXLC mirror

Some intro text.
"""
    edition = {
        "version": "UXLC 2.6",
        "build": "28.1",
        "date": "18 Oct 2026",
    }
    updated = update_mirror.update_readme_content(
        existing,
        "Tanach-2.6.xml.zip",
        "abc123sha",
        edition,
    )

    assert "## UXLC 2.6 (build 28.1)" in updated
    assert "`Tanach-2.6.xml.zip`" in updated
    assert "`abc123sha`" in updated

    # Calling again should not duplicate
    again = update_mirror.update_readme_content(
        updated,
        "Tanach-2.6.xml.zip",
        "abc123sha",
        edition,
    )
    assert again == updated
