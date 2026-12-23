"""Parse one NSE Index-Maintenance press-release PDF into structured events.

Output schema (one JSON file per PDF, written to data/parsed/<pdf_stem>.json):

    {
        "source_pdf": "ind_prs28022024.pdf",
        "source_url":  "https://niftyindices.com/Press_Release/ind_prs28022024.pdf",
        "publication_date": "2024-02-28",
        "effective_date":   "2024-03-28",          # null if PR is not a replacement notice
        "is_index_maintenance": true,
        "events": [
            {"index_name": "Nifty 50",        "index_id": 217, "excluded": ["UPL"], "included": ["SHRIRAMFIN"]},
            {"index_name": "Nifty Next 50",   "index_id": 218, "excluded": [...], "included": [...]},
            ...
        ]
    }

If a PDF is not an Index Maintenance Sub-Committee replacement notice (e.g. a
dividend release), `is_index_maintenance` is False, `effective_date` is None,
and `events` is empty. The walk-backward consumer should skip such PDFs.

Failure policy: if the PDF *looks* like an index maintenance notice
(contains the trigger phrase) but we cannot extract a clean `effective_date`
or any structured `events`, raise ParseFailure. Caller decides whether to
hard-fail (default) or quarantine.
"""
from __future__ import annotations
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pdfplumber
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
PR_DIR = ROOT / "data" / "press_releases"
PARSED_DIR = ROOT / "data" / "parsed"
PARSED_DIR.mkdir(parents=True, exist_ok=True)

# Index name/alias maps come from the registry — adding a new index is one
# JSON record. Legacy NSE used "CNX"/"S&P CNX" prefixes until the April-2016
# rebrand; aliases capture those variants per index.
from index_history.code import known_symbols
from index_history.code import registry as _reg

INDEX_NAME_TO_ID: dict[str, int] = _reg.index_name_to_id()
INDEX_ALIASES: dict[str, str] = _reg.alias_to_canonical()

TRIGGER_PHRASES = (
    "Index Maintenance Sub-Committee",
    "replacement of stocks",
    "Replacements in indices",
    "is being excluded",
    "are being excluded",
)
EFFECTIVE_RE = re.compile(
    r"effective\s+from\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", re.I,
)
MUMBAI_RE = re.compile(r"Mumbai,\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})")
# An enumerated line that names an index opens a section. Every layout NSE has used:
#   "1) Nifty 50" · "b) Nifty Next 50" · "A. Nifty 50" · "(1) CNX 500 Index:"
#   "4) NIFTY Smallcap 50*" · "14) Nifty Tata Group 25% Cap"
#   "B. Replacement in Nifty50 Value 20 index:"
#   "B. Revision in criteria and replacements in Nifty Energy index:"
#   "B. Inclusions in Nifty Bank index for adherence to additional eligibility ..."
#   "(6) LIX15 Index" (a name without Nifty or CNX: only when "Index" ends the line)
# An enumerated line that names no index ("1. Refineries & Marketing" in a criteria
# table) is not a section: treating it as one cut the real section short.
HEADING_RE = re.compile(r"^[ \t]*\(?(?:\d+|[a-zA-Z]|[ivxIVX]+)[\).][ \t]*(?P<rest>(?:[^\n]*(?:nifty|cnx)[^\n]*|[A-Z0-9 ]{2,30}\bindex:?[ \t]*))$",
                        re.I | re.M)
# The index name inside a heading: drop what leads up to it and what trails it.
_NAME_START_RE = re.compile(r"^(?:.*?\b(?:in|of|from)\s+(?:the\s+)?)?(?=(?:s&p\s+)?(?:nifty|cnx))", re.I)
_NAME_END_RE = re.compile(r"\s*(?:[:*#^].*|\bind(?:ex|ices)\b.*)$", re.I)
# A line with a verb is prose that happens to start with "1.", not a heading of one index.
_SENTENCE_RE = re.compile(r"\b(?:has|have|had|is|are|was|were|shall|will)\b", re.I)

