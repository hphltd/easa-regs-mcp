"""EASA Type-Certificate Data Sheets (TCDS) of selected types.

Each type has a page in EASA's document library ('.../type-certificates/aircraft-cs-.../easaa030-hph') that links
the current issue of its TCDS as one PDF (/en/downloads/<id>/en). The page is read on every fetch, so a new issue
is picked up without code changes. Book.listing holds the type pages; the TCDS number comes from the page title
('EASA.A.030 — HPH Glasfluegel 304').

One rule per TCDS ('EASA.A.030'); long data sheets are split into parts at their headings (ucl.split_parts).
"""

from __future__ import annotations

import html
import json
import re
import sys
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from .parse import ParsedBook, Rule
from .sources import Book

EASA = "https://www.easa.europa.eu"
TYPE_FULL = {"TCDS": "EASA Type-Certificate Data Sheet (defines type design, certification basis, limits)"}


@dataclass
class Tcds:
    ref: str        # 'EASA.A.030'
    title: str      # 'HPH Glasfluegel 304'
    file: str       # 'TCDS_EASA.A.030_HPH_Glasflugel_304_iss-08.pdf'
    issue: str      # 'Issue 08' (from the file name, '' if not shown)
    url: str        # https://www.easa.europa.eu/en/downloads/7465/en
    page: str

    @property
    def key(self) -> str:
        return re.sub(r"[^A-Za-z0-9.]+", "_", self.ref)


def parse_type_page(page: str, url: str) -> Tcds | None:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    heading = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip() if m else ""
    hm = re.match(r"(EASA\.[A-Z]+\.\d+[A-Z]?)\s*[—–-]?\s*(.*)$", heading)
    links = re.findall(r'href="(/en/downloads/\d+/en)"[^>]*type="application/pdf[^"]*"[^>]*title="([^"]+)"', page)
    if not hm or not links:
        return None
    href, file = links[0]                       # the page lists the current issue first
    im = re.search(r"iss(?:ue)?[-_ ]?0*(\d+)", file, re.I)
    return Tcds(ref=hm.group(1), title=hm.group(2).strip(), file=file,
                issue=f"Issue {int(im.group(1)):02d}" if im else "", url=EASA + href, page=url)


def fetch_book(book: Book, raw_dir: Path, download) -> Path:
    from .fetch import UA

    folder = raw_dir / book.code
    folder.mkdir(parents=True, exist_ok=True)
    found = []
    for page_url in book.listing:
        try:
            req = urllib.request.Request(page_url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as resp:
                t = parse_type_page(resp.read().decode("utf-8", "replace"), page_url)
            if t is None:
                raise RuntimeError("no TCDS PDF on the page")
            download(t.url, folder / f"{t.key}.pdf", f"{book.code} {t.ref}", ("pdf", "octet-stream"))
            found.append(t)
        except Exception as exc:
            print(f"[{book.code}] {page_url}: {exc} - skipped", file=sys.stderr, flush=True)
    if not found:
        raise RuntimeError(f"[{book.code}] no TCDS found - EASA page layout changed?")
    (folder / "index.json").write_text(json.dumps([asdict(t) for t in found], indent=1), encoding="utf-8")
    return folder


_SECTION = re.compile(r"^SECTION\s+([A-Z]{1,2})\s*[:.–-]\s*(.+)$")


def split_sections(body: str) -> list[tuple[str, str, str]]:
    """[(section letter or '', heading, text)]: preamble + one entry per model section ('SECTION D: ... 304 S').

    The table of contents repeats every 'SECTION X:' line, so per letter the occurrence with the longest text wins.
    """
    lines = body.split("\n")
    marks = [(i, m.group(1), m.group(2).strip()) for i, ln in enumerate(lines) if (m := _SECTION.match(ln.strip()))]
    if not marks:
        return [("", "", body)]
    spans: dict[str, tuple[int, int, str]] = {}
    for k, (i, letter, head) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(lines)
        if letter not in spans or end - i > spans[letter][1] - spans[letter][0]:
            spans[letter] = (i, end, head)
    first = min(s for s, _, _ in spans.values())
    out = [("", "", "\n".join(lines[:first]).strip())]
    for letter, (s, e, head) in sorted(spans.items(), key=lambda kv: kv[1][0]):
        out.append((letter, head, "\n".join(lines[s:e]).strip()))
    return [o for o in out if o[2]]


def parse_tcds_book(folder: Path, book: Book) -> ParsedBook:
    from .ucl import document_text, split_parts

    items = [Tcds(**d) for d in json.loads((folder / "index.json").read_text(encoding="utf-8"))]
    parsed = ParsedBook(code=book.code, source_title=book.title, pub_time="")
    dates: list[str] = []
    for t in items:
        body = document_text(folder / f"{t.key}.pdf")
        dm = re.search(r"Date\s*:?\s*(\d{1,2})\s+(\w+)\s+(\d{4})", body)
        date = ""
        if dm:
            months = "january february march april may june july august september october november december".split()
            if dm.group(2).lower() in months:
                date = f"{dm.group(3)}-{months.index(dm.group(2).lower()) + 1:02d}-{int(dm.group(1)):02d}"
                dates.append(date)
        # sections per model first ('EASA.A.030 Section D'), then size-based parts inside long sections
        parts: list[tuple[str, str, str]] = []           # (ref suffix, heading, text)
        for letter, head, text in split_sections(body):
            sub = split_parts(text)
            for n, (h, t2) in enumerate(sub, 1):
                suffix = (f" Section {letter}" if letter else "") + (f" (part {n})" if n > 1 else "")
                parts.append((suffix, (head if n == 1 else h) if letter else h, t2))
        title = f"{t.ref} {t.title}" + (f" ({t.issue})" if t.issue else "")
        header = f"Source: {t.page}\nDocument: {t.url}\n" + (f"{t.issue}" + (f", {date}" if date else "") + "\n"
                                                              if t.issue else "")
        if len(parts) > 1:
            header += "Sections and parts (get_easa_rule '<ref>'):\n" + \
                "\n".join(f"  {t.ref}{s}: {h}" for s, h, _ in parts[1:]) + "\n"
        common = dict(book=book.code, heading=t.title, content_type="TCDS", content_type_full=TYPE_FULL["TCDS"],
                      regulatory_source=t.issue, applicability_date="", entry_into_force_date=date,
                      domain="Initial airworthiness", keywords=f"TCDS type certificate data sheet {t.title}",
                      regulated_entity="", regulatory_subject="", icao_reference="")
        parsed.rules.append(Rule(erules_id=f"TCDS-{t.key}", seq=0, title=title, ref=t.ref, parent_ir="",
                                 breadcrumb=" > ".join([book.title, title]), text=header + "\n" + parts[0][2],
                                 **common))
        for suffix, head, text in parts[1:]:
            ref = f"{t.ref}{suffix}"
            parsed.rules.append(Rule(erules_id=f"TCDS-{t.key}-{re.sub(r'[^A-Za-z0-9]+', '', suffix)}", seq=0,
                                     title=f"{ref}: {head}", ref=ref, parent_ir=title,
                                     breadcrumb=" > ".join([book.title, title]),
                                     text=f"{title}{suffix}\nDocument: {t.url}\n\n{text}", **common))
    parsed.pub_time = f"{max(dates)}T00:00:00Z" if dates else ""
    for n, r in enumerate(parsed.rules, 1):
        r.seq = n
    return parsed
