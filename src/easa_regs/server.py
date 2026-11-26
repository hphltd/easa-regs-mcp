"""MCP server exposing EASA Easy Access Rules (Aircrew / Part-FCL, Air OPS, SERA).

Run:
    easa-regs-mcp                  # stdio (Claude Desktop, Claude Code, Cursor)
    easa-regs-mcp --http --port 8000   # streamable HTTP at /mcp (hosted)
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import time
from functools import lru_cache
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from . import db
from .fetch import download_index
from .sources import ATTRIBUTION, BOOKS, DISCLAIMER

INSTRUCTIONS = f"""\
Search and quote the EASA Easy Access Rules (EU aviation regulations): Aircrew (Part-FCL, MED, ARA/ORA, DTO), \
Air Operations (ORO, CAT, NCO, NCC, SPO, SPA), SERA, Sailplanes (SFCL/SAO), Balloons (BFCL/BOP), \
Continuing Airworthiness (Part-M/ML/145/CAMO), Initial Airworthiness (Part 21 incl. POA/DOA, Part 21 Light), \
Information Security (Part-IS), Occurrence Reporting (Regulation 376/2014, 2015/1018), the EASA type-certificate \
data sheets (TCDS) of the HPH, Stemme TSA-M and Glasflügel types and the EASA airworthiness directives (AD) for \
them, a catalogue of the current ÚCL and EASA forms \
(book FORMS: number, revision, publication date, link), the legal status of the EU acts cited anywhere in the \
index (book EU_STATUS: in force / repealed, end of validity, repealed by - check it before citing an older EU \
regulation), Czech laws and decrees with their status from e-Sbírka (book CZ_LAW, type CZ: e.g. 49/1997 Sb., \
108/1997 Sb., 262/2006 Sb.; the overview rule '<number> Sb.' states whether the act is in force or repealed \
and by which act), AMC-20, CS-22 \
(sailplanes, Amendment 3), JAR-22 (Amendment 6, 2001, where the \
index includes it), EASA Special Conditions / ESF / \
deviations / Certification Memoranda for CS-22, the Basic Regulation, UAS (drones) and Aerodromes.
Also Czech national documents of the Úřad pro civilní letectví (ÚCL, Czech CAA): its directives (book UCL_SM, \
type SM: CAA-TI, CAA-ST, CAA/S-SP, ÚCL-2xx) and advisory circulars (book UCL_PO, type PO: PO/ST, PO/TI to the \
national airworthiness code L8/A, Part M/ML/145, PO-SL), and the Czech aviation regulations of the L series \
(book CZ_L, type L: L 1-L 19, L 8/A, L 14H, L 4444, L 8168, L Frazeologie - mostly the ICAO Annexes and Docs in \
Czech, one rule per chapter, e.g. "L 8 Část IIIB Hlava 2", "L 2 Hlava 3"; get_easa_rule("L 8/A") lists the \
chapters). These are in Czech: search them with Czech words (e.g. "zkušební lety", "prodloužení platnosti OLZ", \
"minima VMC") or their reference (e.g. "CAA-TI-010-n/99", "PO/ST-20-6", "L 2 Hlava 4").
Queries for the EASA books work best in English (the rules are in English); common German terms and \
abbreviations are understood.

