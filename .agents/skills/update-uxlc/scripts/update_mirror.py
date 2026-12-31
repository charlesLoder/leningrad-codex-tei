#!/usr/bin/env python3
"""Update the uxlc-mirror branch with the latest UXLC release.

Downloads the latest Tanach.xml.zip from tanach.us (or reads a local archive),
extracts and inspects the 44 book XMLs (39 canonical + 5 DH variants),
packages them into Tanach-<version>.xml.zip, and commits the new archive
and updated README.md to the uxlc-mirror branch via an isolated clone.

Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

DEFAULT_URL = "https://www.tanach.us/Books/Tanach.xml.zip"
DEFAULT_BRANCH = "uxlc-mirror"
REPO_SLUG = "charlesLoder/leningrad-codex-tei"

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

DH_BOOKS = [
    "Deuteronomy.DH",
    "Exodus.DH",
    "Genesis.DH",
    "Leviticus.DH",
    "Numbers.DH",
]


def git_cmd(args: list[str], cwd: Path | None = None) -> str:
    """Run a git command and return stripped stdout."""
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def parse_edition_info(xml_bytes: bytes) -> dict[str, str]:
    """Extract version, build, date, and buildDateTime from book XML bytes."""
    root = ET.fromstring(xml_bytes)
    info: dict[str, str] = {}
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "editionStmt":
            for child in el:
                if child.tag.rsplit("}", 1)[-1] == "edition":
                    for sub in child:
                        stag = sub.tag.rsplit("}", 1)[-1]
                        text = (sub.text or "").strip()
                        if text:
                            info[stag] = text
                    break
            break
    return info


def fetch_archive(url: str) -> bytes:
    """Download archive bytes from a URL."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "leningrad-codex-tei-agent/1.0"},
    )
    with urllib.request.urlopen(req) as resp:
        return resp.read()


def build_mirror_zip(source_zip_bytes: bytes) -> tuple[bytes, dict[str, str], str]:
    """Filter book XMLs and build clean Tanach-<version>.xml.zip payload.

    Returns:
        (clean_zip_bytes, edition_info, zip_filename)
    """
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_in:
        tmp_in.write(source_zip_bytes)
        tmp_in_path = Path(tmp_in.name)

    try:
        with zipfile.ZipFile(tmp_in_path, "r") as src_zf:
            names = src_zf.namelist()
            book_paths: dict[str, str] = {}
            for name in names:
                base = Path(name).name
                if base.endswith(".xml"):
                    stem = base[:-4]
                    book_paths[stem] = name

            all_expected = CANONICAL_BOOK_ORDER + DH_BOOKS
            missing = [b for b in all_expected if b not in book_paths]
            if missing:
                msg = f"archive is missing required book XMLs: {', '.join(missing)}"
                raise ValueError(msg)

            gen_bytes = src_zf.read(book_paths["Genesis"])
            edition_info = parse_edition_info(gen_bytes)
            if not edition_info.get("version"):
                msg = "cannot extract UXLC version from editionStmt in Genesis.xml"
                raise ValueError(msg)

            raw_ver = edition_info["version"]
            ver_clean = re.sub(r"^UXLC\s*", "", raw_ver).strip()
            zip_filename = f"Tanach-{ver_clean}.xml.zip"

            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_out:
                tmp_out_path = Path(tmp_out.name)

            try:
                with zipfile.ZipFile(
                    tmp_out_path, "w", compression=zipfile.ZIP_DEFLATED
                ) as dst_zf:
                    for stem in all_expected:
                        arcpath = book_paths[stem]
                        data = src_zf.read(arcpath)
                        dst_zf.writestr(f"Books/{stem}.xml", data)
                clean_bytes = tmp_out_path.read_bytes()
            finally:
                tmp_out_path.unlink(missing_ok=True)

    finally:
        tmp_in_path.unlink(missing_ok=True)

    return clean_bytes, edition_info, zip_filename


