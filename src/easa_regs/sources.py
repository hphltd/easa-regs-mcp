"""Registry of EASA Easy Access Rules (EAR) books the server knows about.

Each book is published by EASA as a zipped Flat-OPC (Word 2003 XML package)
file that embeds an ``er:document`` table of contents with stable ERulesIds.
Download IDs are the numeric part of https://www.easa.europa.eu/en/downloads/<id>/en
and are taken from the book's landing page.

Some documents are only published as PDF (CS-22 Amendment 3, Special Conditions, ESF, deviations,
Certification Memoranda). Those books have ``kind="pdf"`` and list their documents in ``docs``;
see pdfbook.py for how they are split into rules.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DOWNLOAD_URL = "https://www.easa.europa.eu/en/downloads/{id}/en"


@dataclass(frozen=True)
class PdfDoc:
    ref: str             # citation key, e.g. 'SC-22.2014-01'
    title: str
    content_type: str    # CS | SC | ESF | DEV | CM
    download_id: int
    page: str            # EASA landing page of the document
    issue: str = ""      # e.g. 'Issue 2', 'ED Decision 2021/013/R'
    date: str = ""       # publication date as shown by EASA, ISO yyyy-mm-dd
    file: str = ""       # locally supplied PDF (no download): file name in data/raw/<CODE>/

    @property
    def url(self) -> str:
        return DOWNLOAD_URL.format(id=self.download_id)


@dataclass(frozen=True)
class Book:
    code: str            # short, stable key used in the DB and tools
    title: str
    xml_download_id: int
    landing_page: str
    kind: str = "xml"    # xml = EAR package (parse.py) | pdf = list of PDF documents (pdfbook.py)
    #                      ucl = PDFs linked from Czech CAA (ÚCL) listing pages (ucl.py)
    #                      lis = Czech L-series regulations from aim.rlp.cz (lis.py)
    #                      jar = JAR-22 from a locally supplied JAA PDF, never downloaded (jar.py)
    docs: tuple[PdfDoc, ...] = ()
    split: str = "doc"   # pdf books: 'doc' = one rule per document | 'cs' = one rule per CS/AMC paragraph
    listing: tuple[str, ...] = ()   # ucl books: pages whose PDF links are the documents
    content_type: str = ""          # ucl books: content type of every document (SM | PO)

    @property
    def xml_url(self) -> str:
        return DOWNLOAD_URL.format(id=self.xml_download_id)


_CONSULT = "https://www.easa.europa.eu/en/document-library/product-certification-consultations/"
_UCL = "https://www.caa.gov.cz/dokumenty/predpisy/"
_TC = "https://www.easa.europa.eu/en/document-library/type-certificates/aircraft-cs-25-cs-22-cs-23-cs-vla-cs-lsa/"


BOOKS: dict[str, Book] = {
    b.code: b
    for b in [
        Book(
            code="AIRCREW",
            title="Easy Access Rules for Aircrew (Regulation (EU) No 1178/2011)",
            xml_download_id=136679,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-aircrew-regulation-eu-no-11782011",
        ),
        Book(
            code="AIROPS",
            title="Easy Access Rules for Air Operations (Regulation (EU) No 965/2012)",
            xml_download_id=136682,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-air-operations",
        ),
        Book(
            code="SAILPLANES",
            title="Sailplane Rule Book - Easy Access Rules (Part-SFCL, Part-SAO, ...)",
            xml_download_id=136684,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "sailplane-rule-book-easy-access-rules",
        ),
        Book(
            code="BALLOONS",
            title="Easy Access Rules for Balloons (Part-BFCL, Part-BOP, ...)",
            xml_download_id=136683,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/easy-access-rules-balloons",
        ),
        Book(
            code="CONTAIR",
            title="Easy Access Rules for Continuing Airworthiness (Part-M, Part-ML, Part-145, Part-CAMO, ...)",
            xml_download_id=136699,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-continuing-airworthiness",
        ),
        Book(
            code="BASIC",
            title="Easy Access Rules for the Basic Regulation (Regulation (EU) 2018/1139)",
            xml_download_id=136659,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-basic-regulation-regulation-eu-20181139",
        ),
        Book(
            code="UAS",
            title="Easy Access Rules for Unmanned Aircraft Systems (drones)",
            xml_download_id=137111,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-unmanned-aircraft-systems",
        ),
        Book(
            code="AERODROMES",
            title="Easy Access Rules for Aerodromes (Regulation (EU) No 139/2014)",
            xml_download_id=136677,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/easy-access-rules-aerodromes",
        ),
        Book(
            code="SERA",
            title="Easy Access Rules for Standardised European Rules of the Air (SERA)",
            xml_download_id=136676,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-standardised-european-rules-air",
        ),
        Book(
            code="INITAIR",
            title="Easy Access Rules for Initial Airworthiness and Environmental Protection "
            "(Regulation (EU) No 748/2012)",
            xml_download_id=136660,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-initial-airworthiness-and-environmental",
        ),
        Book(
            code="INFOSEC",
            title="Easy Access Rules for Information Security (Regulations (EU) 2023/203 and 2022/1645)",
            xml_download_id=138790,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-information-security-regulations-eu-2023203-and-20221645",
        ),
        Book(
            code="OCCURRENCE",
            title="Easy Access Rules for Occurrence Reporting (Regulation (EU) No 376/2014, Implementing Regulation "
            "(EU) 2015/1018)",
            xml_download_id=138600,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "occurrence-reporting-rule-book-easy-access-rules",
        ),
        # AMC-20 is published per amendment, each with its own download id: bump it with each new amendment.
        Book(
            code="AMC20",
            title="Easy Access Rules for Acceptable Means of Compliance for Airworthiness of Products, Parts and "
            "Appliances (AMC-20), Amendment 23",
            xml_download_id=137992,
            landing_page="https://www.easa.europa.eu/en/document-library/easy-access-rules/"
            "easy-access-rules-acceptable-means-compliance-airworthiness",
        ),
        # The Easy Access Rules for CS-22 stop at Amendment 2; Amendment 3 exists only as a PDF.
        Book(
            code="CS22",
            title="CS-22 Sailplanes and Powered Sailplanes, Amendment 3 (ED Decision 2021/013/R)",
            xml_download_id=0,
            landing_page="https://www.easa.europa.eu/en/document-library/certification-specifications/"
            "cs-22-amendment-3",
            kind="pdf",
            split="cs",
            docs=(
                PdfDoc("CS-22", "Sailplanes and Powered Sailplanes, Amendment 3", "CS", 131414,
                       "https://www.easa.europa.eu/en/document-library/certification-specifications/cs-22-amendment-3",
                       "ED Decision 2021/013/R", "2021-09-17"),
            ),
        ),
        # Final documents tagged 'CS-22' in EASA's Product Certification Consultations library, not superseded.
        # Check that library (filter CS-22) for new or superseding documents and add them here.
        Book(
            code="SC22",
            title="EASA Special Conditions, Equivalent Safety Findings, Deviations and Certification Memoranda "
            "for CS-22 sailplanes and powered sailplanes (final documents)",
            xml_download_id=0,
            landing_page="https://www.easa.europa.eu/en/document-library/product-certification-consultations"
            "?certifiable%5B%5D=60",
            kind="pdf",
            split="doc",
            docs=(
                PdfDoc("SC-22.2014-01", "Installation of Electric Propulsion Units in Powered Sailplanes", "SC",
                       16912, _CONSULT + "installation-electric-propulsion-units-powered", "Issue 2", "2014-11-14"),
                PdfDoc("SC E-01", "Airworthiness standard for CS 22H electrical engines to be operated in powered "
                       "sailplanes", "SC", 116003, _CONSULT + "special-condition-airworthiness-standard-cs",
                       "", "2006-04-15"),
                PdfDoc("SC-ELA.2015-01", "Installation of Li-type storage batteries in sailplanes/powered "
                       "sailplanes, LSA and VLA", "SC", 48800, _CONSULT + "special-condition-sc-ela2015-01",
                       "", "2018-10-12"),
                PdfDoc("SC-B22.151-01", "Sustainer assisted aerotow", "SC", 131394,
                       _CONSULT + "final-special-condition-sc-b22151-01-sustainer", "Issue 01", "2021-09-14"),
                PdfDoc("SC CS-22 hand rudder control", "Airworthiness standards for CS-22 sailplanes with hand "
                       "rudder control", "SC", 65378, _CONSULT + "special-condition-airworthiness-standards-cs",
                       "", "2018-10-31"),
                PdfDoc("SC CS-22H turbine engine", "Airworthiness standard for CS-22H turbine engines to be "
                       "operated in powered sailplanes", "SC", 6037,
                       _CONSULT + "airworthiness-standard-cs-22h-new-special", "", "2010-02-25"),
                PdfDoc("DEV-B22.335-01", "Deviation from CS 22 requirements related to flutter and VD", "DEV",
                       117234, _CONSULT + "final-deviation-dev-b22335-01-cs-22", "", "2020-07-17"),
                PdfDoc("ESF CS 22.925(a)", "Equivalent Safety Finding to CS 22.925(a), Propeller clearance", "ESF",
                       119207, _CONSULT + "equivalent-safety-finding-cs-22925-propeller", "", "2020-10-05"),
                PdfDoc("CM-S-008", "Additive Manufacturing", "CM", 142436, _CONSULT + "additive-manufacturing",
                       "Issue 4", ""),
            ),
        ),
        # Czech national documents of the Úřad pro civilní letectví (ÚCL). The document list is read from the
        # listing page on every fetch (ucl.py), so nothing has to be maintained here.
        Book(
            code="UCL_SM",
            title="Směrnice ÚCL - directives of the Czech Civil Aviation Authority (CAA-TI, CAA-ST, CAA/S-SP, ÚCL-2xx)",
            xml_download_id=0,
            landing_page=_UCL + "smernice-ucl/",
            kind="ucl",
            listing=(_UCL + "smernice-ucl/",),
            content_type="SM",
        ),
        Book(
            code="UCL_PO",
            title="Poradní oběžníky ÚCL - advisory circulars of the Czech Civil Aviation Authority (L8/A, Part M/ML/145)",
            xml_download_id=0,
            landing_page=_UCL + "poradni-obezniky/",
            kind="ucl",
            listing=(_UCL + "poradni-obezniky/",),
            content_type="PO",
        ),
        # TCDS of selected types: add a type by adding its EASA type-certificate page (tcds.py reads the current
        # issue from the page on every fetch).
        Book(
            code="TCDS",
            title="EASA Type-Certificate Data Sheets: HPH Glasflügel 304 (A.030), TwinShark (A.628), VSO 10 (A.442), "
            "Stemme TSA-M (A.143), Glasflügel (A.241)",
            xml_download_id=0,
            landing_page="https://www.easa.europa.eu/en/document-library/type-certificates",
            kind="tcds",
            listing=tuple(_TC + p for p in ("easaa030-hph", "easaa628-twinshark", "easaa442-vso-10",
                                            "easaa143-stemme-tsa-m", "easaa241-glasfluegel")),
        ),
        # EASA ADs for the TCDS types above: listing = search keywords of the EASA Safety Publications Tool (ad.py
        # keeps only ADs whose holder / type designation matches these types).
        Book(
            code="AD",
            title="EASA Airworthiness Directives for Glasflügel 304 / HPH, TwinShark, VSO 10, Stemme TSA-M and "
            "Glasflügel sailplanes",
            xml_download_id=0,
            landing_page="https://ad.easa.europa.eu/",
            kind="ad",
            listing=("HPH", "Glasfluegel", "Glasflugel", "Twin Shark", "VSO 10", "TSA-M", "Libelle", "Kestrel",
                     "Hornet", "Mosquito"),
        ),
        # Catalogue of the current ÚCL and EASA forms (number, revision, date, link) - forms.py reads the listing
        # pages on every fetch.
        Book(
            code="FORMS",
            title="Formuláře ÚCL a EASA - catalogue of current Czech CAA and EASA forms (number, revision, date, link)",
            xml_download_id=0,
            landing_page="https://www.caa.gov.cz/dokumenty/formulare/",
            kind="forms",
            listing=tuple("https://www.caa.gov.cz/" + p for p in (
                "dokumenty/formulare/formulare-sekce-technicke/",
                "dokumenty/formulare/formulare-sekce-letove/",
                "dokumenty/formulare/formulare-sekce-spravni-a-bezpecnostni/",
                "dokumenty/formulare/formulare-sekce-provozni/formulare-odboru-navigacnich-sluzeb/",
                "formulare-oddeleni-letist/",
                "dokumenty/formulare/formulare-sekce-provozni/formulare-oddeleni-bezpecnostniho/",
                "dokumenty/formulare/formulare-sekce-provozni/formulare-odboru-uas-a-registru/",
                "dokumenty/formulare/dobrovolne-hlaseni-udalosti-v-civilnim-letectvi/")),
        ),
        # JAR-22 (JAA, superseded by CS-22 in 2003, still in the certification basis of older types). Not
        # downloadable anywhere official: built only where data/raw/JAR22/jar22.pdf has been supplied (jar.py).
        Book(
            code="JAR22",
            title="JAR-22 Sailplanes and Powered Sailplanes, Amendment 6 (JAA, 1 August 2001; superseded by CS-22)",
            xml_download_id=0,
            landing_page="",
            kind="jar",
            docs=(PdfDoc("JAR-22", "Sailplanes and Powered Sailplanes, Amendment 6", "JAR", 0, "",
                         "JAR-22 Amendment 6", "2001-08-01", file="jar22.pdf"),),
        ),
        # Czech L series (Letecké předpisy řady L, mostly the ICAO Annexes in Czech), free public access via LIS
        # of ŘLP ČR. The regulations and their chapter PDFs are read from the site's data.js files (lis.py).
        Book(
            code="CZ_L",
            title="Letecké předpisy řady L - Czech aviation regulations (L 1-L 19, L 8/A, L 4444, L 8168, ...)",
            xml_download_id=0,
            landing_page="https://aim.rlp.cz/predpisy/predpisy/index.htm",
            kind="lis",
            content_type="L",
        ),
        # Czech laws and decrees with their status from e-Sbírka (czlaw.py). listing = 'year/number' of each act;
        # repealed acts stay listed so that their status (repealed when, by which act) can be checked.
        Book(
            code="CZ_LAW",
            title="Czech laws and decrees (e-Sbírka) with status: civil aviation 49/1997 + 108/1997, labour code, "
            "fire protection, electrical qualification, metrology, commercial law, whistleblower protection",
            xml_download_id=0,
            landing_page="https://e-sbirka.gov.cz/",
            kind="czlaw",
            listing=("1997/49", "1997/108", "2006/262", "1985/133", "1978/50", "2021/250", "1990/505", "1991/69",
                     "2000/262", "1991/513", "2012/90", "2023/171"),
        ),
        # Legal status of the EU acts cited by the books above (EUR-Lex metadata). Keep it LAST: it is built from
        # the citations in the books built before it (eurlex.py).
        Book(
            code="EU_STATUS",
            title="Status of EU acts - in force / no longer in force, end of validity, repealed by (EUR-Lex metadata)",
            xml_download_id=0,
            landing_page="https://eur-lex.europa.eu/",
            kind="eurlex",
        ),
    ]
}

# A newer amendment published as its own book supersedes the same references in an older book:
# CS22 holds CS-22 Amendment 3, the SAILPLANES Easy Access Rules still carry CS-22 Amendment 2, and JAR22 the
# JAR-22 AMCs that CS-22 took over under the same numbers ('AMC 22.221(b)').
SUPERSEDES: dict[str, tuple[str, ...]] = {"CS22": ("SAILPLANES", "JAR22")}

# Forks that publish their own index releases set EASA_REGS_REPO=<owner>/<repo> on their host
# (or EASA_REGS_INDEX_URL to point at any other copy of the prebuilt index).
GITHUB_REPO = os.environ.get("EASA_REGS_REPO", "hphltd/easa-regs-mcp")
INDEX_URL = os.environ.get(
    "EASA_REGS_INDEX_URL", f"https://github.com/{GITHUB_REPO}/releases/latest/download/easa_regs.sqlite")

DISCLAIMER = (
    "Unofficial reproduction of EASA Easy Access Rules for information only. "
    "Not legally binding - only the texts published in the Official Journal of the EU "
    "are authentic. Always verify against the current official publication "
    "before relying on it for operational or compliance decisions."
)

ATTRIBUTION = ("Source: EASA Easy Access Rules (eRules XML), (c) European Union Aviation Safety Agency. "
               "Books UCL_SM and UCL_PO: directives and advisory circulars of the Úřad pro civilní letectví "
               "(Czech CAA), https://www.caa.gov.cz/dokumenty/predpisy/ - only the documents published by ÚCL "
               "are authentic. Book CZ_L: Letecké předpisy řady L as published by the Letecká informační služba "
               "of ŘLP ČR, https://aim.rlp.cz/predpisy/ - only the printed text is authentic.")