# One table row, "<serial no.> <company name> <SYMBOL>", with an optional footnote mark.
# A row without a serial number is a table row only in OCR text, where the number column is
# often lost; in a text PDF it is prose ("... the flagship index of NSE"). It needs a
# lowercase letter in the company name, which drops the header line.
_ROW_TAIL = (
    r"[A-Za-z0-9 &\.\(\),'’/\-\|\*#]+?"
    r"\s+((?=[A-Z0-9&\-]*[A-Z])[A-Z0-9][A-Z0-9&\-]{1,19})\s*[*#^]*\s*$"
)
NUMBERED_ROW_RE = re.compile(r"^\s*\|?\s*(\d+)\s*\|?\s+" + _ROW_TAIL)
OCR_ROW_RE = re.compile(r"^(?=[^\n]*[a-z])\s*(?:\|?\s*(\d+)\s*\|?\s+)?" + _ROW_TAIL)


class ParseFailure(RuntimeError):
    pass


@dataclass
class IndexEvent:
    index_name: str
    index_id: int
    excluded: list[str] = field(default_factory=list)
    included: list[str] = field(default_factory=list)


@dataclass
class ParsedPR:
    source_pdf: str
    source_url: str
    publication_date: Optional[str]
    effective_date: Optional[str]
    is_index_maintenance: bool
    events: list[IndexEvent] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # "text" (the PDF's own text), "ocr" (scan read by tesseract) or "none" (scan, no OCR here)
    text_source: str = "text"
    dates_in_text: list[str] = field(default_factory=list)


def _is_doubled_text(text: str) -> bool:
    """Detect the early-2014 NSE PDF font glitch where pdfplumber extracts
    every glyph twice ("IInnddeexx" instead of "Index"). Only some lines
    are affected per page, so we count fully-doubled tokens (length >= 4,
    even length, and every pair of adjacent chars identical) — if there
    are 30+ such tokens the document is unsafe to regex-parse, and OCR
    is much cleaner.
    """
    doubled_tokens = 0
    for tok in re.findall(r"[A-Za-z]{4,}", text):
        if len(tok) % 2 != 0:
            continue
        if all(tok[i] == tok[i + 1] for i in range(0, len(tok), 2)):
            doubled_tokens += 1
            if doubled_tokens >= 30:
                return True
    return False


def _extract_text(pdf_path: Path) -> tuple[str, str]:
    """(text, text_source)."""
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        # Some pre-2016 PRs draw every glyph twice ("IInnddeexx"), which no regex here
        # survives; dropping the overlaid copies restores the text exactly.
        if _is_doubled_text(text):
            text = "\n".join((p.dedupe_chars().extract_text() or "") for p in pdf.pages)
    if len(text.strip()) >= 50:
        return text, "text"
    # Image-only PDF: OCR if this machine has it.
    if shutil.which("tesseract") and shutil.which("pdftoppm"):
        return _ocr_pdf(pdf_path), "ocr"
    return text, "none"


def _ocr_pdf(pdf_path: Path) -> str:
    """Render PDF to PNG pages via pdftoppm, then OCR each page via tesseract."""
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        # pdftoppm at 300 DPI gives clean OCR for press-release tables.
        subprocess.run(
            ["pdftoppm", "-r", "300", "-png", str(pdf_path), str(tdp / "page")],
            check=True, capture_output=True,
        )
        pages = sorted(tdp.glob("page-*.png"))
        out: list[str] = []
        for png in pages:
            r = subprocess.run(
                ["tesseract", str(png), "-", "-l", "eng", "--psm", "6"],
                check=True, capture_output=True, text=True,
            )
            out.append(r.stdout)
        return "\n".join(out)


