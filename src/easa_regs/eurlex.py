"""Legal status of EU acts (in force / no longer in force, end of validity, repealed by) from EUR-Lex metadata.

Source: the public SPARQL endpoint of the EU Publications Office (Cellar), which holds the EUR-Lex metadata:
https://publications.europa.eu/webapi/rdf/sparql. One rule per act ('Regulation (EC) No 1702/2003').

Which acts: every EU regulation / directive / decision cited in the texts of the other books of the index (so the
status of each reference found in an EASA rule can be checked), plus SEED below. This book is therefore built
after the others, at build time (it needs the network then); fetch only records the seed list.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from .parse import ParsedBook, Rule
from .sources import Book

SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
TYPE_FULL = {"EU": "Legal status of an EU act (EUR-Lex metadata: in force, end of validity, repealed by)"}
SEED = ["32002R1592", "32003R1702", "32008R0216", "32018R1139", "32012R0748", "32014R1321", "32015R1039",
        "32014R0376", "32015R1018", "32019R0947", "32019R0945", "32011R1178", "32012R0965", "32012R0923",
        "32018R1976", "32018R0395", "32022R1645", "32023R0203", "32003R2042", "32021R0699", "32022R0201"]
KIND = {"R": "Regulation", "L": "Directive", "D": "Decision"}
# 'Regulation (EC) No 1702/2003', 'Commission Regulation (EU) No 748/2012', 'Regulation (EU) 2018/1139',
# 'Implementing Regulation (EU) 2015/1018', 'Directive 2003/42/EC'
_CITE = re.compile(r"\b(Regulation|Directive|Decision)\s*\((EC|EU|EEC|Euratom)\)\s*(?:No\.?\s*)?(\d{1,4})/(\d{2,4})\b"
                   r"|\b(Directive)\s+(\d{2,4})/(\d{1,4})/(EC|EU|EEC)\b")


def celex_of(kind: str, a: str, b: str) -> str | None:
    """Number/year (before 2015: 'No 1702/2003') or year/number (from 2015: '2018/1139') -> CELEX '32003R1702'."""
    letter = {"Regulation": "R", "Directive": "L", "Decision": "D"}[kind]
    if len(a) == 4 and int(a) >= 1950 and (len(b) < 4 or int(a) >= 2015):
        year, num = a, b                       # (EU) 2018/1139
    elif len(b) in (2, 4):
        year, num = (b if len(b) == 4 else ("19" + b if int(b) > 50 else "20" + b)), a
    else:
        return None
    return f"3{year}{letter}{int(num):04d}"


def cited_celex(texts) -> set[str]:
    out = set()
    for t in texts:
        for m in _CITE.finditer(t or ""):
            if m.group(1):
                c = celex_of(m.group(1), m.group(3), m.group(4))
            else:                                  # Directive 2003/42/EC: year/number
                c = celex_of("Directive", m.group(6), m.group(7)) if len(m.group(6)) == 4 else None
            if c:
                out.add(c)
    return out


def _query(q: str) -> list[dict]:
    url = SPARQL + "?" + urllib.parse.urlencode({"query": q, "format": "application/sparql-results+json"})
    req = urllib.request.Request(url, headers={"User-Agent": "easa-regs-mcp"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read())["results"]["bindings"]


def status(celex: list[str]) -> dict[str, dict]:
    """{celex: {title, in_force, end, date, repealed_by: [celex], amended_by_count}} in batches of 80."""
    out: dict[str, dict] = {}
    xs = "<http://www.w3.org/2001/XMLSchema#string>"
    for i in range(0, len(celex), 80):
        values = " ".join(f'"{c}"^^{xs}' for c in celex[i:i + 80])
        rows = _query(f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?celex ?inforce ?end ?date ?title ?title_cs ?rcelex WHERE {{
  VALUES ?celex {{ {values} }}
  ?w cdm:resource_legal_id_celex ?celex .
  OPTIONAL {{ ?w cdm:resource_legal_in-force ?inforce }}
  OPTIONAL {{ ?w cdm:resource_legal_date_end-of-validity ?end }}
  OPTIONAL {{ ?w cdm:work_date_document ?date }}
  OPTIONAL {{ ?e cdm:expression_belongs_to_work ?w ;
                cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
                cdm:expression_title ?title }}
  OPTIONAL {{ ?c cdm:expression_belongs_to_work ?w ;
                cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/CES> ;
                cdm:expression_title ?title_cs }}
  OPTIONAL {{ {{ ?r cdm:resource_legal_repeals_resource_legal ?w }} UNION
             {{ ?r cdm:resource_legal_implicitly_repeals_resource_legal ?w }}
             ?r cdm:resource_legal_id_celex ?rcelex }}
}}""")
        for b in rows:
            c = b["celex"]["value"]
            d = out.setdefault(c, {"title": "", "title_cs": "", "in_force": None, "end": "", "date": "",
                                   "repealed_by": []})
            if "title_cs" in b and not d["title_cs"]:
                d["title_cs"] = re.sub(r"\s+", " ", b["title_cs"]["value"]).strip()
            if "inforce" in b:
                d["in_force"] = b["inforce"]["value"] in ("1", "true")
            if "end" in b:
                d["end"] = b["end"]["value"]
            if "date" in b:
                d["date"] = b["date"]["value"]
            if "title" in b and not d["title"]:
                d["title"] = re.sub(r"\s+", " ", b["title"]["value"]).strip()
            if "rcelex" in b and b["rcelex"]["value"] not in d["repealed_by"]:
                d["repealed_by"].append(b["rcelex"]["value"])
    return out


