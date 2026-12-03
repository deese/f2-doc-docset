#!/usr/bin/env python3
"""Build a Dash/Kapeli docset and a basic man page from the f2-docs Markdown sources.

Requires `pandoc` on PATH. Everything else is Python standard library.
"""

import argparse
import html
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from datetime import date
from pathlib import Path

SECTIONS_WITH_ENTRIES = {"POSITIONAL ARGUMENTS", "FLAGS", "OPTIONS", "ENVIRONMENTAL VARIABLES"}
RAW_SECTIONS = {"USAGE", "LEARN MORE"}
NO_SECTION_INDEX = {"changelog"}  # version headings would flood the index
CSS = (
    "body{font-family:sans-serif;max-width:50em;margin:2em auto;padding:0 1em;line-height:1.5}"
    "pre,code{font-family:monospace;background:#f4f4f4}pre{padding:.8em;overflow-x:auto}"
    "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.3em .6em}"
    "blockquote{border-left:4px solid #888;margin:1em 0;padding:.1em 1em;background:#f9f9f9}"
    "img{max-width:100%}"
)


def build(docs_dir: Path, out_dir: Path, f2_version: str, docs_rev: str, man_date: str) -> None:
    pages = sorted(
        p for p in docs_dir.glob("*/*.md") if p.parent.name in {"guide", "reference"}
    )
    if not pages:
        sys.exit(f"ERROR: no Markdown pages found under {docs_dir}")

    docset = out_dir / "f2.docset"
    documents = docset / "Contents" / "Resources" / "Documents"
    if docset.exists():
        shutil.rmtree(docset)
    documents.mkdir(parents=True)

    entries: list[tuple[str, str, str]] = []
    index_links: list[tuple[str, str, str]] = []  # (group, title, href)
    for page in pages:
        group, slug = page.parent.name, page.stem
        md_text = preprocess_markdown(page.read_text(encoding="utf-8"))
        body = markdown_to_html(md_text)
        title = first_heading(md_text) or slug
        rel_path = f"{group}/{slug}.html"
        target = documents / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(wrap_page(title, body), encoding="utf-8")

        entries.append((title, "Guide", rel_path))
        index_links.append((group, title, rel_path))
        if slug not in NO_SECTION_INDEX:
            entries.extend(section_entries(body, rel_path))
        if slug == "env-variables":
            entries.extend(env_entries(md_text, rel_path))
        if slug == "cli-options":
            entries.extend(option_entries(md_text, rel_path))

    for assets in docs_dir.glob("*/screenshots"):
        shutil.copytree(assets, documents / assets.parent.name / "screenshots")

    (documents / "index.html").write_text(
        wrap_page("F2 documentation", render_index(index_links)), encoding="utf-8"
    )
    write_info_plist(docset / "Contents" / "Info.plist", f2_version, docs_rev)
    write_search_index(docset / "Contents" / "Resources" / "docSet.dsidx", entries)

    archive = out_dir / "f2.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(docset, arcname="f2.docset")

    help_text = extract_help_text((docs_dir / "reference" / "cli-options.md").read_text("utf-8"))
    (out_dir / "f2.1").write_text(help_to_man(help_text, man_date), encoding="utf-8")
    print(f"OK: {len(entries)} index entries, {archive}, {out_dir / 'f2.1'}")


def preprocess_markdown(text: str) -> str:
    # Drop VitePress front matter
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL)
    # Turn ::: containers into blockquotes with a bold label
    out: list[str] = []
    in_container = False
    for line in text.splitlines():
        opener = re.match(r"^:::\s*(\w+)\s*(.*)$", line)
        if opener and not in_container:
            label = opener.group(2).strip() or opener.group(1).upper()
            out.extend([f"> **{label}**", ">"])
            in_container = True
        elif line.strip() == ":::" and in_container:
            in_container = False
            out.append("")
        else:
            out.append(f"> {line}" if in_container else line)
    text = "\n".join(out)
    # Site-absolute links (/guide/x, /guide/x.html#a) -> relative .html links
    return re.sub(
        r"\]\(/([^)#\s]+?)(?:\.html)?(#[^)\s]*)?\)",
        lambda m: f"](../{m.group(1)}.html{m.group(2) or ''})",
        text,
    )