def update_readme_content(
    existing_readme: str,
    zip_name: str,
    sha256: str,
    edition: dict[str, str],
) -> str:
    """Update README.md on the mirror branch to document the new archive."""
    ver_clean = re.sub(r"^UXLC\s*", "", edition.get("version", "")).strip()
    build = edition.get("build", "")
    date = edition.get("date", "")
    full_ver = f"UXLC {ver_clean}"

    if zip_name in existing_readme:
        return existing_readme

    section = f"""
## UXLC {ver_clean} (build {build})

- Archive: `{zip_name}`
- Version: {full_ver}
- Build: {build}
- Date: {date}
- SHA256: `{sha256}`

Citation:
> Unicode/XML Leningrad Codex: {full_ver} ({build}), Tanach.us Inc., West Redding, CT, USA, {date}.
"""
    return existing_readme.strip() + "\n" + section


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"tanach.us download URL (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "--zip",
        type=Path,
        help="path to local Tanach.xml.zip instead of downloading",
    )
    parser.add_argument(
        "--branch",
        default=DEFAULT_BRANCH,
        help=f"mirror branch name (default: {DEFAULT_BRANCH})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="inspect and verify without committing to git",
    )
    args = parser.parse_args()

    # 1. Fetch or read source archive
    if args.zip:
        print(f"reading local archive: {args.zip}")
        if not args.zip.exists():
            print(f"error: file not found: {args.zip}", file=sys.stderr)
            return 1
        raw_data = args.zip.read_bytes()
    else:
        print(f"downloading UXLC from {args.url} ...")
        try:
            raw_data = fetch_archive(args.url)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"error: download failed: {e}", file=sys.stderr)
            return 1

    # 2. Package into normalized mirror zip
    print("extracting and packaging book XMLs ...")
    try:
        clean_bytes, edition, zip_filename = build_mirror_zip(raw_data)
    except (ValueError, zipfile.BadZipFile, ET.ParseError) as e:
        print(f"error: failed to package mirror zip: {e}", file=sys.stderr)
        return 1

    sha256 = hashlib.sha256(clean_bytes).hexdigest()
    ver_clean = re.sub(r"^UXLC\s*", "", edition.get("version", "")).strip()
    build = edition.get("build", "")
    date = edition.get("date", "")

    print(f"detected edition: UXLC {ver_clean} (build {build}, {date})")
    print(f"target archive: {zip_filename}")
    print(f"sha256: {sha256}")

    try:
        repo_root = Path(git_cmd(["rev-parse", "--show-toplevel"])).resolve()
    except subprocess.CalledProcessError:
        print("error: not inside a git repository", file=sys.stderr)
        return 1

    # Verify mirror branch exists in repo
    branches = git_cmd(["branch", "-a"]).split()
    clean_branches = [b.lstrip("*").strip() for b in branches]
    if (
        args.branch not in clean_branches
        and f"remotes/origin/{args.branch}" not in clean_branches
    ):
        print(f"error: branch {args.branch} not found in repository", file=sys.stderr)
        return 1

    # Create temporary isolated clone of the mirror branch
    clone_dir = Path(tempfile.mkdtemp(prefix="uxlc-mirror-clone-"))
    try:
        print(f"creating isolated clone of {args.branch} ...")
        git_cmd(
            [
                "clone",
                str(repo_root),
                str(clone_dir),
                "--branch",
                args.branch,
                "--single-branch",
            ]
        )

        dest_zip = clone_dir / zip_filename
        dest_zip.write_bytes(clean_bytes)

        readme_path = clone_dir / "README.md"
        existing_readme = (
            readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""
        )
        new_readme = update_readme_content(
            existing_readme, zip_filename, sha256, edition
        )
        readme_path.write_text(new_readme, encoding="utf-8")

        if args.dry_run:
            print("\n[DRY RUN] Actions that would be taken:")
            print(f"  - Add {zip_filename} to {args.branch}")
            print(f"  - Update README.md on {args.branch}")
            print(f"  - Commit: mirror UXLC {ver_clean} (build {build}) book XMLs")
            return 0

        # Stage and commit in clone
        git_cmd(["add", zip_filename, "README.md"], cwd=clone_dir)
        status = git_cmd(["status", "--porcelain"], cwd=clone_dir)
        if not status:
            print("no changes to commit: mirror is already up to date.")
            commit_sha = git_cmd(["rev-parse", "HEAD"], cwd=clone_dir)
        else:
            commit_msg = f"mirror UXLC {ver_clean} (build {build}) book XMLs"
            git_cmd(["commit", "-m", commit_msg], cwd=clone_dir)
            commit_sha = git_cmd(["rev-parse", "HEAD"], cwd=clone_dir)
            print(f"committed on {args.branch}: {commit_sha[:10]} ({commit_msg})")
            # Push back to local repository's branch
            git_cmd(["push", "origin", f"HEAD:{args.branch}"], cwd=clone_dir)
            print(f"updated local {args.branch} branch.")

        download_url = (
            f"https://raw.githubusercontent.com/{REPO_SLUG}/{commit_sha}/{zip_filename}"
        )
        print("\nNext steps:")
        print(f"1. Push the mirror branch: git push origin {args.branch}")
        print("2. Update uxlc.download_url in config.yaml:")
        print(f'   download_url: "{download_url}"')

    finally:
        print("cleaning up temporary clone ...")
        shutil.rmtree(clone_dir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
