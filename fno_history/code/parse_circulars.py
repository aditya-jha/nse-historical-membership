"""Parse FAOP introduction/exclusion circulars → structured events.

Output JSON per PDF in data/parsed/<stem>.json:

  {
    "source_pdf":     "FAOP73205.pdf",
    "source_url":     "https://nsearchives.nseindia.com/...",
    "circular_no":    "NSE/FAOP/73205",
    "circular_date":  "2026-03-09",
    "kind":           "introduction" | "exclusion" | "withdrawal" | "cancels_circular" | null,
    "effective_date": "2026-04-01",
    "symbols":        ["ADANIPOWER", "COCHINSHIP", ...],
    "stated":         8,        only if the title gives a number of securities
    "cancels":        "NSE/FAOP/76865", "says": "...",   only for "cancels_circular"
    "revises":        "NSE/FAOP/67222",                  only if it changes an earlier notice
    "refers":         ["67222"],                         other F&O circulars it names
    "problem":        "...",    only if it changes an earlier notice in a way we cannot read
  }

`build_history` stops on a "problem", and on any stock circular without a date or symbols.
A person then reads the circular and enters it in data/manual_events.json.

Run: python -m fno_history.code.parse_circulars
"""
from __future__ import annotations
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from typing import Optional


ROOT = Path(__file__).resolve().parent.parent
CIRC_DIR = ROOT / "data" / "circulars"
PARSED_DIR = ROOT / "data" / "parsed"
PARSED_DIR.mkdir(parents=True, exist_ok=True)

INDEX_FILE = CIRC_DIR / "_index.json"

