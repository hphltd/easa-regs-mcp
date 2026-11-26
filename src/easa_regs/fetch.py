"""Download the EASA Easy Access Rules XML packages (and PDF-only documents), or a prebuilt index.

Usage:  python -m easa_regs.fetch [BOOK ...]      (default: all books) -> data/raw/<CODE>.zip
                                                  PDF books -> data/raw/<CODE>/<download id>.pdf
                                                  ÚCL books -> data/raw/<CODE>/index.json + PDFs
        python -m easa_regs.fetch --index          prebuilt SQLite index from the latest GitHub release
Standard library only, so it runs before any dependency is installed.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

from .sources import BOOKS, INDEX_URL

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
UA = "Mozilla/5.0 (easa-regs-mcp; +https://github.com/hphltd/easa-regs-mcp) Python-urllib"


def _download(url: str, target: Path, label: str, accept: tuple[str, ...]) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    print(f"[{label}] {url}", flush=True)
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as fh:
        ctype = resp.headers.get("content-type", "")
        if not any(a in ctype for a in accept):
            raise RuntimeError(f"[{label}] unexpected content-type {ctype!r} - page layout changed?")
        total = 0
        while chunk := resp.read(1 << 20):
            fh.write(chunk)
            total += len(chunk)
    tmp.replace(target)
    print(f"[{label}] saved {total / 1e6:.1f} MB -> {target}", flush=True)
    return target


def fetch(code: str, raw_dir: Path = RAW_DIR) -> Path:
    book = BOOKS[code]
    if book.kind == "ucl":
        from .ucl import fetch_book
        return fetch_book(book, raw_dir, _download)
    if book.kind == "lis":
        from .lis import fetch_book as fetch_lis
        return fetch_lis(book, raw_dir, _download)
    if book.kind == "eurlex":                     # the status is queried at build time (needs the cited acts)
        from .eurlex import fetch_book as fetch_eurlex
        return fetch_eurlex(book, raw_dir)
    if book.kind == "ad":
        from .ad import fetch_book as fetch_ad
        return fetch_ad(book, raw_dir)
    if book.kind == "czlaw":
        from .czlaw import fetch_book as fetch_czlaw
        return fetch_czlaw(book, raw_dir)
    if book.kind == "forms":
        from .forms import fetch_book as fetch_forms
        return fetch_forms(book, raw_dir)
    if book.kind == "tcds":
        from .tcds import fetch_book as fetch_tcds
        return fetch_tcds(book, raw_dir, _download)
    if book.kind == "jar":                        # supplied locally, there is nothing to download
        folder = raw_dir / code
        have = all((folder / d.file).exists() for d in book.docs)
        print(f"[{code}] {'using' if have else 'skipped, no'} local PDF in {folder} (not downloadable)", flush=True)
        return folder
    if book.kind == "pdf":
        folder = raw_dir / code
        for doc in book.docs:
            _download(doc.url, folder / f"{doc.download_id}.pdf", f"{code} {doc.ref}", ("pdf", "octet-stream"))
        return folder
    return _download(book.xml_url, raw_dir / f"{code}.zip", code, ("zip", "octet-stream"))


def download_index(target: Path, url: str = INDEX_URL) -> Path:
    """Fetch the prebuilt index published by the weekly GitHub Action. Logs go to stderr (stdio-safe)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    print(f"Downloading prebuilt index {url}", file=sys.stderr, flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1 << 20):
            fh.write(chunk)
    with open(tmp, "rb") as fh:
        if fh.read(16) != b"SQLite format 3\x00":
            tmp.unlink()
            raise RuntimeError(f"{url} did not return an SQLite file")
    tmp.replace(target)
    print(f"Index saved to {target}", file=sys.stderr, flush=True)
    return target


def main(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]
    if "--index" in args:
        from .db import db_path
        download_index(db_path())
        return
    codes = [c.upper() for c in args] or list(BOOKS)
    for code in codes:
        if code not in BOOKS:
            sys.exit(f"Unknown book {code!r}. Known: {', '.join(BOOKS)}")
        fetch(code)


if __name__ == "__main__":
    main()
