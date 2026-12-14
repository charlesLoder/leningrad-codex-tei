# Contributing

Because this project is not affiliated with any institution or organization, it relies on community involvement.

With the completion of v1.0.0, using AI to align folios is no longer the most important way to contribute.

Open issues can be found at: https://github.com/charlesLoder/leningrad-codex-tei/issues

## Prereqs

Prerequisites:

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/)

The `gh` cli is not required but is extremely helpful and recommended, especially for agentic work.

## Getting Started

After you clone the project, an agent (e.g. Claude Code) can do the setup with you.
Open the agent in the project root and run the `/getting-started` skill.
The steps below do the same work by hand.

### Installation

Clone the project:

```bash
git clone https://github.com/charlesLoder/leningrad-codex-tei
cd leningrad-codex-tei
```

From the project root:

```bash
uv sync
```

This will create the virtual environment in `.venv/`

The `leningrad` command-line tool becomes available via `uv run`:

```bash
uv run leningrad --help
```

For setting up the site, see the [README there](site/README.md).

### Windows

Git checks out symlinks as plain text files unless symlink support is enabled.
On Windows without symlink support, `.claude/skills` is a plain text file, so Claude Code does not find the repo skills.

The simplest fix is to use `.agents/skills/` directly. Delete the `.claude/skills` file, then copy the folder:

```powershell
Remove-Item .claude\skills
Copy-Item -Recurse .agents\skills .claude\skills
```

Do not commit this change. If you edit a skill, edit it in `.agents/skills/`.

Alternatively, enable Developer Mode (or run as administrator), then clone with symlinks turned on:

```bash
git clone -c core.symlinks=true https://github.com/charlesLoder/leningrad-codex-tei
```

For an existing clone, run `git config core.symlinks true`, delete the `.claude/skills` file, and then run `git checkout -- .claude/skills`.

## How the XML is structured

### The index: `edition/index.xml`

The index lists every folio side in codex order, one `<entry>` per side.
Each entry gives the side (`@folio`, e.g. `001B`), its file (`@href`), and a
title with the first and last verse reference on the side. When a verse crosses
a side boundary, it is the last reference of one entry and the first of the next.

### One folio side per file

Each of the 920 folio sides is its own TEI file, `FxxxA.xml` (recto) or
`FxxxB.xml` (verso). Each file has three parts:

- `teiHeader`: title, sources and credits, and the `revisionDesc` audit trail.
- `facsimile`: one `surface` for the page photograph, with the verse zones
  described below.
- `text`: the transcription in `div[@type="edition"]`, under one `pb` and one
  `ab`. Inside it, `cb` marks a column, `lb` a line, `w` a word, and `pc`
  punctuation (sof pasuq, paseq, inverted nun).

### Milestones: book, chapter, parashah, verse

Empty `<milestone>` elements sit in the text stream at the point where a unit
begins. Four units are marked, largest first — `book`, `chapter`, `parashah`,
`verse` — so where several begin together they appear in that order:

```xml
<milestone unit="book" type="start" n="Genesis" xml:id="f001B-b-Genesis"/>
<milestone unit="chapter" type="start" n="1" edRef="#source-uxlc" xml:id="f001B-c-Genesis-1"/>
<milestone unit="parashah" type="start" subtype="petuchah" xml:id="f001B-p-Genesis-1-1"/>
<milestone unit="verse" type="start" n="Genesis-1-1" xml:id="f001B-v-Genesis-1-1" facs="#f001B-zone-Genesis-1-1"/>
```

`@n` carries the book name (`Genesis`, `Kings_1`), the chapter number, or the
verse reference `Book-chapter-verse`. A parashah milestone has no `@n`; it
carries `@subtype` instead (below), and its `xml:id` ends with the reference of
its first verse.

`@type` is `start` where the unit begins, and carries the `xml:id` that other
files link to. A folio side rarely begins at a unit boundary, so each file
opens by restating the units already in progress as
`@type="continuation"`. A book, chapter, or parashah continuation copies the
values of its start milestone — `@n` and `@subtype` — and links back with
`@sameAs`, e.g. `sameAs="001B.xml#f001B-b-Genesis"`. It has no `xml:id` of its
own. A verse continuation is the exception: the verse has words on this side,
so it gets its own `xml:id` here and `@prev` pointing at the same verse's
milestone on the previous side, plus a `@facs` link when this side has a zone
for it. The matching `start` milestone on that previous side carries `@next` pointing
forward to the continuation.

A parashah `@subtype` is the kind of break that closes the parashah:
`petuchah` (open) or `setuma` (closed). At a setuma break, an empty
`<space dim="horizontal"/>` stands before the first word of the next parashah,
with `@corresp` pointing at the closing parashah milestone. Psalms has no
parashah milestones, and the end of a book closes its last parashah implicitly
as petuchah.

### Verse zones

Under `facsimile/surface`, a `<zone type="verse">` gives where a verse sits in
the page photograph, in Archive.org image pixels. There is one zone per verse
per side, with one child `<zone>` per line segment the verse touches on that
side, in reading order:

```xml
<zone xml:id="f001B-zone-Genesis-1-1" type="verse" cert="0.999" resp="#source-masoretica">
  <zone xml:id="f001B-zone-Genesis-1-1-s1" ulx="2819" uly="1351" lrx="3514" lry="1507"/>
  <zone xml:id="f001B-zone-Genesis-1-1-s2" ulx="2823" uly="1463" lrx="3518" lry="1602"/>
</zone>
```

`@cert` is the Masoretica recognition score. The coordinates are
upper-left/lower-right corners in the Archive.org IIIF image named by the
Archive.org `graphic` on the surface. A verse milestone's `@facs` points at its
zone; a verse with no `@facs` has no zone on that side. The zones come from
the Masoretica handwritten text recognition (see the header credits) and are
added to a committed file by `scripts/zones.py` as a hand edit, not by the
pipeline:

```bash
uv run python scripts/zones.py add --folio 001B
```

## Editing committed folio files

The files in `/edition` are the source of truth, not the pipeline.
Hand edits (by a person or an agent) are made directly to those files.

Record each hand edit in the folio's `revisionDesc`.

Agents can use the `/update-revisiondesc` skill.

## Code Contributions

Project instructions for AI coding agents live in [AGENTS.md](./AGENTS.md).

Agent skills live in `.agents/skills/`. For tools that read skills from `.claude/skills/` (e.g. Claude Code), that path is a symlink to `.agents/skills/`, so both share the same skills. For Windows setup, see [Windows](#windows).