How to answer regulatory questions with these tools:
1. Use search_easa_rules to find candidates (natural language or a rule reference such as "FCL.740").
2. Always call get_easa_rule on the rules you rely on and quote the relevant sub-paragraph verbatim.
3. Cite every statement with the rule reference (e.g. "FCL.740(b)(1)") and the book.
4. Distinguish legal force: IR = Implementing Rule (binding), AMC = Acceptable Means of Compliance \
(presumption of compliance, not binding), GM = Guidance Material (explanatory only), CS = Certification Specification \
(airworthiness code, binding once part of a product's certification basis), SC = Special Condition and \
ESF = Equivalent Safety Finding (apply to the certification basis of the project/product they were issued for), \
DEV = Deviation, CM = Certification Memorandum (EASA guidance, not binding), \
JAR = JAR-22 requirement (superseded by CS-22 in 2003; still binding where a type's certification basis \
names JAR-22 - compare with the CS 22 paragraph of the same number), \
SM = Směrnice ÚCL (Czech CAA directive: its procedures and the requirements it applies under Czech law and the \
EU rules it implements), PO = Poradní oběžník ÚCL (Czech CAA advisory circular, guidance, not binding). Where an \
EU rule applies, it prevails over older national documents - say so if a ÚCL document predates the EU rule. \
L = Letecký předpis řady L (Czech national regulation under Act 49/1997 Coll.; where EU rules such as SERA, \
Part-FCL or Part 21 apply, the L regulation applies only to what they leave to national law, e.g. Annex I \
aircraft under L 8/A).
5. Check the related AMC/GM listed by get_easa_rule - they often contain the practical detail. Long ÚCL documents \
are split into parts '<ref> (část N)'; the document rule lists its parts.
6. If the rules do not answer the question, say so. Other national rules (e.g. LBA/DFS, NfL, the AIP ČR, \
Czech acts not in CZ_LAW) and operator manuals are NOT covered.
{DISCLAIMER}"""

mcp = FastMCP("easa-regs", instructions=INSTRUCTIONS)
READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

BookCode = Literal["AIRCREW", "AIROPS", "SERA", "SAILPLANES", "BALLOONS", "CONTAIR", "BASIC", "UAS", "AERODROMES",
                   "INITAIR", "INFOSEC", "AMC20", "CS22", "SC22", "JAR22", "OCCURRENCE", "TCDS", "AD", "FORMS", "UCL_SM",
                   "UCL_PO", "CZ_L", "CZ_LAW", "EU_STATUS"]
BOOK_HELP = ("AIRCREW (Part-FCL/MED/CC/ARA/ORA/DTO), AIROPS (ORO/CAT/NCO/NCC/SPO/SPA/IAM), SERA (rules of the air), "
             "SAILPLANES (Part-SFCL/SAO), BALLOONS (Part-BFCL/BOP), CONTAIR (Part-M/ML/145/CAMO/CAO), "
             "BASIC (Basic Regulation 2018/1139), UAS (drones), AERODROMES, "
             "OCCURRENCE (occurrence reporting: Regulation 376/2014 and the list of occurrences in 2015/1018, with GM), "
             "TCDS (EASA type-certificate data sheets: EASA.A.030 Glasflügel 304, A.628 TwinShark, A.442 VSO 10, "
             "A.143 Stemme TSA-M, A.241 Glasflügel sailplanes; one rule per model section, e.g. 'EASA.A.030 Section D'), "
             "AD (EASA airworthiness directives for the TCDS types: number, dates, affected types, SB, remarks - "
             "ref is the AD number, e.g. '2018-0207-E'), "
             "FORMS (catalogue of the current ÚCL and EASA forms: number, revision, date, link - e.g. "
             "'CAA/F-ST-129-n/07' = EASA Form 20b, 'FO.CERT.00037' = former EASA Form 37), "
             "INITAIR (Part 21: certification, design and production organisations, Part 21 Light; Reg. 748/2012), "
             "INFOSEC (Part-IS: information security, Regs 2023/203 and 2022/1645), "
             "AMC20 (AMC-20 general AMC for airworthiness of products, parts and appliances, e.g. AMC 20-29), "
             "CS22 (CS-22 sailplanes and powered sailplanes, Amendment 3), "
             "SC22 (EASA Special Conditions, ESF, deviations and CMs for CS-22, e.g. SC-22.2014-01 electric propulsion), "
             "JAR22 (JAR-22 sailplanes and powered sailplanes, Amendment 6 2001, superseded by CS-22, e.g. JAR 22.143), "
             "UCL_SM (Směrnice ÚCL: Czech CAA directives, in Czech, e.g. CAA-TI-010-n/99 zkušební lety), "
             "UCL_PO (Poradní oběžníky ÚCL: Czech CAA advisory circulars, in Czech, e.g. PO/ST-20-6 to L8/A), "
             "CZ_L (Letecké předpisy řady L: Czech aviation regulations L 1-L 19, L 8/A, L 4444, L 8168, in Czech), "
             "CZ_LAW (Czech laws and decrees from e-Sbírka with status - in force / repealed when and by what: "
             "49/1997 Sb. civil aviation, 108/1997 Sb., 262/2006 Sb. labour code, 133/1985 Sb. fire protection, "
             "250/2021 Sb. (replaced 50/1978 Sb.), 505/1990 Sb. metrology, 90/2012 Sb. (513/1991 Sb. repealed), "
             "171/2023 Sb. whistleblowers; one rule per section, e.g. '49/1997 Sb. § 2'), "
             "EU_STATUS (status of the EU acts cited in the index: in force or not, end of validity, repealed by - "
             "ref is the act number, e.g. '1702/2003', '2018/1139')")
ContentType = Literal["IR", "AMC", "GM", "CS", "SC", "ESF", "DEV", "CM", "JAR", "TCDS", "AD", "FORM", "SM", "PO", "L",
                      "CZ", "EU"]
CZLAW_DISCLAIMER = ("Informativní znění ze systému e-Sbírka (https://e-sbirka.gov.cz). Závazné je znění vyhlášené ve "
                    "Sbírce zákonů; ověřte stav a účinnost k datu, které vás zajímá.")
UCL_DISCLAIMER = ("Neoficiální přepis dokumentu ÚCL (Úřad pro civilní letectví) pouze pro informaci, text vytažen "
                  "z PDF. Závazné je pouze znění zveřejněné ÚCL na https://www.caa.gov.cz/ - před rozhodnutím "
                  "ověřte aktuální verzi dokumentu.")
L_DISCLAIMER = ("Neoficiální přepis leteckého předpisu řady L pouze pro informaci, text vytažen z PDF zveřejněného "
                "Leteckou informační službou ŘLP ČR (https://aim.rlp.cz/predpisy/). Autentické je pouze znění "
                "zveřejněné v tištěné podobě - před rozhodnutím ověřte platné znění a změny.")


@lru_cache(maxsize=1)
def _con() -> sqlite3.Connection:
    path = db.db_path()
    # installed copies (not a repo checkout, no EASA_REGS_DB override) refresh the prebuilt index weekly
    managed = path == db.DEFAULT_DB and not db._is_checkout()
    if managed and path.exists() and time.time() - path.stat().st_mtime > 7 * 86400:
        try:
            download_index(path)
        except Exception as exc:
            print(f"Index refresh failed, using existing copy: {exc}", file=sys.stderr)
            os.utime(path)  # don't retry on every start
    if not path.exists():
        try:
            download_index(path)
        except Exception as exc:  # offline, no release yet, ...
            raise RuntimeError(
                f"Index not found at {path} and download failed ({exc}). Build it locally with "
                "`easa-regs-fetch && easa-regs-build`, or run `easa-regs-fetch --index`."
            ) from exc
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


@mcp.tool(title="Search EASA rules", annotations=READ_ONLY, structured_output=False)
def search_easa_rules(
    query: Annotated[str, Field(description="Natural-language question, keywords or a rule reference, "
                                            "e.g. 'SEP class rating revalidation', 'FCL.740', 'VFR minima class G'")],
    book: Annotated[BookCode | None, Field(description="Restrict to one book: " + BOOK_HELP)] = None,
    content_type: Annotated[ContentType | None, Field(description="Restrict to IR, AMC, GM or CS "
                                                                  "(SM / PO for ÚCL directives / advisory circulars, "
                                                                  "L for the Czech L series)")] = None,
    limit: Annotated[int, Field(ge=1, le=25)] = 8,
) -> dict:
    """Full-text search across EASA Easy Access Rules. Returns ranked rules with reference, type,
    location in the regulation and a matching snippet. Use get_easa_rule to read the full text."""
    hits = db.search(_con(), query, book=book, content_type=content_type, limit=limit)
    return {
        "query": query,
        "results": hits,
        "note": "Snippets are partial. Read the full rule with get_easa_rule before answering." if hits
        else "No match. Try other wording, a rule reference, or drop the book/type filter.",
    }


def _document_url(text: str) -> str:
    """PDF-based rules start with 'Document: <url>' / 'Dokument: <url>' in their first lines."""
    m = re.search(r"^(?:Document|Dokument): (\S+)", text[:2000], re.M)
    return m.group(1) if m else ""


@mcp.tool(title="Get EASA rule", annotations=READ_ONLY, structured_output=False)
def get_easa_rule(
    ref: Annotated[str, Field(description="Rule reference or title, e.g. 'FCL.740', 'AMC1 FCL.740(b)(1)', "
                                          "'SERA.5005', 'NCO.OP.110', or an ERulesId like 'ERULES-1963177438-9910'")],
    book: Annotated[BookCode | None, Field(description="Disambiguate when the same reference exists in "
                                                       "several books (e.g. 'Article 2')")] = None,
    include_related: Annotated[bool, Field(description="Also list the parent IR and linked AMC/GM")] = True,
    max_chars: Annotated[int, Field(ge=500, le=60000)] = 15000,
) -> dict:
    """Return the full text of one EASA rule (IR, AMC, GM or CS) with metadata, a citation string and
    its related AMC/GM. If the reference is ambiguous, returns the candidates instead."""
    con = _con()
    rows = db.find_rule(con, ref, book=book)
    if not rows:
        hits = db.search(con, ref, book=book, limit=5) or db.nearest_refs(con, ref, book=book)
        return {"found": False, "message": f"No rule matches {ref!r}. Try search_easa_rules.", "did_you_mean": hits}
    exact = [r for r in rows if r["ref_norm"] == db.norm_ref(ref)] or rows
    superseded = []
    if not book:
        current = db.drop_superseded(exact)
        superseded = [r for r in exact if r not in current]
        exact = current
    books = {r["book"] for r in exact}
    if len(books) > 1 and not book:
        return {
            "found": False,
            "message": f"{ref!r} exists in several books - pass book=...",
            "candidates": [db._summary(r) for r in exact],
        }
    row = exact[0]
    text = row["text"] or ""
    truncated = len(text) > max_chars
    out = {
        "found": True,
        "ref": row["ref"],
        "title": row["title"],
        "type": row["content_type"],
        "type_full": row["content_type_full"],
        "book": row["book"],
        "location": row["breadcrumb"],
        "regulatory_source": row["regulatory_source"],
        "applicability_date": row["applicability_date"],
        "entry_into_force_date": row["entry_into_force_date"],
        "regulated_entity": row["regulated_entity"],
        "icao_reference": row["icao_reference"],
        "erules_id": row["erules_id"],
        "text": text[:max_chars] + ("\n[... truncated - raise max_chars]" if truncated else ""),
        "citation": db.citation(con, row),
        "source_url": _document_url(text) or (db.book_info(con, row["book"]) or {}).get("landing_page", ""),
        "disclaimer": UCL_DISCLAIMER if row["book"] in db.UCL_BOOKS else L_DISCLAIMER if row["book"] == "CZ_L"
        else CZLAW_DISCLAIMER if row["book"] == "CZ_LAW" else DISCLAIMER,
    }
    if superseded:
        out["superseded_versions"] = [{"ref": r["ref"], "book": r["book"], "title": r["title"]} for r in superseded]
        out["note"] = (f"Current text from {row['book']}; the older version in "
                       f"{', '.join(sorted({r['book'] for r in superseded}))} is superseded "
                       "(read it with book=... if you need it).")
    if len(rows) > 1:
        out["other_matches"] = [{"ref": r["ref"], "title": r["title"], "type": r["content_type"]}
                                for r in rows[1:6] if r["id"] != row["id"]]
    if include_related:
        out["related"] = db.related(con, row)
    return out


@mcp.tool(title="Browse EASA table of contents", annotations=READ_ONLY, structured_output=False)
def browse_easa_toc(
    book: Annotated[BookCode, Field(description=BOOK_HELP)],
    section_contains: Annotated[str | None, Field(description="Filter sections by text, e.g. 'SUBPART H', "
                                                              "'class and type ratings', 'NCO'")] = None,
    list_rules: Annotated[bool, Field(description="List the rules of the matching sections (max 150)")] = True,
) -> dict:
    """Show the structure of a book (sections with IR/AMC/GM counts). Use it to orient yourself or to list
    every rule in one subpart, e.g. all of Part-FCL Subpart H."""
    con = _con()
    sections = db.toc(con, book, section_contains)
    out: dict = {"book": book, "sections": sections}
    if list_rules and section_contains and sections:
        rules: list[dict] = []
        for sec in sections:
            if len(rules) >= 150:
                out["note"] = "Rule list truncated - narrow section_contains."
                break
            for r in db.section_rules(con, book, sec["breadcrumb"], limit=150 - len(rules)):
                rules.append({**r, "section": sec["breadcrumb"].split(" > ")[-1]})
        out["rules"] = rules
    elif not section_contains:
        out["hint"] = "Pass section_contains (e.g. 'SUBPART H') to list the rules of a section."
    return out


@mcp.tool(title="List indexed EASA books", annotations=READ_ONLY, structured_output=False)
def list_easa_sources() -> dict:
    """List the indexed Easy Access Rules books with their publication date, so answers can state
    which revision they are based on."""
    con = _con()
    rows = [dict(r) for r in con.execute("SELECT code, title, pub_time, landing_page, n_rules, indexed_at FROM books")]
    return {"books": rows, "disclaimer": DISCLAIMER, "attribution": ATTRIBUTION,
            "not_covered": "National rules other than the ÚCL directives and advisory circulars, the Czech L "
                           "series and the Czech acts in CZ_LAW (LBA, DFS/AIP, NfL, AIP ČR, other Czech acts), "
                           "ICAO documents in English, "
                           "operator manuals, "
                           "Basic Regulation (EU) 2018/1139 unless reproduced in a book."}


@mcp.resource("easa://disclaimer")
def disclaimer() -> str:
    return f"{DISCLAIMER}\n{ATTRIBUTION}"


LANDING_URL = "https://github.com/hphltd/easa-regs-mcp#install"


@mcp.custom_route("/health", methods=["GET"])
async def health(request):  # noqa: ANN001 - starlette request
    from starlette.responses import JSONResponse

    books = [dict(r) for r in _con().execute("SELECT code, pub_time, n_rules FROM books ORDER BY code")]
    return JSONResponse({"status": "ok", "books": books})


@mcp.custom_route("/", methods=["GET"])
async def root(request):  # noqa: ANN001
    from starlette.responses import HTMLResponse

    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>EASA Part 21 HPH - MCP</title>"
        "<body style='font-family:system-ui;max-width:640px;margin:15vh auto;padding:0 20px;line-height:1.6'>"
        "<h1>EASA Part 21 HPH - MCP server</h1><p>This is the MCP endpoint for Claude and other MCP clients: "
        "<code>/mcp</code>. Add this server's URL ending in <code>/mcp</code> as a custom connector in Claude.</p>"
        f"<p><a href='{LANDING_URL}'>Setup guide</a></p></body>"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="EASA Easy Access Rules MCP server")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP (remote connector) instead of stdio")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = ap.parse_args()
    _con()  # fail fast if the index is missing (downloads the prebuilt index on first start)
    if args.http:
        from mcp.server.transport_security import TransportSecuritySettings

        mcp.settings.host, mcp.settings.port = args.host, args.port
        # stateless JSON responses: every request stands alone, so any instance can answer (hosting-friendly)
        mcp.settings.stateless_http = True
        mcp.settings.json_response = True
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            # public deployment behind a proxy: the Host header is the public domain, not localhost
            allowed = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
            mcp.settings.transport_security = TransportSecuritySettings(
                enable_dns_rebinding_protection=bool(allowed), allowed_hosts=allowed, allowed_origins=[]
            )
        import uvicorn

        # data minimisation: no access log, so the server never records client IPs or request lines
        uvicorn.run(mcp.streamable_http_app(), host=args.host, port=args.port, access_log=False, log_level="warning")
    else:
        mcp.run()


if __name__ == "__main__":
    main()


__all__ = ["mcp", "main", "BOOKS"]