def short_name(celex: str) -> str:
    """'32003R1702' -> 'Regulation (EC) No 1702/2003'; '32018R1139' -> 'Regulation (EU) 2018/1139'."""
    year, kind, num = int(celex[1:5]), celex[5], int(celex[6:])
    name = KIND.get(kind, kind)
    if year >= 2015:
        return f"{name} (EU) {year}/{num}"
    return f"{name} ({'EU' if year >= 2010 else 'EC'}) No {num}/{year}"


def fetch_book(book: Book, raw_dir: Path) -> Path:
    folder = raw_dir / book.code
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.json").write_text(json.dumps({"seed": SEED}), encoding="utf-8")
    return folder


def parse_eurlex_book(folder: Path, book: Book, db_path: Path | None = None) -> ParsedBook:
    seed = json.loads((folder / "index.json").read_text(encoding="utf-8"))["seed"]
    cited: set[str] = set()
    if db_path and db_path.exists():               # acts cited by the books already in the index
        con = sqlite3.connect(db_path)
        cited = cited_celex(t for (t,) in con.execute("SELECT text FROM rules WHERE book != ?", (book.code,)))
        con.close()
    acts = sorted(set(seed) | cited)
    print(f"[{book.code}] status of {len(acts)} EU acts ({len(cited)} cited in the index)", flush=True)
    st = status(acts)
    names = {c: short_name(c) for c in set(acts) | {r for d in st.values() for r in d["repealed_by"]}}
    parsed = ParsedBook(code=book.code, source_title=book.title, pub_time="")
    for c in acts:
        d = st.get(c)
        if not d:
            continue
        name = names[c]
        num = name.split()[-1]                      # '1702/2003' or '2018/1139'
        if d["in_force"] is True:
            state = "IN FORCE / platí"
        elif d["in_force"] is False:
            state = "NO LONGER IN FORCE / neplatí" + (f" (end of validity {d['end']})" if d["end"] else "")
        else:
            state = "status not stated in EUR-Lex"
        rep = ", ".join(f"{names.get(r, r)} (CELEX {r})" for r in d["repealed_by"])
        lines = [f"{name} (CELEX {c})", f"Title: {d['title']}" if d["title"] else "",
                 f"Název: {d['title_cs']}" if d["title_cs"] else "", f"Status: {state}",
                 f"Date of document: {d['date']}" if d["date"] else "",
                 f"End of validity: {d['end']}" if d["end"] and not d["end"].startswith("9999") else "",
                 f"Repealed / replaced by: {rep}" if rep else "",
                 "Note: amending acts stay formally 'in force' after their amendments were incorporated - read "
                 "the amended act's consolidated version." if d["in_force"] and "amending" in d["title"].lower()
                 else "",
                 f"EUR-Lex: https://eur-lex.europa.eu/legal-content/EN/ALL/?uri=CELEX:{c}"]
        parsed.rules.append(Rule(
            erules_id=f"CELEX-{c}", book=book.code, seq=len(parsed.rules) + 1,
            title=f"{name} - {state}", ref=num, heading=d["title"][:200], content_type="EU",
            content_type_full=TYPE_FULL["EU"], parent_ir="", regulatory_source="",
            applicability_date="", entry_into_force_date=d["date"], domain="EU law status",
            keywords=f"{name} CELEX {c} {'repealed' if rep else ''}", regulated_entity="", regulatory_subject="",
            icao_reference="", breadcrumb=" > ".join([book.title, KIND.get(c[5], c[5])]),
            text="\n".join(x for x in lines if x)))
    if not parsed.rules:
        print(f"[{book.code}] no status returned by {SPARQL}", file=sys.stderr)
    return parsed
