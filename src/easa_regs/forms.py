"""Catalogue of the current ÚCL and EASA forms: number, title, revision, publication date and file link.

Answers "is this the current issue of the form?" - the form contents are not indexed.

ÚCL:  form pages under https://www.caa.gov.cz/dokumenty/formulare/ (Book.listing, sections like 'Formuláře odboru
      technického'); each link is one form file (.doc/.docx/.dotx/.pdf/.xls). The form code is in the link text
      ('Povolení k letu EASA FORM 20b (CAA/F-ST-129-n/07)'), the revision in the file name ('Form_20b_EASA_Zm_3.dotx')
      and the upload month in the url (/wp-content/uploads/2023/10/...).
EASA: https://www.easa.europa.eu/en/document-library/application-forms - a table with date, title, form number
      (EASA Form 51, FO.CERT.00037 - formerly 'EASA Form 37') and the file.

Only listing pages are fetched (no form files), so the book is small and quick to refresh.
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

EASA_FORMS = "https://www.easa.europa.eu/en/document-library/application-forms"
EXTS = (".pdf", ".doc", ".docx", ".dotx", ".dot", ".xls", ".xlsx", ".odt", ".rtf")
GENERIC = {"word", "pdf", "doc", "docx", "excel", "xls", "xlsx", "odt", "ke stažení", "zde", "stáhnout"}
TYPE_FULL = {"FORM": "Form (catalogue entry: number, revision, date and link to the current file)"}
# former EASA numbers still in use for the FO.CERT application forms
EASA_ALIASES = {"FO.CERT.00037": "EASA Form 37", "FO.CERT.00031": "EASA Form 31", "FO.CERT.00030": "EASA Form 30",
                "FO.CERT.00032": "EASA Form 32", "FO.CERT.00033": "EASA Form 33", "FO.CERT.00034": "EASA Form 34"}


def _get(url: str) -> str:
    from .fetch import UA
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read().decode("utf-8", "replace")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def revision(filename: str) -> str:
    """'Form_20b_EASA_Zm_3.dotx' -> 'změna 3'; 'CAA-F-ST-125-n-07-rev.-3.docx' -> 'rev. 3'; 'iss-2' -> 'issue 2'."""
    f = urllib.parse.unquote(filename)
    for rx, label in ((r"(?:zm[eě]na|zm)[-_. c]*\.?[-_ ]*(\d+)", "změna"), (r"rev[-_. ]*(\d+)", "rev."),
                      (r"(?:issue|iss)[-_. ]*(\d+)", "issue"), (r"vyd[aá]n[ií][-_. ]*(\d+)", "vydání")):
        m = re.search(rx, f, re.I)
        if m:
            return f"{label} {int(m.group(1))}"
    m = re.search(r"CAA-F-[A-Z]+-\d+-(\d+)-\d{2}", f)          # CAA-F-ST-086-0-05.doc: issue in the code
    return f"vydání {m.group(1)}" if m else ""


def ucl_forms(pages: tuple[str, ...]) -> list[dict]:
    from .ucl import _Listing

    out, seen = [], set()
    for page_url in pages:
        try:
            page = _get(page_url)
        except Exception as exc:
            print(f"[FORMS] {page_url}: {exc} - skipped", file=sys.stderr, flush=True)
            continue
        p = _Listing(EXTS)
        p.feed(page)
        for e in p.entries:
            url = urllib.parse.urljoin(page_url, e["href"]).split("?")[0]
            if url in seen:
                continue
            seen.add(url)
            text = _clean(" ".join(e["text"])).replace("﻿", "")
            fname = url.rsplit("/", 1)[-1]
            if text.lower() in GENERIC and out:              # 'word' / 'pdf' variant of the previous form
                prev = out[-1]
                text = f"{prev['title'].split(' [')[0]} [{text}]"
            code = re.search(r"CAA\s*/?\s*F\s*-\s*(?:[A-Z]+\s*-\s*)?\d+[\w/.-]*", text) or \
                re.search(r"\b[A-Z]{2,4}-F-\d+[\w.-]*", text) or \
                re.search(r"CAA-F-[A-Z]+-\d+(?:-[\w]+)*", urllib.parse.unquote(fname))
            ref = re.sub(r"\s+", "", code.group(0)).rstrip(".-)") if code else ""
            easa = re.search(r"EASA\s*FORM\s*([\w-]+)", text, re.I)
            m = re.search(r"/uploads/(\d{4})/(\d{2})/", url)
            out.append({"source": "ÚCL", "ref": ref or text[:80], "title": text, "easa_form": easa.group(1) if easa
                        else "", "section": e["section"], "file": urllib.parse.unquote(fname), "url": url,
                        "date": f"{m.group(1)}-{m.group(2)}" if m else "", "revision": revision(fname),
                        "page": page_url})
    return out


def easa_forms() -> list[dict]:
    page = _get(EASA_FORMS)
    out = []
    for row in re.findall(r"<tr.*?</tr>", page, re.S):
        num = re.search(r'href="/en/document-library/application-forms/[^"]+"[^>]*>([^<]+)<', row)
        files = re.findall(r'href="(/en/downloads/\d+/en)"[^>]*title="([^"]+)"[^>]*>([^<]*)<', row)
        cells = [_clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if not num or not files:
            continue
        date = next((c for c in cells if re.fullmatch(r"\d{2}/\d{2}/\d{4}", c)), "")
        number = _clean(num.group(1))
        title = next((c for c in cells if c and c != date and c != number and "view" not in c.lower()
                      and not c.startswith("[")), "")
        iso = f"{date[6:]}-{date[3:5]}-{date[:2]}" if date else ""
        href, fname, _ = files[0]
        out.append({"source": "EASA", "ref": number, "title": title, "easa_form": EASA_ALIASES.get(number, ""),
                    "section": "EASA Application Forms", "file": fname, "url": "https://www.easa.europa.eu" + href,
                    "date": iso, "revision": "", "page": EASA_FORMS,
                    "other_files": [f"{t} ({n})" for _, n, t in files[1:]]})
    return out


def fetch_book(book: Book, raw_dir: Path, download=None) -> Path:
    folder = raw_dir / book.code
    folder.mkdir(parents=True, exist_ok=True)
    items = ucl_forms(book.listing)
    try:
        items += easa_forms()
    except Exception as exc:
        print(f"[{book.code}] EASA forms: {exc} - skipped", file=sys.stderr, flush=True)
    if not items:
        raise RuntimeError(f"[{book.code}] no forms found - page layout changed?")
    print(f"[{book.code}] {sum(i['source'] == 'ÚCL' for i in items)} ÚCL forms, "
          f"{sum(i['source'] == 'EASA' for i in items)} EASA forms", flush=True)
    (folder / "index.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder


def parse_forms_book(folder: Path, book: Book) -> ParsedBook:
    items = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    dates = sorted(i["date"] for i in items if i["date"])
    parsed = ParsedBook(code=book.code, source_title=book.title,
                        pub_time=(dates[-1] + ("-01" if len(dates[-1]) == 7 else "") + "T00:00:00Z") if dates else "")
    seen: dict[str, int] = {}
    for i in items:
        ref = i["ref"]
        seen[ref] = seen.get(ref, 0) + 1
        if seen[ref] > 1:
            ref = f"{ref} ({seen[ref]})"
        alias = f"EASA Form {i['easa_form']}" if i["easa_form"] and not i["easa_form"].startswith("EASA") \
            else i["easa_form"]
        title = f"{ref} {i['title']}" if i["source"] == "EASA" else i["title"]
        lines = [f"Formulář / form: {title}", f"Vydavatel / issued by: {i['source']}",
                 f"Označení / number: {i['ref']}" + (f" (= {alias})" if alias else ""),
                 f"Změna / revision: {i['revision'] or 'neuvedena v názvu souboru / not shown in the file name'}",
                 f"Zveřejněno / published: {i['date'] or 'neuvedeno'}",
                 f"Soubor / file: {i['file']}", f"Dokument: {i['url']}", f"Zdroj: {i['page']} ({i['section']})"]
        if i.get("other_files"):
            lines.append("Další soubory: " + "; ".join(i["other_files"]))
        lines.append("Toto je aktuální soubor zveřejněný vydavatelem k datu sestavení indexu. / This is the file "
                     "currently published by the issuer at index build time.")
        parsed.rules.append(Rule(
            erules_id=f"FORM-{i['source'][0]}-{re.sub(r'[^A-Za-z0-9]+', '', ref)}", book=book.code, seq=0,
            title=title, ref=ref, heading=i["title"], content_type="FORM", content_type_full=TYPE_FULL["FORM"],
            parent_ir="", regulatory_source=i["revision"], applicability_date="", entry_into_force_date=i["date"],
            domain="Forms", keywords=" ".join(x for x in (alias, i["easa_form"], i["section"]) if x),
            regulated_entity="", regulatory_subject="", icao_reference="",
            breadcrumb=" > ".join([book.title, i["source"], i["section"]]), text="\n".join(lines)))
    for n, r in enumerate(parsed.rules, 1):
        r.seq = n
    return parsed
