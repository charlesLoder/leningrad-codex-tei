# AGENTS.md

## About

To learn about this project, view the @README.md at the root of this repo.

## Responses

Always respond to the user in plain language using asd-ste100 simplified technical english.

## Git & Github

- use the `gh` cli if it is available
- run `uv run ruff format` before committing/pushing any Python changes

## Contributing

See [CONTRIBUTING.MD](./CONTRIBUTING.MD) to assist with contributing.

## History

The initial work in this repo was geared towards using AI to create a digital edition of the Leningrad Codex via a pipeline.

When that work was completed, v1.0.0 was released. The pipeline steps are no longer relevant.

There may still be references to code and pipeline logic that are no longer relevant.

## Structure

Some of the most important directories are:

- `edition/`: this contains the XML files that compose the digital edition of the Leningrad Codex
- `site/`: this contains the code for transforming the XML files and building a public facing website
- `scripts/`: one off scripts used for processing files


## Versioning

Use the `/bump-version` skill to update the versioning for the `edition/` files.

In `site/`, the version in `package.json` is not related to the main versioning

## Glossary

- **Alignment**: Determining where a verse appears in the manuscript (column + line span) and encoding it.
- **Atom number**: Position index in the UXLC word stream. The seed mapping uses these to tie page boundaries to the textual base.
- **Audit trail**: Per-folio record of which AI runs touched the folio: prompt version, model, inputs, results, check outcomes.
- **Batch job**: One Batch API submission. Lives in `{alignments}/batch/{ts}/`, where `{alignments}` is `config.paths.alignments` and `{ts}` is the submit timestamp.
- **Biblical reference**: Logical address (e.g. Exod 3:24). *Not* structural: marked by verse milestones within folio documents; per-word references are derived by the index build, not stored on each word.
- **Column**: A written column on a folio side. The codex has multiple columns per side.
- **Continuation milestone**: A milestone at the start of a folio side for a unit that began on an earlier side, so each file restates the units already open. Book, chapter, and parashah continuations copy `@n`/`@subtype` from their start milestone, link back with `@sameAs="PREV.xml#start-id"`, and have no `xml:id` of their own. A verse continuation is the exception: it has its own `xml:id` and `@prev` to the previous side's milestone.
- **Erasure**: Writing that the scribe erased. Encoded by hand (not a pipeline stage; `generate-tei` does not keep it) as `<del rend="erasure">`, one per line so `<lb>` stays a child of `<ab>`. The parts of an erasure that crosses lines or columns are joined with `@next`/`@prev`; ids are `f{folio}-del-{column}-{line}`. Readable erased words are `<w>` with no `xml:id`, holding the consonants and only the marks that can be seen (e.g. rafe); a visible sof pasuq is `<pc>`. Text that cannot be read is `<gap reason="illegible"/>`. A `<del>` never holds `<lb>`, `<cb>` or a milestone, and verse milestones stay outside it. Code that reads words from the edition must skip a `<w>` inside a `<del>`. See the `del` spec in `leningrad-odd.xml`.
- **Folio side**: One physical page of the codex, identified as `Fxxx{A|B}` (A = recto, B = verso). The atom of the edition: one TEI document per folio side.
- **Index**: `edition/index.xml`, the list of folio sides in codex order (side, file, and first–last verse range per entry); rebuilt when folio files change. Not the pipeline-era per-word index build above.
- **Ketiv**: The consonantal text as written in the codex; what is physically on the page.
- **Layout class**: The codex's column scheme for a page — 3-column prose (most sides), 2-column poetry (Ps/Prov/Job), or 1-column embedded song. Knowable from book metadata and the seed; drives column detection and prompt selection.
- **Line**: A written line within a column. The finest unit of layout the edition encodes.
- **Locate-known-text**: The alignment method where the model is given the folio image plus the expected seeded words and maps the *known* atoms onto columns/lines, rather than transcribing the page cold.
- **Main biblical text**: The continuous scriptural text only; excludes marginalia (masora etc.), Documentary Hypothesis tags, and erased text.
- **Milestone**: An empty TEI `<milestone>` in the text stream marking where a structural unit begins: `unit="book"` (`@n` = book name), `unit="chapter"` (`@n` = chapter number), `unit="parashah"` (no `@n`; `@subtype` = `petuchah` or `setuma`), or `unit="verse"` (`@n` = `Book-chapter-verse`). Where several units begin at one point, the milestones appear largest first. `@type="start"` where the unit begins, carrying the `xml:id` that other files link to.
- **samekh / pe**: Paragraph divisions in the codex. Pe = open (petucha); samekh = closed (setuma). A parashah milestone's `@subtype` names the break that closes that parashah; a setuma break leaves a `<space dim="horizontal"/>` before the next parashah's first word, linked with `@corresp` to the closing milestone. Scribal פ/׆ glyphs on blank column-boundary lines are `<metamark>` elements targeting the parashah milestone.
- **Seed mapping**: A pre-existing verse→location mapping used as the starting point for alignment, verified and corrected rather than derived from scratch.
- **Segment**: One contiguous atom range of a folio side's slice. Seed records that touch in the word stream merge into one segment. A side gets more than one segment only where the codex book order differs from the word stream (e.g. `409B` runs Job then Proverbs). Segments stay in page order.
- **Verified folio**: A folio whose automated cross-checks passed and whose informal human review is complete.
- **Verse milestone**: A TEI `<milestone unit="verse" n="Book-chapter-verse">` marking the point where a verse's text begins within a folio document; present on every folio that contains words of that verse, enabling per-folio search by reference. `@type="start"` where the verse begins, with `@facs` to its verse zone when it has one; a start whose verse crosses the side boundary carries `@next` to the continuation milestone on the next side.
- **Verse zone**: A TEI `<zone type="verse">` in the facsimile with one child zone per line segment of the verse, in Archive.org image pixels. The verse milestone points to it with `facs`. Source: Masoretica HTR (Idan Dershowitz), added to a committed folio by `scripts/zones.py` as a hand edit, not a pipeline stage; `generate-tei` does not keep it.
- **Word**: A single word of text. Carries biblical reference properties (book/chapter/verse). Exception: an erased word (a `<w>` inside a `<del>`) has no UXLC atom, no `xml:id` and no biblical reference.
