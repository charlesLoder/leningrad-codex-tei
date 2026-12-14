---
name: update-uxlc
description: Update the UXLC mirror branch with the latest release, and update words across all TEI folio files in edition/.
---

# Update UXLC

Update the edition base text to the latest release of the Unicode/XML Leningrad Codex (UXLC).

This skill performs two main tasks:
1. Adds the new UXLC release archive to the `uxlc-mirror` branch.
2. Updates every word and punctuation element across all folio TEI files in `edition/`.

Use the glossary in [AGENTS.md](file:///Users/personal/Documents/code/leningrad-epidocs/AGENTS.md):
- A **folio side** is `Fxxx{A|B}`, one TEI document per side in `edition/`.
- An **atom number** is the global position index of a word in the UXLC stream.
- The **uxlc-mirror** branch holds vendored copies of UXLC release archives.

Do not use `generate-tei` for this update. `generate-tei` removes verse zones and manual edits. Use the dedicated scripts in this skill.

## Rules

- Never edit folio XML words by hand across the edition. Use `update_folios.py`.
- Never modify or delete older archives on `uxlc-mirror` (for example `Tanach-2.5.xml.zip`). Always add a new archive file for the new version.
- Update `uxlc-mirror` using an isolated clone. Do not switch branches in the primary workspace.
- Always run `update_folios.py` with `--dry-run` first to check the planned changes.
- Always run `uv run leningrad build-index` after updating folio documents.
- Run `uv run ruff format` on python files before committing.
- Ask the user before you push any commit or branch to the remote repository.

## Steps

1. **Check git status and current branch.**
   Run:
   ```bash
   git status --short
   git branch --show-current
   ```
   Completion: the working tree is clean and you know the current branch.

2. **Update the `uxlc-mirror` branch.**
   Run the mirror update script:
   ```bash
   python3 .agents/skills/update-uxlc/scripts/update_mirror.py
   ```
   Options:
   - Pass `--zip <path>` to use a local `Tanach.xml.zip` file if you work offline.
   - Pass `--dry-run` to inspect the version and sha256 before writing to git.

   The script:
   - Downloads `Tanach.xml.zip` from tanach.us (or reads your local zip).
   - Reads the new version and build metadata from `editionStmt` (for example `UXLC 2.6`, build `28.1`).
   - Packages canonical and Documentary Hypothesis XML files into `Tanach-<version>.xml.zip`.
   - Commits the new zip and updated `README.md` to `uxlc-mirror`.
   - Prints the commit hash and the raw download URL.

   Completion: `uxlc-mirror` holds the new archive and `update_mirror.py` outputs the new commit SHA.

3. **Update `config.yaml`.**
   In [config.yaml](file:///Users/personal/Documents/code/leningrad-epidocs/config.yaml), update `uxlc.download_url` with the raw URL printed in step 2:
   ```yaml
   uxlc:
     download_url: "https://raw.githubusercontent.com/charlesLoder/leningrad-codex-tei/<COMMIT_SHA>/Tanach-<VERSION>.xml.zip"
   ```
   Completion: `config.yaml` points to the new release archive commit.

4. **Download UXLC and rebuild the word stream.**
   Run:
   ```bash
   uv run leningrad download-uxlc
   uv run leningrad build-word-stream
   ```
   Completion: `data/uxlc/` contains the new book XMLs, and [data/word_stream.json](file:///Users/personal/Documents/code/leningrad-epidocs/data/word_stream.json) contains the updated word stream with the new UXLC version stamp.

5. **Test the folio updates with a dry run.**
   Run:
   ```bash
   python3 .agents/skills/update-uxlc/scripts/update_folios.py --dry-run --stats
   ```
   The script scans every folio file in `edition/`. It compares each `<w>` and `<pc>` token against the updated UXLC atom map.
   Review the summary output:
   - Number of folios scanned
   - Number of words changed
   - Number of punctuation tokens changed

   Completion: the dry run finishes with return code 0 and shows the list of changed words.

6. **Update all folio XML files in `edition/`.**
   Apply the word updates across the entire edition:
   ```bash
   python3 .agents/skills/update-uxlc/scripts/update_folios.py --stats
   ```
   Optional flags:
   - `--add-change`: adds a `<change>` entry to `<revisionDesc>` in each modified file.
   - `--desc "<text>"`: sets custom change description text.
   - Folio arguments (e.g. `001B 002A`): restricts updates to specific pages.

   The script:
   - Updates word text inside `<w>` elements to match the new UXLC base text.
   - Updates `<pc>` punctuation text and types when punctuation changes.
   - Updates the version stamp in `<respStmt xml:id="source-uxlc">` to the new version and build.
   - Validates XML well-formedness before saving each file.

   Completion: all folio XML files reflect the latest UXLC text and pass XML validation.

7. **Rebuild the edition index.**
   Run:
   ```bash
   uv run leningrad build-index
   ```
   Completion: [edition/index.xml](file:///Users/personal/Documents/code/leningrad-epidocs/edition/index.xml) is rebuilt from the updated folio files.

8. **Review git diff and format.**
   Run:
   ```bash
   git diff --stat
   uv run ruff format
   ```
   Check that only expected words, punctuation, headers, and the index changed.
   Completion: formatting passes and the git diff contains only intended text updates.

9. **Commit the changes.**
   Show the summary of modified folios to the user. Ask the user to confirm the commit.
   When the user confirms, stage the files and commit:
   ```bash
   git add edition/ config.yaml data/provenance.json
   git commit -m "edition: update base text to UXLC <VERSION> (build <BUILD>)"
   ```
   Ask the user before pushing. When confirmed:
   ```bash
   git push origin uxlc-mirror
   git push origin <CURRENT_BRANCH>
   ```
   Completion: changes are committed and pushed.

## Notes

- **Offline operation**: If tanach.us is unreachable or network access is restricted, download `Tanach.xml.zip` manually and pass `--zip /path/to/Tanach.xml.zip` to `update_mirror.py`.
- **Atom mapping safety**: If an atom in a folio file is missing from the UXLC stream, `update_folios.py` keeps the existing tag and prints a warning.
- **Formatting preservation**: `update_folios.py` modifies XML text in place. It does not re-serialize the whole tree. This preserves line breaks, indentation, and verse zones.