# Effective-date patterns, in priority order:
#   "would be available for trading w.e.f. April 01, 2026"
#   "no contracts shall be available for trading ... w.e.f. July 01, 2026"
#   "with effect from April 27, 2018."
#   "will be available for trading from November 29, 2024"
#   "available for trading from August 01, 2025"
EFFECTIVE_PATTERNS = [
    re.compile(r"w\.e\.f\.?\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I),
    re.compile(r"with\s+effect\s+from\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I | re.S),
    re.compile(r"available\s+for\s+trading\s+(?:w\.e\.f\.?|from)\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I | re.S),
    re.compile(r"new\s+contracts\s+will\s+be\s+available\s+for\s+trading\s+from\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I | re.S),
    re.compile(r"shall\s+be\s+made\s+available\s+for\s+trading\s+(?:in[^,.]*\s+)?(?:w\.e\.f\.?|from)\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I | re.S),
    re.compile(r"trading\s+from\s+([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I | re.S),
    re.compile(r"effective\s+date\s*[:\-]?\s*([A-Z][a-z]+\s+\d{1,2}\s*,?\s*\d{4})", re.I),
]

CIRC_NO_RE = re.compile(r"Download Ref No:\s*(NSE/FAOP/\d+)", re.I)
DATE_RE = re.compile(r"Date\s*:\s*([A-Z][a-z]+\s+\d{1,2}\s*,\s*\d{4})")
SUBJ_INTRO = re.compile(r"Introduction of Futures\s*(?:&|and)\s*Options", re.I)
SUBJ_EXCL = re.compile(r"Exclusion of Futures\s*(?:&|and)\s*Options", re.I)
# "Withdrawal of Introduction of Futures & Options Contracts on GLAND and CASTROLIND":
# cancels an announced introduction BEFORE it took effect — the symbols never entered F&O.
# Must be tested before SUBJ_INTRO (whose text it contains). Missing this turned 5
# cancelled introductions into phantom open memberships (GLAND, CASTROLIND, ARE&M, FSL,
# SUPREMEIND) — found 2026-10-09 via a PIT-vs-NSE-lot-file reconciliation.
SUBJ_WITHDRAW = re.compile(r"Withdrawal of Introduction of Futures\s*(?:&|and)\s*Options", re.I)
# Merger/delisting exit announced as a discontinuation; symbol is in the parentheses.
SUBJ_DISC = re.compile(r"Discontinuation of Futures\s*(?:&|and)\s*Options\s+Contracts\s+in\s+the\s+security"
                       r"[^(]*\(([A-Z][A-Z0-9&\-\.]{1,19})\)", re.I | re.S)

# --- Notices that change an earlier notice ---------------------------------------------
# NSE writes this in several ways, and the title need not say so:
#   "circular NSE/FAOP/57580 dated ... stands withdrawn"        (57624, 55787, 67381, 77218)
#   "the circular no. NSE/FAOP/56967 dated ... stands withdrawn"                     (57312)
#   "the aforesaid circular stands withdrawn", number in the sentence before         (41132)
#   "accordingly the circular stands withdrawn"                                      (52871)
#   "the availability of the above two securities ... stands withdrawn"      (66262 and others)
#   "In partial modification to circular ... no contracts ... w.e.f. <new date>"  (67084, 67382)
# So the words of change are looked for first, and a notice that has one must be understood
# in full. If it is not, it gets a "problem" and stops the build: read as a plain entry or
# exit it would say the opposite of what NSE said.
# No list of words is complete. So a plain entry or exit must also look like every one NSE has
# issued since 2014 (`_unusual`); one that does not gets a "problem" too.
VOID = re.compile(r"\b(?:withdr[ae]w\w*|cancel\w*|rescind\w*|revok\w*|annul\w*|null and void)\b", re.I)
MOVE = re.compile(r"\b(?:postpon\w*|defer\w*|re-?schedul\w*|pre-?pon\w*|supersed\w*|supersession|abeyance"
                  r"|corrigend\w*|extended|extension|instead of)\b", re.I)
REVISE = re.compile(r"\b(?:revis\w*|modif\w*|amend\w*)\b", re.I)
# Words of change that are about something else in a notice we otherwise read in full.
NOT_A_CHANGE = re.compile(r"revised scheme of strikes"
                          r"|regarding Revision in Expiry Day of Index and Stock Derivatives Contracts", re.I)
FAOP_REF = re.compile(r"NSE/FAOP/\s*(\d+)", re.I)
# Older notices give the bare number: "our circular Ref. No. 26123, dated March 11, 2014".
ANY_REF = re.compile(r"(?:NSE/FAOP/\s*|circular\s+(?:download\s+)?(?:reference\s+|Ref\.?\s*)?(?:no\.?\s*)?"
                     r"|and\s+Ref\.\s*No\.\s*)(\d{5,6})\b", re.I)
# NSE announces an entry twice: the names, then "requested to note the market lot". Only the
# second names another F&O circular.
LOT_NOTICE = re.compile(r"requested to note the market lot", re.I)
# No entry notice since 2014 has any of these words, and no exit notice has the second set.
NOT_IN_AN_ENTRY = re.compile(r"\b(?:not|no longer|void|recall\w*|ignor\w*|disregard\w*|hold|drop\w*|remov\w*|delet\w*"
                             r"|unavailable|discontinu\w*|exclu\w*|instead|read as|till|until|chang\w*|correct\w*"
                             r"|revers\w*|nullif\w*)\b", re.I)
NOT_IN_AN_EXIT = re.compile(r"\b(?:no longer|void|recall\w*|ignor\w*|disregard\w*|on hold|read as|revers\w*|nullif\w*"
                            r"|not (?:take effect|be given effect|be effective|applicable|be excluded))\b", re.I)
# Every exit notice since 2014 says "no contracts ... shall (or will) be available".
EXIT_SENTENCE = re.compile(r"\bno (?:futures and options )?contracts?\b[^.]{0,220}?\b(?:shall|will) be (?:made )?available", re.I)
UNDATED = re.compile(r"(?<!dated )(?<!dated)\b([A-Z][a-z]+ \d{1,2} ?, ?\d{4})")
THE_CIRCULAR = re.compile(r"\b(?:the|this|said|aforesaid|above(?:[- ]mentioned)?|captioned|aforementioned)\s+"
                          r"(?:said\s+|aforesaid\s+|above(?:[- ]mentioned)?\s+|captioned\s+|exchange\s+)?circular\b", re.I)
UNSURE = re.compile(r"\b(?:not|unless|if|until|only|except|other than|partly|partially)\b", re.I)
SENTENCE_END = re.compile(r"(?<!\bno)(?<!\bref)(?<!\bnos)(?<!w\.e\.f)(?<!\bltd)\.\s+(?=[A-Z])", re.I)
INDEX_TITLE = re.compile(r"nifty|\bind(?:ex|ices)\b|S&P ?500|\bDJIA\b", re.I)
_COUNT = {w: n for n, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split(), 1)}
STATED = re.compile(r"\b(\d+|" + "|".join(_COUNT) + r")\s+(?:additional\s+)?(?:individual\s+)?securit", re.I)
# Symbol-row patterns (table column order varies year-to-year).
# Tried in order; results union-ed.
# A symbol may start with a digit (360ONE) but must contain a letter (so lot sizes such as
# "500" never match). The 2025-06-27 batch lost 360ONE to an [A-Z]-first pattern.
_SYM = r"(?=[A-Z0-9&\-\.]*[A-Z])[A-Z0-9][A-Z0-9&\-\.]{1,19}"
SYMBOL_ROW_PATTERNS = [
    # "1 ADANIPOWER Adani Power Limited"  (Sr|Symbol|Security)
    re.compile(r"^\s*\d+\s+(" + _SYM + r")\s+[A-Z]", re.M),
    # "1 ADANI POWER LTD ADANIPOWER 625 12000"  (Sr|Name|Symbol|Lot[|QtyFreeze])
    re.compile(r"^\s*\d+\s+.+?\s+(" + _SYM + r")\s+\d{1,7}(?:\s+\d{1,8})?\s*$", re.M),
    # "1 Aditya Birla Fashion and Retail Limited ABFRL"  (Sr|Name|Symbol — no numbers)
    re.compile(r"^\s*\d+\s+[A-Z][A-Za-z0-9&\-\.\s]+?\s+(" + _SYM + r")\s*$", re.M),
]
UNREAD = "subject not introduction/exclusion"
IMAGE = "image-only or empty"
INDEX = "index contracts, not a stock"


def _parse_date(s: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", s.strip().rstrip("."))
    # Normalise "29,2024" → "29, 2024"
    s = re.sub(r",(\d)", r", \1", s)
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _body(full: str) -> str:
    """The circular from its title to its signature, on one line."""
    m = re.search(r"All\s+(?:NSE\s+)?Members\b\s*,?", full)
    body = full[m.end():] if m else full
    return re.sub(r"\s+", " ", re.split(r"For and on behalf", body)[0]).strip()


def _title(body: str) -> str:
    return re.split(r"\b(?:Members are|Trading members|In (?:continuation|partial|pursuance|terms|view)|"
                    r"This (?:is|in|has)|With reference)\b", body)[0][:200]


def _refers(body: str, own: str | None) -> list[str]:
    return [r for r in dict.fromkeys(ANY_REF.findall(body)) if r != own]


def _unusual(kind: str, body: str, refers: list[str], change: dict) -> str | None:
    """Why a notice read as a plain entry or exit does not look like the ones NSE issues."""
    if kind == "introduction":
        if change:
            return "an entry notice that revises an earlier one"
        if refers and not LOT_NOTICE.search(body):
            return f"an entry notice about circular {', '.join(refers)} that does not give market lots"
        if m := NOT_IN_AN_ENTRY.search(body):
            return f"an entry notice with the word \"{m.group(0)}\""
    if kind == "exclusion":
        if not EXIT_SENTENCE.search(body):
            return "an exit notice that does not say \"no contracts shall be available\""
        if m := NOT_IN_AN_EXIT.search(body):
            return f"an exit notice with the words \"{m.group(0)}\""
        dates = {_parse_date(d) for d in UNDATED.findall(body)} - {None}
        if change and len(dates) != 1:
            return f"revises an earlier notice and gives {len(dates)} dates"
    return None


def read_change(body: str, own: str | None) -> dict:
    """What a notice says about an earlier F&O circular: {} for nothing, "cancels" or "revises"
    with that circular's number, or "problem" when it has words of change we do not follow."""
    text = NOT_A_CHANGE.sub(" ", body)
    refs = [r for r in dict.fromkeys(FAOP_REF.findall(text)) if r != own]
    voids = [s for s in SENTENCE_END.split(text) if VOID.search(s) and not SUBJ_WITHDRAW.search(s)]
    if voids:
        targets = set()
        for s in voids:
            here = [r for r in dict.fromkeys(FAOP_REF.findall(s)) if r != own]
            if UNSURE.search(s) or not re.search(r"\bcirculars?\b", s, re.I):
                return {"problem": f"withdraws something we cannot name: {s[:300]}"}
            if not here and THE_CIRCULAR.search(s):
                here = refs
            if len(here) != 1:
                return {"problem": f"withdraws one of {here or 'no'} circulars: {s[:300]}"}
            targets.add(here[0])
        if len(targets) != 1:
            return {"problem": f"withdraws several circulars: {sorted(targets)}"}
        return {"cancels": f"NSE/FAOP/{targets.pop()}"}
    if m := MOVE.search(text):
        return {"problem": f"moves or replaces an earlier notice (\"{m.group(0)}\")"}
    if REVISE.search(text):
        if not refs:
            return {"problem": "revises an earlier notice it does not name"}
        return {"revises": f"NSE/FAOP/{refs[0]}"}
    return {}


def parse_pdf(pdf_path: Path, source_url: str = "") -> dict:
    # CMPT (Clearing) circulars are not F&O segment changes — skip without parsing.
    if pdf_path.stem.upper().startswith(("CMPT", "SURV")):
        return {
            "source_pdf": pdf_path.name, "source_url": source_url,
            "kind": None, "effective_date": None, "symbols": [],
            "notes": "non-FAOP department (clearing/surveillance)",
        }
    import pdfplumber  # lazy: only the rebuild path needs it (CI/tests import the patterns)
    with pdfplumber.open(pdf_path) as pdf:
        full = "\n".join((p.extract_text() or "") for p in pdf.pages)
    if not full.strip() or len(full) < 100:
        return {
            "source_pdf": pdf_path.name, "source_url": source_url,
            "kind": None, "effective_date": None, "symbols": [],
            "notes": IMAGE,
        }

    return parse_text(full, pdf_path.name, source_url)


def parse_text(full: str, name: str, source_url: str = "") -> dict:
    body = _body(full)
    title = _title(body)
    own_no = n.group(1) if (n := re.search(r"FAOP\s*(\d+)", name)) else None
    refers = _refers(body, own_no)
    if INDEX_TITLE.search(title):
        # build_history checks that the circulars it is about are not on a stock
        return {
            "source_pdf": name, "source_url": source_url,
            "kind": None, "effective_date": None, "symbols": [],
            "notes": INDEX, **({"refers": refers} if refers else {}),
            **({"withdraws": True} if VOID.search(body) else {}),
        }
    own = CIRC_NO_RE.search(full)
    head = {
        "source_pdf": name, "source_url": source_url,
        "circular_no": own.group(1) if own else None,
        "circular_date": _parse_date(m.group(1)) if (m := DATE_RE.search(full)) else None,
    }
    if SUBJ_WITHDRAW.search(title):
        change = {}          # names its stocks; read below, and build_history checks them
    else:
        change = read_change(body, own_no)
    if "problem" in change:
        return {**head, "kind": None, "effective_date": None, "symbols": [], **change}
    if "cancels" in change:
        return {**head, "kind": "cancels_circular", **change, "says": body,
                "effective_date": None, "symbols": []}
    # The title says what the notice is. The words in the text may be about another circular:
    # an "Update" that takes back an exclusion also has "exclusion of Futures and Options" in it.
    dm_ = SUBJ_DISC.search(title)
    if dm_:
        kind = "exclusion"
        if why := _unusual(kind, body, refers, change):
            return {**head, "kind": None, "effective_date": None, "symbols": [dm_.group(1).upper()], "problem": why}
        eff = None
        for pat in EFFECTIVE_PATTERNS:
            m = pat.search(full)
            if m and (eff := _parse_date(m.group(1))):
                break
        return {
            **head,
            "kind": kind, "effective_date": eff or head["circular_date"],
            "symbols": [dm_.group(1).upper()], **change,
            "notes": "discontinuation (merger/delisting)",
        }
    both = re.search(r"\bintroduction\b", title, re.I) and re.search(r"\bexclusion\b", title, re.I)
    if SUBJ_WITHDRAW.search(title):
        kind = "withdrawal"
    elif SUBJ_INTRO.search(title) and not both:
        kind = "introduction"
    elif SUBJ_EXCL.search(title) and not both:
        kind = "exclusion"
    else:
        return {
            **head, "kind": None, "effective_date": None, "symbols": [], "notes": UNREAD,
        }

    # Effective date — try patterns in order
    eff = None
    for pat in EFFECTIVE_PATTERNS:
        m = pat.search(full)
        if m:
            eff = _parse_date(m.group(1))
            if eff:
                break

    # Symbols. Bound the search region to the table area to reduce false hits
    # from boilerplate elsewhere.
    if kind == "introduction":
        # Find the table region. Header may be "Sr. No. Symbol Security Name"
        # OR "Sr. No. Security Name Symbol Lot Size" — column ORDER matters
        # because using SYMBOL_FIRST when the table is Security|Symbol order
        # produces false positives (matches "APL Apollo" → "APL", etc.).
        m1 = re.search(r"Sr\.?\s*No\.?\s+(Symbol|Security|Name|Particulars)", full, re.I)
        first_col = m1.group(1).lower() if m1 else None
        if m1:
            tail = full[m1.end():]
            stop = re.search(
                r"(Other Important Points|Accordingly,\s*members|For and on behalf"
                r"|Page\s*\d+\s*of\s*\d+|The scheme of strikes|The Quantity freeze"
                r"|National Stock Exchange of India Limited\s*\n*\s*For)",
                tail, re.I,
            )
            tail = tail[: stop.start()] if stop else tail
        else:
            tail = full
        # Pattern 0 = SYMBOL_FIRST (only safe when header has Symbol first).
        # Patterns 1-2 = name-then-symbol (with or without trailing numbers).
        if first_col == "symbol":
            patterns_to_try = SYMBOL_ROW_PATTERNS
        else:
            patterns_to_try = SYMBOL_ROW_PATTERNS[1:]  # skip SYMBOL_FIRST
        syms = []
        for pat in patterns_to_try:
            syms.extend(pat.findall(tail))
    else:
        # Exclusion is usually "on SYMBOL" in subject line itself
        # Plus tabular form for multi-symbol exclusions
        syms: list[str] = []
        # First try subject line
        sub_m = re.search(
            r"Exclusion of Futures (?:and|&) Options contracts? on\s+"
            r"([A-Z][A-Z0-9&\-\.,\s]+?)(?:\s+w\.e\.f|\s*\n|\s*$)", full, re.I,
        )
        if sub_m:
            chunk = sub_m.group(1)
            # Could be 'SAMMAANCAP' or 'Four Securities' (just a count)
            for tok in re.findall(r"\b[A-Z][A-Z0-9&\-\.]{1,19}\b", chunk):
                # Filter out the 'Securities'/'Symbol' words
                if tok not in {"Securities", "Symbol", "Symbols"} and len(tok) >= 2:
                    syms.append(tok)
        # Then table
        m1 = re.search(r"Sr\.?\s*No\.?\s+Symbol", full, re.I)
        if m1:
            tail = full[m1.end():]
            stop = re.search(r"(However|For and on behalf|Page\s*\d+\s*of)",
                             tail, re.I)
            tail = tail[: stop.start()] if stop else tail
            for pat in SYMBOL_ROW_PATTERNS:
                hits = pat.findall(tail)
                if hits:
                    syms = hits or syms
                    break

    # Subject-line fallback for single-symbol introductions
    # e.g. "Introduction of Futures & Options Contracts on ICICIGI"
    if not syms:
        subj_m = re.search(
            r"(?:Introduction|Exclusion) of Futures (?:and|&) Options Contracts? on\s+"
            r"([A-Z][A-Z0-9&\-\.,\s]+?)(?:\s+w\.e\.f|\s*-?\s*Update|\s*\n|\s*$)",
            full, re.I,
        )
        if subj_m:
            for tok in re.findall(r"\b[A-Z][A-Z0-9&\-\.]{1,19}\b", subj_m.group(1)):
                if tok not in {"Securities", "Symbol", "Symbols", "Two", "Three",
                               "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
                               "Individual", "Additional"} and len(tok) >= 2:
                    syms.append(tok)

    # Final cleanup — uppercase, dedup, drop common false positives
    BAD = {"NSE", "SEBI", "MRD", "POD", "FAOP", "MII", "PDF", "CSV"}
    cleaned = []
    seen = set()
    for s in syms:
        s = s.upper().strip()
        if s in BAD or s in seen:
            continue
        seen.add(s)
        cleaned.append(s)

    stated = STATED.search(title)
    n = stated.group(1).lower() if stated else None
    if why := _unusual(kind, body, refers, change):
        return {**head, "kind": None, "effective_date": None, "symbols": cleaned, "problem": why}
    return {**head, "kind": kind, "effective_date": eff, "symbols": cleaned,
            **({"stated": int(n) if n.isdigit() else _COUNT[n]} if n else {}), **({"refers": refers} if refers else {}), **change}


def _process(args):
    pdf_path_str, source_url = args
    pdf_path = Path(pdf_path_str)
    out = PARSED_DIR / (pdf_path.stem + ".json")
    if out.exists():
        return (pdf_path.name, "cached")
    try:
        rec = parse_pdf(pdf_path, source_url)
        out.write_text(json.dumps(rec, indent=2))
        if rec["kind"] is None:
            return (pdf_path.name, "skip" if rec.get("notes", UNREAD) not in (UNREAD, IMAGE) else "unread")
        if rec["kind"] == "cancels_circular":
            return (pdf_path.name, "cancels_circular")
        if not rec["effective_date"] or not rec["symbols"]:
            return (pdf_path.name, "incomplete")
        return (pdf_path.name, rec["kind"])
    except Exception as e:
        return (pdf_path.name, f"ERR_{type(e).__name__}")


def main():
    inv = json.loads(INDEX_FILE.read_text())
    url_by_pdf = {Path(r["circFilelink"]).stem: r["circFilelink"]
                  for r in inv if r.get("circFilelink")}

    pdfs = sorted(CIRC_DIR.glob("*.pdf"))
    print(f"PDFs: {len(pdfs)}")
    args = [(str(p), url_by_pdf.get(p.stem, "")) for p in pdfs]

    counts = {"cached": 0, "introduction": 0, "exclusion": 0, "withdrawal": 0,
              "cancels_circular": 0, "skip": 0, "unread": 0, "incomplete": 0}
    failed: list[tuple[str, str]] = []
    unread: list[str] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for name, status in pool.map(_process, args):
            if status in counts:
                counts[status] += 1
                if status in ("unread", "incomplete"):
                    unread.append(name)
            else:
                failed.append((name, status))
    print()
    for k, v in counts.items():
        print(f"  {k:20s}: {v}")
    print(f"  errors            : {len(failed)}")
    if unread:
        print(f"  Not read in full (build_history says which need a person): {', '.join(unread)}")
    for n, e in failed[:10]:
        print(f"    {n}: {e}")
    if failed:
        # A circular we could not open may be the one that changes an entry.
        sys.exit(f"INCOMPLETE: {len(failed)} circulars could not be opened: {', '.join(n for n, _ in failed[:20])}")


if __name__ == "__main__":
    main()