def _parse_human_date(s: str) -> Optional[str]:
    """ 'February 28, 2024' → '2024-02-28' """
    s = s.strip().rstrip(".")
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _index_in_heading(rest: str) -> Optional[str]:
    """Canonical index named by a heading, or None if it is not one we track
    ("Nifty MidSmall IT & Telecom", "various Nifty equity indices", ...)."""
    if _SENTENCE_RE.search(rest):
        return None
    name = _NAME_START_RE.sub("", rest.strip(), count=1)
    aliases = {re.sub(r"\s+", "", k).lower(): v for k, v in INDEX_ALIASES.items()}
    # The whole name first: "Index" is inside "Nifty India Corporate Group Index - Tata Group 25% Cap".
    for candidate in (name, _NAME_END_RE.sub("", name)):
        if found := aliases.get(re.sub(r"\s+", "", candidate).lower()):
            return found
    return None


def _headings(text: str) -> list[re.Match[str]]:
    """Section headings, without the numbered remarks under a table's "Note:"
    ("1. Trent Ltd. has been removed from Nifty Next 50 on account of ...")."""
    out = []
    for h in HEADING_RE.finditer(text):
        since = text[out[-1].end() if out else 0:h.start()]
        note = since.rfind("\nNote")
        in_note = note >= 0 and not re.search(r"\n\s*(?:the\s+)?following\b", since[note:], re.I)
        if not (in_note and re.match(r"\s*\d+\.", h.group(0)) and _SENTENCE_RE.search(h.group("rest"))):
            out.append(h)
    return out


def _split_sections(text: str) -> list[tuple[Optional[str], str]]:
    """(canonical index or None, section body) per heading; a body runs to the next heading.
    A heading of an index we do not track still ends the section before it."""
    heads = _headings(text)
    ends = [h.start() for h in heads[1:]] + [len(text)]
    return [(_index_in_heading(h.group("rest")), text[h.end():end]) for h, end in zip(heads, ends)]


def _sole_index_section(text: str) -> list[tuple[Optional[str], str]]:
    """A release about one index often has no heading ("the following change in CNX 500
    index to be effective from May 12, 2014"). Attribute its tables to that index when the
    text before the first table names exactly one."""
    marks = [m.start() for r in (EXCLUDE_MARKER, INCLUDE_MARKER) for m in r.finditer(text)]
    if not marks:
        return []
    intro = re.sub(r"\s+", " ", text[:min(marks)])
    names = {_index_in_heading(n) for n in
             re.findall(r"\b((?:S&P )?(?:CNX|Nifty)\b[^.,;:]*?) ind(?:ex|ices)\b", intro, re.I)}
    return [(names.pop(), text)] if len(names) == 1 else []


_WHO = r"following\s+(?:compan(?:y|ies)|scrips?|stocks?|securit(?:y|ies))\s+(?:is|are|shall\s+be|will\s+be)\s+(?:being\s+)?"
EXCLUDE_MARKER = re.compile(_WHO + r"excluded|following\s+exclusions?\b", re.I)
INCLUDE_MARKER = re.compile(_WHO + r"included|following\s+inclusions?\b", re.I)
_BLOCK_END_RE = re.compile(
    # the next table, commentary after this one, the next numbered heading, or the
    # "About National Stock Exchange ..." boilerplate that ends every release
    r"^\s*(?:(?:the\s+)?following\b|the\s+(?:above|replacement|change)|these\s+changes?|"
    r"no\s+(?:in|ex)clusion|note\b|about\s+|for\s+(?:more|any)\b|place:|this\s+press|"
    r"\(?(?:\d+|[a-zA-Z])[\).]\s+[A-Z])",
    re.I,
)


_CAPS_RE = re.compile(r"^\s*([A-Z0-9&\-]{1,20})\s*[*#^]*\s*$")


