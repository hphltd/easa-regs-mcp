"""EASA Airworthiness Directives (and other mandatory continuing airworthiness information) for selected types,
from the EASA Safety Publications Tool, https://ad.easa.europa.eu.

The tool's keyword search is a form POST (fi_action=simple, fi_keyword=...). For every keyword in Book.listing the
result list is read, then each AD's page (/ad/<number>) for its data: title, issue and effective date, approval
holder / type designations, revision, supersedure, referenced publications (SB), remarks, attachments. Keyword hits
for other aircraft (e.g. a different 'Kestrel') are dropped unless the holder / type designation matches KEEP.

One rule per AD; ref = the AD number ('2018-0207-E').
"""

from __future__ import annotations

import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from .parse import ParsedBook, Rule
from .sources import Book

SITE = "https://ad.easa.europa.eu"
TYPE_FULL = {"AD": "Airworthiness Directive (mandatory continuing airworthiness information)"}
# holder / type designations of the types this book is about
KEEP = re.compile(r"HPH|GLASFL|TSA-M|VSO\s?10|TWIN\s?SHARK|\b304\b|LIBELLE|KESTREL 1[79]|\bH[- ]?30[14]\b|HORNET|"
                  r"MOSQUITO|\b604\b", re.I)
FIELDS = ("Number", "Issued by", "Issue date", "Effective date", "EASA approval number", "ATA Chapter",
          "Approval Holder / Type Designation", "Revision", "Correction", "Supersedure",
          "Publication(s) and related information", "Remarks", "Download attachments:")


def _ua() -> dict:
    from .fetch import UA
    return {"User-Agent": UA}


def search(keyword: str) -> list[str]:
    data = urllib.parse.urlencode({"fi_action": "simple", "fi_keyword": keyword}).encode()
    req = urllib.request.Request(SITE + "/search/", data=data, headers=_ua())
    with urllib.request.urlopen(req, timeout=120) as resp:
        page = resp.read().decode("utf-8", "replace")
    total = re.search(r"out of a total of (\d+)", re.sub(r"<[^>]+>", " ", page))
    ids = list(dict.fromkeys(re.findall(r'href="https://ad\.easa\.europa\.eu/ad/([^"/]+)"', page)))
    if total and int(total.group(1)) > len(ids):
        print(f"[AD] '{keyword}': {total.group(1)} results, only the first {len(ids)} read - use a narrower keyword",
              file=sys.stderr, flush=True)
    return ids


def _text_lines(page: str) -> list[str]:
    body = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    body = re.sub(r"(?i)<br\s*/?>|</(?:td|tr|p|div|li|h\d)>", "\n", body)
    lines = [re.sub(r"[ \t\xa0]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", ln))).strip() for ln in body.split("\n")]
    lines = [ln for ln in lines if ln and ln != "&nbsp;"]
    out: list[str] = []
    for ln in lines:                                   # 'Approval Holder' + '/ Type Designation' on two lines
        if out and ln.startswith("/ ") and out[-1] == "Approval Holder":
            out[-1] = f"{out[-1]} {ln}"
        elif ln.startswith("For help on using this tool"):
            break                                      # page footer
        else:
            out.append(ln)
    return out


def parse_ad_page(page: str, number: str) -> dict:
    lines = _text_lines(page)
    title = next((ln for ln in lines if ln.startswith(number + " :")), number)
    out: dict[str, str | list[str]] = {"number": number, "title": title.split(":", 1)[-1].strip()}
    current = None
    for ln in lines:
        if ln in FIELDS:
            current = ln
            out[current] = []
            continue
        if current and ln not in ("Print", "Download"):
            out[current].append(ln)
    for k in FIELDS:
        if isinstance(out.get(k), list):
            out[k] = "\n".join(out[k]).strip()
    out["pdf"] = [SITE + h for h in dict.fromkeys(re.findall(r'href="(?:https://ad\.easa\.europa\.eu)?(/blob/[^"]+)"',
                                                             page))]
    return out


def fetch_book(book: Book, raw_dir: Path) -> Path:
    folder = raw_dir / book.code
    folder.mkdir(parents=True, exist_ok=True)
    numbers: list[str] = []
    for kw in book.listing:
        try:
            numbers += [n for n in search(kw) if n not in numbers]
        except Exception as exc:
            print(f"[{book.code}] search '{kw}': {exc}", file=sys.stderr, flush=True)
    ads = []
    for n in numbers:
        try:
            req = urllib.request.Request(f"{SITE}/ad/{urllib.parse.quote(n)}", headers=_ua())
            with urllib.request.urlopen(req, timeout=120) as resp:
                ad = parse_ad_page(resp.read().decode("utf-8", "replace"), n)
        except Exception as exc:
            print(f"[{book.code}] {n}: {exc} - skipped", file=sys.stderr, flush=True)
            continue
        if KEEP.search(str(ad.get("Approval Holder / Type Designation", "")) + " " + str(ad["title"])):
            ads.append(ad)
    print(f"[{book.code}] {len(ads)} of {len(numbers)} found ADs apply to the listed types", flush=True)
    if not ads:
        raise RuntimeError(f"[{book.code}] no ADs found - site layout changed?")
    (folder / "index.json").write_text(json.dumps(ads, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder


def parse_ad_book(folder: Path, book: Book) -> ParsedBook:
    ads = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    ads.sort(key=lambda a: a.get("Issue date", ""), reverse=True)
    dates = sorted(a.get("Issue date", "") for a in ads if a.get("Issue date"))
    parsed = ParsedBook(code=book.code, source_title=book.title, pub_time=f"{dates[-1]}T00:00:00Z" if dates else "")
    for n, a in enumerate(ads, 1):
        types = str(a.get("Approval Holder / Type Designation", "")).replace("\n", ", ")
        lines = [f"AD {a['number']}: {a['title']}"]
        lines += [f"{k}: {a[k]}" for k in FIELDS[1:] if a.get(k) and k != "Download attachments:"]
        lines += [f"Dokument: {SITE}/ad/{a['number']}"] + [f"PDF: {p}" for p in a.get("pdf", [])]
        parsed.rules.append(Rule(
            erules_id=f"AD-{a['number']}", book=book.code, seq=n, title=f"AD {a['number']} {a['title']}",
            ref=a["number"], heading=a["title"], content_type="AD", content_type_full=TYPE_FULL["AD"],
            parent_ir="", regulatory_source=str(a.get("Supersedure", "")), applicability_date=str(a.get(
                "Effective date", "")), entry_into_force_date=str(a.get("Issue date", "")),
            domain="Continuing airworthiness", keywords=f"airworthiness directive AD {types}",
            regulated_entity=types, regulatory_subject="", icao_reference="",
            breadcrumb=" > ".join([book.title, types[:120]]), text="\n".join(lines)))
    return parsed
