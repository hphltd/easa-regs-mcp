"""Czech laws and decrees from e-Sbírka (the official Collection of Laws, https://e-sbirka.gov.cz) with their status.

e-Sbírka's web front end reads public JSON from /sbr-cache:

    /sbr-cache/dokumenty-sbirky/%2Fsb%2F1997%2F49              metadata of the current (or last) version:
        uplnaCitace, typZneni (AKTUALNI | MINULE), datumUcinnostiZneniOd, datumZruseni, rusiciDokumentSbirky,
        uplnaCitaceSNovelami, eli, novely
    /sbr-cache/dokumenty-sbirky/%2Fsb%2F1997%2F49/fragmenty?cisloStranky=N    the text, one fragment per
        part / chapter / § / paragraph / letter, in reading order (1000 per page, pocetStranek pages)

Rules: one overview per act ('49/1997 Sb.': status, effective date of the version, repeal, amendments) and one
rule per section ('49/1997 Sb. § 2'). The act list is Book.listing ('1997/49', ...). Czech laws are official
works without copyright (§ 3 of Act 121/2000 Coll.); only the version published in the Collection is binding.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .parse import ParsedBook, Rule
from .sources import Book

BASE = "https://e-sbirka.gov.cz"
TYPE_FULL = {"CZ": "Czech law or decree (Sbírka zákonů, e-Sbírka)"}


def _get(path: str):
    from .fetch import UA
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read())
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)


def fetch_book(book: Book, raw_dir: Path) -> Path:
    folder = raw_dir / book.code
    folder.mkdir(parents=True, exist_ok=True)
    acts = []
    for act in book.listing:                       # '1997/49'
        key = urllib.parse.quote(f"/sb/{act}", safe="")
        try:
            meta = _get(f"/sbr-cache/dokumenty-sbirky/{key}")
            frags, page, pages = [], 0, 1
            while page < pages:
                data = _get(f"/sbr-cache/dokumenty-sbirky/{key}/fragmenty?cisloStranky={page}")
                pages = data.get("pocetStranek", 1)
                frags += [{k: f.get(k) for k in ("kodTypuFragmentu", "hloubka", "xhtml", "eli", "jeUcinny")}
                          for f in data.get("seznam", [])]
                page += 1
            acts.append({"act": act, "meta": meta, "fragments": frags})
            print(f"[{book.code}] {meta.get('kodDokumentuSbirky', act)}: {meta.get('typZneni')}, "
                  f"{len(frags)} fragments", flush=True)
        except Exception as exc:
            print(f"[{book.code}] {act}: {exc} - skipped", file=sys.stderr, flush=True)
    if not acts:
        raise RuntimeError(f"[{book.code}] nothing fetched from e-Sbírka")
    (folder / "acts.json").write_text(json.dumps(acts, ensure_ascii=False), encoding="utf-8")
    return folder


def _text(xhtml: str | None) -> str:
    t = re.sub(r"<sup>[^<]*</sup>\)?", "", xhtml or "")          # footnote markers
    t = re.sub(r"<br\s*/?>", "\n", t)
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", t))).strip()


def _status(meta: dict) -> tuple[str, str]:
    """('PLATÍ / in force' | 'ZRUŠENO ... / repealed', one-line detail)."""
    if meta.get("datumZruseni") or meta.get("typZneni") == "MINULE":
        by = (meta.get("rusiciDokumentSbirky") or {}).get("kodDokumentuSbirky", "")
        when = meta.get("datumZruseni", "")
        return (f"ZRUŠENO / repealed{(' k ' + when) if when else ''}" + (f", zrušil {by}" if by else ""),
                f"Poslední znění účinné {meta.get('datumUcinnostiZneniOd', '?')} až {meta.get('datumUcinnostiZneniDo', '?')}")
    if meta.get("nikdyNebylUcinny"):
        return "NIKDY NEBYL ÚČINNÝ / never in effect", ""
    return "PLATÍ / in force", f"Aktuální znění účinné od {meta.get('datumUcinnostiZneniOd', '?')}"


def act_rules(book: Book, act: dict) -> list[Rule]:
    meta, frags = act["meta"], act["fragments"]
    code = meta.get("kodDokumentuSbirky") or act["act"]           # '49/1997 Sb.'
    name = meta.get("uplnaCitace") or code
    state, detail = _status(meta)
    eli = BASE + meta.get("staleUrl", f"/sb/{act['act']}")
    common = dict(book=book.code, content_type="CZ", content_type_full=TYPE_FULL["CZ"], applicability_date="",
                  entry_into_force_date=meta.get("datumUcinnostiZneniOd", ""), domain="Czech law",
                  regulatory_source=state, regulated_entity="", regulatory_subject="", icao_reference="")

    # sections: from each 'Paragraf' to the next; parts/chapters ('Cast', 'Hlava', 'Dil', 'Oddil') give the crumbs
    sections: list[dict] = []                    # {label: '§ 2', depth, crumb, title, lines}
    crumbs: dict[int, str] = {}
    for f in frags:
        kind, depth, text = f.get("kodTypuFragmentu") or "", f.get("hloubka") or 0, _text(f.get("xhtml"))
        if kind.startswith(("Virtual", "Prefix")) or not text:
            continue
        if kind in ("Cast", "Hlava", "Dil", "Oddil", "Pododdil"):
            crumbs = {d: c for d, c in crumbs.items() if d < depth}
            crumbs[depth] = text
            continue
        if kind.startswith("Nadpis"):
            s = sections[-1] if sections else None
            if s is not None and not s["lines"] and depth == s["depth"] + 1:
                s["title"] = f"{s['title']} {text}".strip()        # 'Předmět úpravy' right under '§ 1'
            else:                                                  # group heading: 'ZÁKLADNÍ USTANOVENÍ'
                crumbs = {d: c for d, c in crumbs.items() if d < depth}
                crumbs[depth] = text
            continue
        if kind == "Paragraf":
            sections.append({"label": text, "depth": depth, "title": "", "lines": [],
                             "crumb": " > ".join(crumbs[d] for d in sorted(crumbs) if d < depth)})
            continue
        if sections:
            sections[-1]["lines"].append(text)

    rules = [Rule(erules_id=f"CZLAW-{code}", seq=0, title=f"{code} {meta.get('nazev', '')} - {state}".strip(),
                  ref=code, heading=meta.get("nazev", ""), parent_ir="",
                  keywords=f"{code} {meta.get('zkracenaCitace', '')}", breadcrumb=" > ".join([book.title, name]),
                  text="\n".join(x for x in [
                      name, f"Stav / status: {state}", detail,
                      f"Účinnost od / effective from: {meta.get('datumUcinnostiOd', '')}",
                      f"Ve znění / as amended: {meta.get('uplnaCitaceSNovelami', '')}"
                      if meta.get("uplnaCitaceSNovelami") else "",
                      f"e-Sbírka: {eli}", f"Dokument: {eli}",
                      "Paragrafy / sections: " + ", ".join(s["label"] for s in sections[:400])] if x),
                  **common)]
    seen: dict[str, int] = {}
    for s in sections:
        if not s["lines"]:
            continue
        ref = f"{code} {s['label']}"
        seen[ref] = seen.get(ref, 0) + 1
        if seen[ref] > 1:                             # '§ 1' of an amending part etc.
            ref = f"{ref} ({seen[ref]})"
        rules.append(Rule(erules_id=f"CZLAW-{ref}", seq=0, title=f"{ref} {s['title']}".strip(), ref=ref,
                          heading=s["title"], parent_ir=rules[0].title, keywords=code,
                          breadcrumb=" > ".join(x for x in (book.title, name, s["crumb"]) if x),
                          text=f"{name} - {state}\n{s['label']} {s['title']}\n\n" + "\n".join(s["lines"]),
                          **common))
    return rules


def parse_czlaw_book(folder: Path, book: Book) -> ParsedBook:
    acts = json.loads((folder / "acts.json").read_text(encoding="utf-8"))
    dates = sorted(a["meta"].get("datumUcinnostiZneniOd", "") for a in acts if a["meta"].get("typZneni") == "AKTUALNI")
    parsed = ParsedBook(code=book.code, source_title=book.title, pub_time=f"{dates[-1]}T00:00:00Z" if dates else "")
    for a in acts:
        parsed.rules += act_rules(book, a)
    for n, r in enumerate(parsed.rules, 1):
        r.seq = n
    return parsed