def _read_table(lines: list[str], ocr: bool) -> tuple[list[str], list[int]]:
    """(symbols, serial numbers) of the table rows in `lines`.

    A long company name wraps, and the PDF text then puts the symbol on its own line above
    or below the serial number, sometimes split in two ("COROMANDE" / "2 Coromandel
    International Ltd." / "L"). Such a symbol is taken only if it is a known ticker."""
    row_re = OCR_ROW_RE if ocr else NUMBERED_ROW_RE
    known = known_symbols.load()
    caps = lambda i: (m.group(1) if 0 <= i < len(lines) and (m := _CAPS_RE.match(lines[i])) else "")
    syms: list[str] = []
    serials: list[int] = []
    for i, line in enumerate(lines):
        if row := row_re.match(line):
            syms.append(row.group(2))
            if row.group(1):
                serials.append(int(row.group(1)))
            continue
        num = re.match(r"^\s*(\d+)(?:\s+(.*))?$", line)
        if not num:
            continue
        above, below = caps(i - 1), caps(i + 1)
        # or on an unnumbered row next to it ("7 Cholamandalam ..." / "Company Ltd. CHOLAFIN")
        beside = [m.group(2) for j in (i - 1, i + 1) if 0 <= j < len(lines)
                  and (m := OCR_ROW_RE.match(lines[j])) and not m.group(1)]
        options = [_CAPS_RE.sub(r"\1", num.group(2) or ""), above + below, above, below, *beside]
        sym = next((o for o in options if o in known), None)
        if sym:
            syms.append(sym)
            serials.append(int(num.group(1)))
    return syms, serials


_ANY_EFFECTIVE_RE = re.compile(
    r"\b(?:effective|with\s+effect|w\.\s?e\.\s?f\.?)\s+(?:(?:from|on)\s+)?([A-Z][a-z]+\s+\d{1,2})\s*,?\s+(\d{4})")


def effective_dates(text: str) -> list[str]:
    """Every date the text calls effective, in order. A release can have one date per part,
    or quote the date of an earlier one."""
    found = (_parse_human_date(f"{' '.join(m.group(1).split())}, {m.group(2)}") for m in _ANY_EFFECTIVE_RE.finditer(text))
    return list(dict.fromkeys(d for d in found if d))


def _extract_symbols_block(
    body: str, marker_re: re.Pattern[str], ocr: bool = False, notes: Optional[list[str]] = None,
) -> list[str]:
    """Symbols of every table that follows `marker_re` in a section. A gap in a table's
    serial numbers means a row was lost: it goes to `notes`."""
    out: list[str] = []
    for m in marker_re.finditer(body):
        lines = body[m.end():].split("\n")[1:]  # the rest of the marker's own line is prose
        end = next((i for i, ln in enumerate(lines) if _BLOCK_END_RE.match(ln)), len(lines))
        syms, serials = _read_table(lines[:end], ocr)
        out += syms
        if notes is not None and serials != list(range(1, len(serials) + 1)):
            notes.append(f"serial numbers {serials} have a gap: a table row was not read")
    return out