def markdown_to_html(text: str) -> str:
    result = subprocess.run(
        ["pandoc", "-f", "gfm", "-t", "html5", "--wrap=none"],
        input=text,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        sys.exit(f"ERROR: pandoc failed: {result.stderr.strip()}")
    return result.stdout


def first_heading(md_text: str) -> str | None:
    match = re.search(r"^#\s+(.+)$", md_text, flags=re.MULTILINE)
    return match.group(1).strip() if match else None


def wrap_page(title: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
        f"<body>\n{body}\n</body></html>\n"
    )


def render_index(links: list[tuple[str, str, str]]) -> str:
    parts = ["<h1>F2 documentation</h1>"]
    for group in ("guide", "reference"):
        parts.append(f"<h2>{group.capitalize()}</h2><ul>")
        parts.extend(
            f'<li><a href="{href}">{html.escape(title)}</a></li>'
            for g, title, href in links
            if g == group
        )
        parts.append("</ul>")
    return "\n".join(parts)


def section_entries(body: str, rel_path: str) -> list[tuple[str, str, str]]:
    # Pandoc emits ids on headings; index h2/h3 as Section entries
    found = re.findall(r'<h([23]) id="([^"]+)"[^>]*>(.*?)</h\1>', body, flags=re.DOTALL)
    return [
        (html.unescape(re.sub(r"<[^>]+>", "", name)).strip(), "Section", f"{rel_path}#{anchor}")
        for _, anchor, name in found
    ]


def env_entries(md_text: str, rel_path: str) -> list[tuple[str, str, str]]:
    names = dict.fromkeys(re.findall(r"^##\s+.*?\b(F2_[A-Z_]+)", md_text, flags=re.MULTILINE))
    return [(name, "Environment", rel_path) for name in names]


def option_entries(md_text: str, rel_path: str) -> list[tuple[str, str, str]]:
    entries: list[tuple[str, str, str]] = []
    for line in extract_help_text(md_text).splitlines():
        if not re.match(r"^  -", line):
            continue
        entries.extend((flag, "Option", rel_path) for flag in re.findall(r"--?[\w-]+", line))
    return entries


def write_info_plist(path: Path, f2_version: str, docs_rev: str) -> None:
    info = {
        "CFBundleIdentifier": "f2",
        "CFBundleName": "F2",
        "CFBundleShortVersionString": f"{f2_version}+docs.{docs_rev[:7]}",
        "DocSetPlatformFamily": "f2",
        "isDashDocset": True,
        "dashIndexFilePath": "index.html",
    }
    with path.open("wb") as handle:
        plistlib.dump(info, handle)


def write_search_index(path: Path, entries: list[tuple[str, str, str]]) -> None:
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE searchIndex(id INTEGER PRIMARY KEY, name TEXT, type TEXT, path TEXT)"
        )
        conn.execute("CREATE UNIQUE INDEX anchor ON searchIndex (name, type, path)")
        conn.executemany("INSERT OR IGNORE INTO searchIndex(name, type, path) VALUES (?,?,?)", entries)
    # sqlite3's context manager commits but does not close
    conn.close()


def extract_help_text(md_text: str) -> str:
    match = re.search(r"^```text\n(.*?)^```", md_text, flags=re.DOTALL | re.MULTILINE)
    if not match:
        sys.exit("ERROR: no ```text help block found in cli-options.md")
    return match.group(1)


def roff_escape(text: str) -> str:
    text = text.replace("\\", "\\\\").replace("-", "\\-")
    return re.sub(r"^([.'])", r"\\&\1", text)


def help_to_man(help_text: str, man_date: str) -> str:
    # Split the help text into {SECTION: [lines]}; the preamble has no header
    sections: dict[str, list[str]] = {"": []}
    current = ""
    for line in help_text.splitlines():
        if re.fullmatch(r"[A-Z][A-Z ]+", line):
            current = line
            sections[current] = []
        else:
            sections[current].append(line)

    preamble = sections.pop("")
    version = (preamble[0].split() + ["", ""])[1] if preamble else ""
    description = [
        line
        for line in preamble[1:]
        if line.strip() and not line.startswith(('"', "Project repository"))
    ]

    out = [
        f'.TH F2 1 "{man_date}" "f2 {roff_escape(version)}" "User Commands"',
        ".SH NAME",
        "f2 \\- batch rename files and directories",
        ".SH DESCRIPTION",
        *(roff_escape(line) for line in description),
    ]
    for name, lines in sections.items():
        title = "SEE ALSO" if name == "LEARN MORE" else name
        out.append(f".SH {title}")
        out.extend(raw_block(lines) if name in RAW_SECTIONS else entry_block(lines))
    return "\n".join(out) + "\n"


def raw_block(lines: list[str]) -> list[str]:
    content = [roff_escape(line.strip()) for line in lines if line.strip()]
    return [".nf", *content, ".fi"]


def entry_block(lines: list[str]) -> list[str]:
    out: list[str] = []
    in_literal = False
    for line in lines:
        if re.match(r"^  \S", line):  # entry header, e.g. "  -f, --find"
            if in_literal:
                out.append(".fi")
                in_literal = False
            out.extend([".TP", f".B {roff_escape(line.strip())}"])
            continue
        text = line[4:] if line.startswith("    ") else line.strip()
        if not text.strip():
            if in_literal:
                out.append(".fi")
                in_literal = False
            out.append(".sp")
            continue
        literal = text.startswith((" ", "$ "))
        if literal and not in_literal:
            out.append(".nf")
        elif not literal and in_literal:
            out.append(".fi")
        in_literal = literal
        out.append(roff_escape(text))
    if in_literal:
        out.append(".fi")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, required=True, help="f2-docs `docs/` directory")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--f2-version", required=True, help="f2 release tag, e.g. v2.2.2")
    parser.add_argument("--docs-rev", required=True, help="f2-docs commit SHA")
    parser.add_argument("--date", default=date.today().isoformat(), help="man page date")
    args = parser.parse_args()

    if shutil.which("pandoc") is None:
        sys.exit("ERROR: pandoc not found on PATH")
    args.out.mkdir(parents=True, exist_ok=True)
    build(args.docs, args.out, args.f2_version, args.docs_rev, args.date)


if __name__ == "__main__":
    main()
