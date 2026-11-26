"""Offline tests for the TCDS, AD, forms, EUR-Lex status and e-Sbírka books (no network)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from easa_regs import db
from easa_regs.ad import parse_ad_page
from easa_regs.czlaw import act_rules
from easa_regs.eurlex import celex_of, cited_celex, short_name
from easa_regs.forms import revision
from easa_regs.sources import BOOKS
from easa_regs.tcds import parse_type_page, split_sections

REAL_DB = Path(__file__).resolve().parents[1] / "data" / "easa_regs.sqlite"


@pytest.mark.parametrize("kind,a,b,celex", [
    ("Regulation", "1702", "2003", "32003R1702"), ("Regulation", "2018", "1139", "32018R1139"),
    ("Regulation", "216", "2008", "32008R0216"), ("Regulation", "2015", "1018", "32015R1018"),
])
def test_celex_of(kind, a, b, celex):
    assert celex_of(kind, a, b) == celex


def test_cited_celex_and_short_name():
    text = "as amended by Commission Regulation (EU) No 748/2012 and Regulation (EU) 2018/1139; Directive 2003/42/EC"
    assert cited_celex([text]) == {"32012R0748", "32018R1139", "32003L0042"}
    assert short_name("32003R1702") == "Regulation (EC) No 1702/2003"
    assert short_name("32018R1139") == "Regulation (EU) 2018/1139"


@pytest.mark.parametrize("fname,rev", [
    ("Form_20b_EASA_Zm_3.dotx", "změna 3"), ("CAA-F-ST-125-n-07-rev.-3.docx", "rev. 3"),
    ("Form-15b_CAA-F-ST-119-n-05_zmena-c.-6.dotx", "změna 6"), ("CAA-F-ST-086-0-05.doc", "vydání 0"),
    ("Form_51_EASA.doc", ""),
])
def test_form_revision(fname, rev):
    assert revision(fname) == rev


def test_tcds_type_page_and_sections():
    page = ('<h1 class="page-title"><span>EASA.A.030 — HPH Glasfluegel 304</span></h1>'
            '<a href="/en/downloads/7465/en" type="application/pdf; length=1" title="TCDS_EASA.A.030_iss-08.pdf">x</a>')
    t = parse_type_page(page, "https://example.test/a030")
    assert (t.ref, t.title, t.issue, t.url) == ("EASA.A.030", "HPH Glasfluegel 304", "Issue 08",
                                                 "https://www.easa.europa.eu/en/downloads/7465/en")
    body = "\n".join(["CONTENT", "SECTION A: 304 CZ", "SECTION B: 304 S", "", "SECTION A: 304 CZ",
                      "A.I. General", "long text " * 20, "SECTION B: 304 S", "B.I. General", "more text " * 20])
    secs = split_sections(body)
    assert [(s[0], s[1]) for s in secs] == [("", ""), ("A", "304 CZ"), ("B", "304 S")]
    assert "A.I. General" in secs[1][2] and "B.I. General" in secs[2][2]


def test_ad_page():
    page = """<td>2018-0207-E : Equipment / Furnishings – Towing Release Mechanism – Inspection</td>
    <tr><td>Number</td><td>2018-0207-E</td></tr><tr><td>Issue date</td><td>2018-09-19</td></tr>
    <tr><td>Approval Holder<br>/ Type Designation</td><td>HPH SPOL.S R.O.<br>Glasfluegel 304</td></tr>
    <tr><td>Supersedure</td><td>None</td></tr><a href="/blob/EASA_AD_2018_0207_E.pdf/EAD_2018-0207-E_1">pdf</a>
    <p>For help on using this tool, please refer to the help section</p>"""
    ad = parse_ad_page(page, "2018-0207-E")
    assert ad["title"].startswith("Equipment / Furnishings") and ad["Issue date"] == "2018-09-19"
    assert "Glasfluegel 304" in ad["Approval Holder / Type Designation"]
    assert ad["pdf"] == ["https://ad.easa.europa.eu/blob/EASA_AD_2018_0207_E.pdf/EAD_2018-0207-E_1"]


def test_czlaw_rules_and_status():
    meta = {"kodDokumentuSbirky": "50/1978 Sb.", "uplnaCitace": "Vyhláška č. 50/1978 Sb., o odborné způsobilosti",
            "nazev": "o odborné způsobilosti", "typZneni": "MINULE", "datumZruseni": "2022-07-01",
            "rusiciDokumentSbirky": {"kodDokumentuSbirky": "250/2021 Sb."}, "staleUrl": "/sb/1978/50/1982-09-01"}
    frags = [{"kodTypuFragmentu": "Cast", "hloubka": 2, "xhtml": "<var>ČÁST PRVNÍ</var>"},
             {"kodTypuFragmentu": "Paragraf", "hloubka": 3, "xhtml": "<var>§ 1</var>"},
             {"kodTypuFragmentu": "Nadpis_pod", "hloubka": 4, "xhtml": "Předmět úpravy"},
             {"kodTypuFragmentu": "Odstavec_Dc", "hloubka": 4, "xhtml": "<var>(1)</var> Vyhláška stanoví stupně."}]
    rules = act_rules(BOOKS["CZ_LAW"], {"act": "1978/50", "meta": meta, "fragments": frags})
    assert rules[0].ref == "50/1978 Sb." and "ZRUŠENO" in rules[0].title and "250/2021 Sb." in rules[0].text
    assert rules[1].ref == "50/1978 Sb. § 1" and rules[1].title == "50/1978 Sb. § 1 Předmět úpravy"
    assert "ČÁST PRVNÍ" in rules[1].breadcrumb and "(1) Vyhláška stanoví stupně." in rules[1].text


@pytest.mark.parametrize("query,token", [
    ("is 1702/2003 in force", "1702/2003"), ("49/1997 Sb. § 2", "49/1997 Sb. § 2"), ("AD 2018-0207-E", "2018-0207-E"),
    ("EASA.A.030 Section D", "EASA.A.030 Section D"), ("FO.CERT.00037", "FO.CERT.00037"),
])
def test_new_ref_tokens(query, token):
    assert token in [m.group(0) for m in db.REF_TOKEN.finditer(query)]


# ---------------------------------------------------------------- real-data regression (skips without index)

real = pytest.mark.skipif(not REAL_DB.exists(), reason="build the real index first")


@real
@pytest.mark.parametrize("book,minimum", [("OCCURRENCE", 50), ("TCDS", 5), ("AD", 5), ("FORMS", 100),
                                          ("EU_STATUS", 50), ("CZ_LAW", 500)])
def test_real_new_books(book, minimum):
    n = sqlite3.connect(REAL_DB).execute("SELECT COUNT(*) FROM rules WHERE book=?", (book,)).fetchone()[0]
    assert n >= minimum, (book, n)


@real
@pytest.mark.parametrize("book,ref,needle", [
    ("EU_STATUS", "1702/2003", "NO LONGER IN FORCE"), ("CZ_LAW", "50/1978 Sb.", "ZRUŠENO"),
    ("CZ_LAW", "49/1997 Sb.", "PLATÍ"), ("TCDS", "EASA.A.030", "Glasfl"), ("AD", "2018-0207-E", "Towing"),
])
def test_real_status_rules(book, ref, needle):
    row = sqlite3.connect(REAL_DB).execute("SELECT title || text FROM rules WHERE book=? AND ref=?", (book, ref)).fetchone()
    assert row and needle in row[0], (book, ref)