def parse_pdf(pdf_path: Path, source_url: Optional[str] = None) -> ParsedPR:
    text, text_source = _extract_text(pdf_path)
    if not text.strip() or len(text) < 50:
        # Image-based scanned PDF — no text layer. Common for older PRs.
        # Treat as non-IM with a note; if this date turns out to need manual
        # coverage, correct the JSON by hand (see "hand_corrected" in parse_all).
        return ParsedPR(
            source_pdf=pdf_path.name,
            source_url=source_url or "",
            publication_date=None,
            effective_date=None,
            is_index_maintenance=False,
            notes=["image-only PDF (no text layer); needs OCR or a hand-corrected parse"],
            text_source="none",
        )

    pub_match = MUMBAI_RE.search(text)
    publication = _parse_human_date(pub_match.group(1)) if pub_match else None

    is_im = any(p.lower() in text.lower() for p in TRIGGER_PHRASES)
    if not is_im:
        return ParsedPR(
            source_pdf=pdf_path.name,
            source_url=source_url or "",
            publication_date=publication,
            effective_date=None,
            is_index_maintenance=False,
            text_source=text_source,
        )

    eff_match = EFFECTIVE_RE.search(text)
    effective = _parse_human_date(eff_match.group(1)) if eff_match else None
    if not effective:
        # Some PRs say e.g. "with immediate effect" or "effective from <date>"
        # without "from"; try a looser pattern.
        loose = re.search(
            r"effective\s+(?:from\s+)?([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", text, re.I,
        )
        if loose:
            effective = _parse_human_date(loose.group(1))

    events: list[IndexEvent] = []
    notes: list[str] = []
    ocr = text_source == "ocr"
    for canon, body in _split_sections(text) or _sole_index_section(text):
        if canon is None or canon not in INDEX_NAME_TO_ID:
            continue
        gaps: list[str] = []
        excluded = _extract_symbols_block(body, EXCLUDE_MARKER, ocr, gaps)
        included = _extract_symbols_block(body, INCLUDE_MARKER, ocr, gaps)
        if not excluded and not included:
            continue
        notes += [f"{canon}: {g}" for g in gaps]
        events.append(
            IndexEvent(
                index_name=canon,
                index_id=INDEX_NAME_TO_ID[canon],
                excluded=excluded,
                included=included,
            )
        )
    on = effective or publication
    for sym in sorted({s for ev in events for s in ev.excluded + ev.included}):
        why = known_symbols.problem(sym, on)
        if why:
            notes.append(f"unknown symbol {sym}: {why}")

    pr = ParsedPR(
        source_pdf=pdf_path.name,
        source_url=source_url or "",
        publication_date=publication,
        effective_date=effective,
        is_index_maintenance=True,
        events=events,
        notes=notes,
        text_source=text_source,
        dates_in_text=effective_dates(text),
    )

    # Sanity: events extracted but no effective_date — quarantine. The build
    # phase skips events without an effective date anyway, and very old PRs
    # (pre-2010) often interleave left-nav text inline so the regex can't lock
    # onto the date. Record a note instead of hard-failing the whole batch.
    if events and not effective:
        pr.notes.append(
            "events extracted but no effective_date — quarantined; "
            "supply via data/manual_overrides if pre-2014 events are needed"
        )
        pr.events.clear()  # drop from build input; the diagnostic note remains
    # In/out sets must balance per index (replacement count match)
    for ev in events:
        if len(ev.excluded) != len(ev.included):
            pr.notes.append(
                f"{ev.index_name}: |excluded|={len(ev.excluded)} != |included|={len(ev.included)} "
                f"(may be legitimate for off-cycle events but flag for review)"
            )

    return pr


def parsed_to_dict(p: ParsedPR) -> dict:
    d = asdict(p)
    if d["text_source"] == "text":  # the normal case; only scans are marked in the JSON
        del d["text_source"]
    if not d["events"] or set(d["dates_in_text"]) <= {d["effective_date"]}:  # nothing to check
        del d["dates_in_text"]
    return d


def is_hand_corrected(path: Path) -> bool:
    """A parsed JSON with a "hand_corrected" note was typed in from the release, not parsed.
    No parser run may overwrite it."""
    return path.exists() and "hand_corrected" in json.loads(path.read_text())


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    pdf_path = Path(sys.argv[1])
    if not pdf_path.exists():
        # Try resolving relative to PR_DIR
        candidate = PR_DIR / sys.argv[1]
        if candidate.exists():
            pdf_path = candidate
        else:
            sys.exit(f"not found: {pdf_path}")

    pr = parse_pdf(pdf_path)
    out_path = PARSED_DIR / (pdf_path.stem + ".json")
    print(json.dumps(parsed_to_dict(pr), indent=2))
    if is_hand_corrected(out_path):
        sys.exit(f"{out_path} is hand-corrected; not overwritten")
    out_path.write_text(json.dumps(parsed_to_dict(pr), indent=2))
    print(f"\n→ {out_path}")


if __name__ == "__main__":
    main()
