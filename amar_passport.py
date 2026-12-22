"""
Amar Passport: a "Virtual Consular Officer" built with CrewAI.

Takes a free-text applicant profile (age, profession, urgency, ...) and produces a
Passport Readiness Report in English (Markdown table) and Bangla.

Crew (sequential process):
  1. Policy Guardian           -> eligibility: validity (5/10 yrs), required ID, flags
  2. Chancellor of Exchequer   -> fee: pages x validity x delivery, 15% VAT breakdown
                                  (receives the Policy Guardian's output as context)
  3. Document Architect        -> customised document checklist
  4. Bilingual Report Officer  -> final English Markdown table + Bangla version

The business rules live in deterministic tools, so the agents reason and explain while
the numbers always come from code. Fee data is scraped from the e-Passport portal when
possible and falls back to local_db.json when scraping fails.

Usage:
  python amar_passport.py                         # runs the example scenario
  python amar_passport.py "I am 15 and want a 10-year passport..."
  python amar_passport.py --no-llm "..."          # rule engine only, no API key needed
  python amar_passport.py --offline "..."         # skip scraping, use local DB directly
  python amar_passport.py --test-cases            # run edge cases through the rule engine
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Optional, Type

from pydantic import BaseModel, Field

# Windows consoles default to cp1252, which cannot print Bangla.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent
try:  # optional: read ANTHROPIC_API_KEY / MODEL from a .env file next to the script
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass
DB_PATH = Path(os.getenv("AMAR_PASSPORT_DB", BASE_DIR / "local_db.json"))
FEE_URL = os.getenv("FEE_SOURCE_URL", "https://www.epassport.gov.bd/instructions/passport-fees")
DEFAULT_MODEL = "anthropic/claude-opus-5-5"

EXAMPLE_INPUT = (
    "I am a 24-year-old private sector employee. I need a 64-page passport urgently "
    "because I have a business trip in two weeks. I have an NID and I live in Dhaka."
)


# ════════════════════════════════════════════════════════════════════════════
# 1. Local database + live scraping with fallback
# ════════════════════════════════════════════════════════════════════════════

def load_db() -> dict:
    with open(DB_PATH, encoding="utf-8") as f:
        return json.load(f)


DB = load_db()
DELIVERY_KEYS = ("regular", "express", "super_express")


class ScrapeError(RuntimeError):
    """Raised when live fee data cannot be fetched or parsed."""


def _parse_amount(text: str) -> Optional[int]:
    m = re.search(r"(\d{1,2},?\d{3})", text.replace("৳", ""))
    return int(m.group(1).replace(",", "")) if m else None


def scrape_live_fees(url: str = FEE_URL, timeout: int = 8) -> dict:
    """Try to read the fee table from the official portal.

    The portal is a JavaScript single-page app, so the raw HTML often has no table at all.
    Any failure (network, missing table, incomplete or implausible numbers) raises
    ScrapeError and the caller falls back to the local DB.
    """
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as e:
        raise ScrapeError(f"scraping libraries missing ({e})")

    try:
        resp = requests.get(url, timeout=timeout, headers={"User-Agent": "AmarPassport/1.0 (educational project)"})
        resp.raise_for_status()
    except Exception as e:  # noqa: BLE001 - any network problem means fallback
        raise ScrapeError(f"could not reach portal ({type(e).__name__})")

    soup = BeautifulSoup(resp.text, "html.parser")
    fees: dict = {}
    for row in soup.find_all("tr"):
        text = " ".join(row.get_text(" ").split()).lower()
        pages = "48_pages" if "48" in text else "64_pages" if "64" in text else None
        validity = "10_years" if re.search(r"\b10\s*year", text) else "5_years" if re.search(r"\b5\s*year", text) else None
        amounts = [a for a in (_parse_amount(td.get_text()) for td in row.find_all("td")) if a]
        if pages and validity and len(amounts) >= 3:
            fees.setdefault(pages, {})[validity] = dict(zip(DELIVERY_KEYS, amounts[-3:]))

    complete = all(fees.get(p, {}).get(v) for p in ("48_pages", "64_pages") for v in ("5_years", "10_years"))
    if not complete:
        raise ScrapeError("fee table not found in page HTML (portal renders it with JavaScript)")
    for p in fees.values():
        for row in p.values():
            if not (1000 < row["regular"] < row["express"] < row["super_express"] < 50000):
                raise ScrapeError("scraped numbers failed sanity check")
    return fees


_FEE_CACHE: dict = {}


def get_fee_table(offline: bool = False) -> tuple[dict, str]:
    """Return (fee_table, source_description). Scrape once, then cache."""
    if "table" in _FEE_CACHE:
        return _FEE_CACHE["table"], _FEE_CACHE["source"]
    if offline:
        table, source = DB["fees_2026"], "Local DB (offline mode)"
    else:
        try:
            table, source = scrape_live_fees(), f"Live: {FEE_URL}"
        except ScrapeError as e:
            print(f"[fallback] Live fee scrape failed: {e}. Using local DB.", file=sys.stderr)
            table, source = DB["fees_2026"], f"Local DB fallback (scrape failed: {e})"
    _FEE_CACHE.update(table=table, source=source)
    return table, source


# ════════════════════════════════════════════════════════════════════════════
# 2. Deterministic rule engine (used by the agents' tools and by --no-llm mode)
# ════════════════════════════════════════════════════════════════════════════

RULES = DB["policy_rules"]
DELIVERY = DB["delivery"]


def check_eligibility(age: Optional[int], requested_validity: Optional[int] = None,
                      has_nid: Optional[bool] = None, has_birth_registration: Optional[bool] = None) -> dict:
    """Validity and ID rules by age, with flags for any inconsistency."""
    flags: List[str] = []
    if age is None or age < 0 or age > 120:
        return {"approved_validity_years": None, "allowed_validity_years": [], "required_id": "Unknown",
                "age_group": "unknown",
                "flags": ["Age missing or invalid: eligibility cannot be determined. Please state your age."]}

    if age <= RULES["minor_max_age"]:
        group, allowed = "minor_under_18", [5]
        required_id = "Birth Registration Certificate (English)"
        if has_nid:
            flags.append("Applicants under 18 cannot use NID; an English Birth Registration Certificate is required.")
    elif age >= RULES["senior_min_age"]:
        group, allowed = "senior_over_65", [5]
        required_id = "NID"
    else:
        group, allowed = "adult", [5, 10]
        lo, hi = RULES["nid_or_brc_age_range"]
        required_id = "NID or Birth Registration Certificate (English)" if lo <= age <= hi else "NID"

    if required_id == "NID" and has_nid is False:
        flags.append(f"NID is mandatory at age {age}. Get your NID before applying.")

    if requested_validity is not None and requested_validity not in (5, 10):
        flags.append(f"Requested validity of {requested_validity} years does not exist; only 5 or 10 years are issued.")
        requested_validity = None

    if requested_validity is not None and requested_validity not in allowed:
        reason = "under 18" if group == "minor_under_18" else "over 65"
        flags.append(
            f"INCONSISTENCY: a {requested_validity}-year passport was requested, but applicants {reason} "
            f"(age {age}) are only eligible for a 5-year passport. Validity adjusted to 5 years."
        )
        approved = 5
    else:
        approved = requested_validity or max(allowed)

    return {"age_group": group, "allowed_validity_years": allowed, "approved_validity_years": approved,
            "required_id": required_id, "flags": flags}


def plan_delivery(days_until_travel: Optional[int] = None, urgency: str = "normal",
                  requested_delivery: Optional[str] = None) -> dict:
    """Choose the cheapest delivery type that arrives before the travel date."""
    flags: List[str] = []
    if requested_delivery:
        key = requested_delivery.lower().replace(" ", "_").replace("-", "_")
        if key not in DELIVERY:
            flags.append(f"Unknown delivery type '{requested_delivery}'; choosing automatically.")
            key = None
    else:
        key = None

    if key is None:
        if days_until_travel is not None:
            key = next((k for k in DELIVERY_KEYS if DELIVERY[k]["calendar_days"] + 2 <= days_until_travel),
                       "super_express")
        elif urgency == "emergency":
            key = "super_express"
        elif urgency == "urgent":
            key = "express"
        else:
            key = "regular"

    if days_until_travel is not None:
        info = DELIVERY[key]
        if info["calendar_days"] > days_until_travel:
            flags.append(
                f"{info['label']} delivery takes about {info['working_days']} working days and may not arrive "
                f"within your {days_until_travel} days. Contact your passport office directly."
            )
        elif info["calendar_days"] + 2 > days_until_travel:
            flags.append(
                f"Tight timeline: {info['label']} takes about {info['working_days']} working days and you travel "
                f"in {days_until_travel} days. Apply today and book the earliest enrolment slot."
            )
    return {"delivery_type": key, "label": DELIVERY[key]["label"],
            "working_days": DELIVERY[key]["working_days"], "flags": flags}


def calculate_fee(page_count: int, validity_years: int, delivery_type: str, offline: bool = False) -> dict:
    """Fee lookup with VAT breakdown. Official fees already include 15% VAT."""
    flags: List[str] = []
    if page_count not in (48, 64):
        flags.append(f"Page count {page_count} is not offered; using 48 pages.")
        page_count = 48
    if validity_years not in (5, 10):
        flags.append(f"Validity {validity_years} is not offered; using 5 years.")
        validity_years = 5
    delivery_type = delivery_type.lower().replace(" ", "_").replace("-", "_")
    if delivery_type not in DELIVERY_KEYS:
        flags.append(f"Delivery '{delivery_type}' is not offered; using regular.")
        delivery_type = "regular"

    table, source = get_fee_table(offline)
    total = table[f"{page_count}_pages"][f"{validity_years}_years"][delivery_type]
    vat_rate = DB["_meta"]["vat_rate"]
    base = round(total / (1 + vat_rate))
    return {"page_count": page_count, "validity_years": validity_years, "delivery_type": delivery_type,
            "base_fee": base, "vat_rate": f"{int(vat_rate * 100)}%", "vat_amount": total - base,
            "total_fee": total, "currency": "BDT", "fee_source": source, "flags": flags}


GOVT_WORDS = ("government", "govt", "civil servant", "public servant", "armed forces", "army", "navy",
              "air force", "police", "bcs")


def build_checklist(age: Optional[int], profession: str = "", name_change_reason: Optional[str] = None,
                    has_previous_passport: bool = False) -> dict:
    """Customised document checklist from the local DB plus profession/name-change rules."""
    prof = (profession or "").lower()
    is_govt = any(w in prof for w in GOVT_WORDS)
    docs: List[str] = []
    notes: List[str] = []

    if age is not None and age <= RULES["minor_max_age"]:
        docs += [d for d in DB["required_docs"]["minor_under_18"] if d != "3R Photo"]
        if age < RULES["photo_3r_below_age"]:
            docs.append("3R Photo")
            notes.append("Children under 6 must bring a 3R lab-print photo with a grey background.")
        docs.append("Legal Guardian Certificate (if parents unavailable)")
        notes.append("A parent or legal guardian must be present at biometric enrolment.")
    else:
        lo, hi = RULES["nid_or_brc_age_range"]
        docs.append("NID Card or Birth Registration (English)" if age is not None and lo <= age <= hi else "NID Card")

    if is_govt:
        docs.append("GO (Government Order) / NOC")
        notes.append("Government, semi-government and armed-forces staff must submit a GO or NOC from their employer.")
    elif "retired" in prof:
        docs.append("PRL Order / Pension Book")
    elif "student" in prof:
        docs.append("Student ID Card")
    elif any(w in prof for w in ("doctor", "engineer", "lawyer", "advocate", "accountant")):
        docs.append("Professional Registration Certificate")
    elif any(w in prof for w in ("business", "entrepreneur", "self-employed", "trader")):
        docs.append("Trade License")
    elif "private" in prof or "employee" in prof or "job" in prof:
        docs.append("Profession Proof (Employee ID or employment letter)")

    reason = (name_change_reason or "").lower()
    if "marri" in reason:
        docs += ["Marriage Certificate (Nikahnama)", "Spouse NID"]
    elif "divorc" in reason:
        docs.append("Divorce Certificate (Talaknama)")
    elif reason:
        docs.append("Affidavit for Name Change + Newspaper Notice")

    if has_previous_passport:
        docs.append("Previous Passport (original + photocopy)")

    docs += ["Application Summary", "Payment Slip", "Appointment Slip"]
    docs = list(dict.fromkeys(docs))  # dedupe, keep order
    bn = DB["document_catalog_bn"]
    return {"is_government_employee": is_govt, "documents": docs,
            "documents_bn": [bn.get(d, d) for d in docs], "notes": notes}


# ── Free-text profile parser (gives agents hints; drives --no-llm mode) ──────

WORD_NUM = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "few": 3, "couple of": 2}


def parse_profile(text: str) -> dict:
    t = text.lower()
    p: dict = {"raw_text": text}

    m = re.search(r"(\d{1,3})\s*[- ]?\s*(?:years?|yrs?)\s*[- ]?\s*old", t) or re.search(r"\bage[d]?\s*(?:is\s*)?(\d{1,3})", t)
    p["age"] = int(m.group(1)) if m else None

    m = re.search(r"\b(48|64)\s*[- ]?\s*pages?", t)
    p["page_count"] = int(m.group(1)) if m else 48

    m = re.search(r"\b(5|10|five|ten)\s*[- ]?\s*(?:years?|yrs?)\s*[- ]?\s*(?:passport|validity|valid)", t) \
        or re.search(r"validity\s*(?:of\s*)?(5|10|five|ten)", t)
    p["requested_validity"] = ({"five": 5, "ten": 10}.get(m.group(1)) or int(m.group(1))) if m else None

    if any(w in t for w in GOVT_WORDS):
        prof = "government employee"
    elif "private" in t:
        prof = "private sector employee"
    else:
        m = re.search(r"\b(student|doctor|engineer|lawyer|teacher|retired|housewife|homemaker|farmer|"
                      r"businessman|businesswoman|business owner|entrepreneur|self-employed|unemployed|freelancer)\b", t)
        prof = m.group(1) if m else "not specified"
    p["profession"] = prof

    m = re.search(r"\bin\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|few|couple of)\s+(days?|weeks?|months?)", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else WORD_NUM[m.group(1)]
        p["days_until_travel"] = n * {"d": 1, "w": 7, "m": 30}[m.group(2)[0]]
    elif "tomorrow" in t:
        p["days_until_travel"] = 1
    else:
        p["days_until_travel"] = None

    if any(w in t for w in ("emergency", "medical", "immediately", "tomorrow")):
        p["urgency"] = "emergency"
    elif any(w in t for w in ("urgent", "asap", "quickly", "soon", "hurry")):
        p["urgency"] = "urgent"
    else:
        p["urgency"] = "normal"

    m = re.search(r"\b(super[- ]?express|express|regular)\b(?!\s*trip)", t)
    p["requested_delivery"] = m.group(1).replace("-", "_").replace(" ", "_") if m and "delivery" in t else None

    p["has_nid"] = False if re.search(r"(?:no|don'?t have(?: an?)?|without(?: an?)?)\s+nid", t) else (True if "nid" in t or "national id" in t else None)
    p["has_birth_registration"] = True if re.search(r"birth (registration|certificate)", t) else None

    if re.search(r"(name change|change (my|of) name|changed my name|after (my )?marriage|got married|married)", t):
        p["name_change_reason"] = "marriage" if "marri" in t else ("divorce" if "divorc" in t else "other")
    else:
        p["name_change_reason"] = None
    p["has_previous_passport"] = bool(re.search(r"\b(renew|old passport|previous passport|mrp|expired passport)\b", t))

    m = re.search(r"\b(?:live|living|from|based) in ([a-z]+)", t)
    p["city"] = m.group(1).title() if m else None
    return p


# ════════════════════════════════════════════════════════════════════════════
# 3. Report rendering (rule-engine mode) and Bangla helpers
# ════════════════════════════════════════════════════════════════════════════

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn(n) -> str:
    return (f"{n:,}" if isinstance(n, int) else str(n)).translate(BN_DIGITS)


def flag_bn(flag: str) -> str:
    """Bangla version of the rule engine's flags (the LLM report translates on its own)."""
    patterns = [
        (r"INCONSISTENCY: a (\d+)-year passport was requested, but applicants (under 18|over 65) \(age (\d+)\)",
         lambda m: f"অসঙ্গতি: {bn(m[1])} বছরের পাসপোর্ট চাওয়া হয়েছে, কিন্তু "
                   f"{'১৮ বছরের কম' if m[2] == 'under 18' else '৬৫ বছরের বেশি'} বয়সী আবেদনকারী "
                   f"(বয়স {bn(m[3])}) শুধু ৫ বছর মেয়াদি পাসপোর্ট পাবেন। মেয়াদ ৫ বছর করা হয়েছে।"),
        (r"Applicants under 18 cannot use NID",
         lambda m: "১৮ বছরের কম বয়সীরা NID ব্যবহার করতে পারবেন না; ইংরেজি জন্ম নিবন্ধন সনদ লাগবে।"),
        (r"NID is mandatory at age (\d+)",
         lambda m: f"{bn(m[1])} বছর বয়সে জাতীয় পরিচয়পত্র (NID) বাধ্যতামূলক। আবেদনের আগে NID সংগ্রহ করুন।"),
        (r"Tight timeline: .* you travel in (\d+) days",
         lambda m: f"সময় খুব কম: আপনার যাত্রা {bn(m[1])} দিনের মধ্যে। আজই আবেদন করুন এবং দ্রুততম স্লট নিন।"),
        (r"may not arrive within your (\d+) days",
         lambda m: f"নির্বাচিত ডেলিভারি {bn(m[1])} দিনের মধ্যে নাও পৌঁছাতে পারে। সরাসরি পাসপোর্ট অফিসে যোগাযোগ করুন।"),
        (r"Age missing or invalid",
         lambda m: "বয়স দেওয়া হয়নি বা সঠিক নয়: যোগ্যতা নির্ধারণ করা যায়নি। অনুগ্রহ করে বয়স উল্লেখ করুন।"),
    ]
    for pat, fn in patterns:
        m = re.search(pat, flag)
        if m:
            return fn(m)
    return flag


def run_rule_engine(text: str, offline: bool = False) -> dict:
    p = parse_profile(text)
    elig = check_eligibility(p["age"], p["requested_validity"], p["has_nid"], p["has_birth_registration"])
    deliv = plan_delivery(p["days_until_travel"], p["urgency"], p["requested_delivery"])
    fee = calculate_fee(p["page_count"], elig["approved_validity_years"] or 5, deliv["delivery_type"], offline)
    docs = build_checklist(p["age"], p["profession"], p["name_change_reason"], p["has_previous_passport"])
    return {"profile": p, "eligibility": elig, "delivery": deliv, "fee": fee, "documents": docs,
            "flags": elig["flags"] + deliv["flags"] + fee["flags"]}


def render_report(r: dict) -> str:
    p, e, d, f, docs = r["profile"], r["eligibility"], r["delivery"], r["fee"], r["documents"]
    validity = f"{e['approved_validity_years']} Years" if e["approved_validity_years"] else "Undetermined"
    applicant = f"{p['age'] if p['age'] is not None else '?'} years, {p['profession']}" + (f", {p['city']}" if p["city"] else "")
    flags_en = "<br>".join(f"⚠️ {x}" for x in r["flags"]) or "✅ None: profile is consistent"
    lbl_bn = DELIVERY[f["delivery_type"]]["label_bn"]

    en = f"""## English

| Item | Details |
|---|---|
| Applicant | {applicant} |
| Validity | {validity} |
| Page Count | {f['page_count']} pages |
| Delivery Type | {DELIVERY[f['delivery_type']]['label']} (about {d['working_days']} working days) |
| Base Fee | {f['base_fee']:,} BDT |
| VAT ({f['vat_rate']}) | {f['vat_amount']:,} BDT |
| **Total Fee** | **{f['total_fee']:,} BDT** |
| Required ID | {e['required_id']} |
| Documents Needed | {', '.join(docs['documents'])} |
| Flags | {flags_en} |
| Fee Data Source | {f['fee_source']} |
"""
    flags_bn = "<br>".join(f"⚠️ {flag_bn(x)}" for x in r["flags"]) or "✅ কোনো অসঙ্গতি নেই"
    id_bn = {"NID": "জাতীয় পরিচয়পত্র (NID)",
             "Birth Registration Certificate (English)": "জন্ম নিবন্ধন সনদ (ইংরেজি)",
             "NID or Birth Registration Certificate (English)": "জাতীয় পরিচয়পত্র অথবা জন্ম নিবন্ধন সনদ (ইংরেজি)"}.get(e["required_id"], e["required_id"])
    bangla = f"""## বাংলা

| বিষয় | বিবরণ |
|---|---|
| আবেদনকারী | বয়স {bn(p['age']) if p['age'] is not None else '?'} বছর, {p['profession']} |
| মেয়াদ | {bn(e['approved_validity_years']) + ' বছর' if e['approved_validity_years'] else 'নির্ধারণ করা যায়নি'} |
| পৃষ্ঠা সংখ্যা | {bn(f['page_count'])} পৃষ্ঠা |
| ডেলিভারির ধরন | {lbl_bn} (প্রায় {bn(d['working_days'])} কর্মদিবস) |
| মূল ফি | {bn(f['base_fee'])} টাকা |
| ভ্যাট (১৫%) | {bn(f['vat_amount'])} টাকা |
| **মোট ফি** | **{bn(f['total_fee'])} টাকা** |
| প্রয়োজনীয় পরিচয়পত্র | {id_bn} |
| প্রয়োজনীয় কাগজপত্র | {', '.join(docs['documents_bn'])} |
| সতর্কতা | {flags_bn} |
"""
    notes = "".join(f"- {n}\n" for n in docs["notes"])
    return f"# 🛂 Amar Passport: Passport Readiness Report\n\n{en}\n{bangla}" + (f"\n**Notes:**\n{notes}" if notes else "")


# ════════════════════════════════════════════════════════════════════════════
# 4. CrewAI tools, agents, tasks
# ════════════════════════════════════════════════════════════════════════════

class EligibilityVerdict(BaseModel):
    age: Optional[int] = Field(description="Applicant age in years")
    profession: str
    is_government_employee: bool
    city: Optional[str] = None
    page_count: int = Field(description="48 or 64")
    requested_validity_years: Optional[int] = None
    approved_validity_years: Optional[int] = Field(description="5 or 10, after applying age rules")
    required_id: str
    days_until_travel: Optional[int] = None
    urgency: str = Field(description="normal | urgent | emergency")
    requested_delivery: Optional[str] = None
    name_change_reason: Optional[str] = None
    has_previous_passport: bool = False
    flags: List[str] = Field(default_factory=list, description="Every inconsistency or policy violation found")
    reasoning: str


class FeeBreakdown(BaseModel):
    page_count: int
    validity_years: int
    delivery_type: str
    estimated_working_days: int
    base_fee: int
    vat_amount: int
    total_fee: int
    fee_source: str
    flags: List[str] = Field(default_factory=list)


class DocumentChecklist(BaseModel):
    documents: List[str]
    documents_bn: List[str]
    notes: List[str] = Field(default_factory=list)


def build_crew(user_text: str, offline: bool = False):
    from crewai import LLM, Agent, Crew, Process, Task
    from crewai.tools import BaseTool

    # ── Tools: thin wrappers around the rule engine ──────────────────────
    class EligibilityInput(BaseModel):
        age: int = Field(description="Applicant age in years")
        requested_validity: Optional[int] = Field(None, description="Validity the applicant asked for (5 or 10), if any")
        has_nid: Optional[bool] = Field(None, description="Whether the applicant has an NID")
        has_birth_registration: Optional[bool] = Field(None, description="Whether the applicant has a birth registration")

    class PassportPolicyTool(BaseTool):
        name: str = "passport_policy_rules"
        description: str = ("Official Bangladesh e-passport age rules. Returns allowed and approved validity, "
                            "the required ID document and flags for any inconsistency.")
        args_schema: Type[BaseModel] = EligibilityInput

        def _run(self, age: int, requested_validity: Optional[int] = None, has_nid: Optional[bool] = None,
                 has_birth_registration: Optional[bool] = None) -> str:
            return json.dumps(check_eligibility(age, requested_validity, has_nid, has_birth_registration))

    class DeliveryInput(BaseModel):
        days_until_travel: Optional[int] = Field(None, description="Calendar days until the applicant travels")
        urgency: str = Field("normal", description="normal | urgent | emergency")
        requested_delivery: Optional[str] = Field(None, description="regular | express | super_express, if the applicant named one")

    class DeliveryPlannerTool(BaseTool):
        name: str = "delivery_planner"
        description: str = "Picks the cheapest delivery speed that arrives before the travel date."
        args_schema: Type[BaseModel] = DeliveryInput

        def _run(self, days_until_travel: Optional[int] = None, urgency: str = "normal",
                 requested_delivery: Optional[str] = None) -> str:
            return json.dumps(plan_delivery(days_until_travel, urgency, requested_delivery))

    class FeeInput(BaseModel):
        page_count: int = Field(description="48 or 64")
        validity_years: int = Field(description="5 or 10 (use the APPROVED validity)")
        delivery_type: str = Field(description="regular | express | super_express")

    class FeeCalculatorTool(BaseTool):
        name: str = "passport_fee_calculator"
        description: str = ("Looks up the 2026 official fee (live portal, falling back to the local DB) and "
                            "returns base fee, 15% VAT and total in BDT.")
        args_schema: Type[BaseModel] = FeeInput

        def _run(self, page_count: int, validity_years: int, delivery_type: str) -> str:
            return json.dumps(calculate_fee(page_count, validity_years, delivery_type, offline))

    class ChecklistInput(BaseModel):
        age: Optional[int] = Field(None, description="Applicant age")
        profession: str = Field("", description="Applicant profession, e.g. 'government employee', 'student'")
        name_change_reason: Optional[str] = Field(None, description="marriage | divorce | other, if the name changed")
        has_previous_passport: bool = Field(False, description="True for renewals")

    class DocumentChecklistTool(BaseTool):
        name: str = "document_checklist_builder"
        description: str = "Builds the customised document checklist (English and Bangla) from the local DB."
        args_schema: Type[BaseModel] = ChecklistInput

        def _run(self, age: Optional[int] = None, profession: str = "", name_change_reason: Optional[str] = None,
                 has_previous_passport: bool = False) -> str:
            return json.dumps(build_checklist(age, profession, name_change_reason, has_previous_passport), ensure_ascii=False)

    llm = LLM(model=os.getenv("MODEL", DEFAULT_MODEL))
    hints = {k: v for k, v in parse_profile(user_text).items() if k != "raw_text"}

    # ── Agents ────────────────────────────────────────────────────────────
    policy_guardian = Agent(
        role="Bangladesh Passport Policy Expert (The Policy Guardian)",
        goal=("Determine the permitted passport validity (5 vs 10 years) and the required identification "
              "(NID vs Birth Registration) from the applicant's age, and flag every request that breaks policy."),
        backstory=("A senior officer of the Department of Immigration & Passports with 20 years at the Agargaon "
                   "head office. You have turned away countless applications for small mistakes, so you check "
                   "every rule. You know that applicants under 18 or over 65 can only get a 5-year passport, "
                   "that minors must use an English Birth Registration Certificate, and that NID is mandatory "
                   "from age 20. You never bend a rule; you flag the problem and explain it politely."),
        tools=[PassportPolicyTool()], llm=llm, verbose=True, allow_delegation=False,
    )
    chancellor = Agent(
        role="Financial Auditor (The Chancellor of the Exchequer)",
        goal="Calculate the exact BDT passport fee including 15% VAT from page count, approved validity and delivery speed.",
        backstory=("A chartered accountant seconded to the passport office's revenue unit. You audit every "
                   "challan against the 2026 official fee schedule and never quote a number from memory: "
                   "you always run the fee calculator. You trust the Policy Guardian's approved validity "
                   "over whatever the applicant asked for."),
        tools=[DeliveryPlannerTool(), FeeCalculatorTool()], llm=llm, verbose=True, allow_delegation=False,
    )
    document_architect = Agent(
        role="Documentation Officer (The Document Architect)",
        goal="Produce a complete, customised document checklist so the applicant is not sent home at the counter.",
        backstory=("You run the document verification desk. You know which papers each case needs: GO/NOC "
                   "for government staff, a marriage certificate for a name change after marriage, parents' "
                   "NIDs and a birth registration for minors. You build checklists with the checklist tool and "
                   "add practical advice."),
        tools=[DocumentChecklistTool()], llm=llm, verbose=True, allow_delegation=False,
    )
    report_officer = Agent(
        role="Bilingual Consular Report Writer",
        goal="Merge the specialists' findings into one clear Passport Readiness Report in English and Bangla.",
        backstory=("A consular communications officer fluent in English and Bangla. You copy figures exactly "
                   "as the specialists give them, never recalculate, and always surface warnings at the top."),
        llm=llm, verbose=True, allow_delegation=False,
    )

    # ── Tasks ─────────────────────────────────────────────────────────────
    eligibility_task = Task(
        description=(
            "Applicant statement:\n\"\"\"{user_text}\"\"\"\n\n"
            "Regex pre-parse (hints only, may be wrong or incomplete; trust the statement):\n{hints}\n\n"
            "1. Extract age, profession, city, page count (default 48), any requested validity, urgency, "
            "days until travel, any delivery type named, whether they have an NID or birth registration, "
            "any name change and whether this is a renewal.\n"
            "2. Call passport_policy_rules with the age, requested validity and ID details.\n"
            "3. Report the approved validity and required ID. Copy every flag from the tool into `flags`, "
            "and add your own if the statement contradicts itself (for example, a 15-year-old asking for "
            "a 10-year passport)."
        ),
        expected_output="A structured eligibility verdict including the approved validity, required ID and all flags.",
        agent=policy_guardian, output_pydantic=EligibilityVerdict,
    )
    fee_task = Task(
        description=(
            "Using the Policy Guardian's verdict (context):\n"
            "1. Call delivery_planner with days_until_travel, urgency and requested_delivery.\n"
            "2. Call passport_fee_calculator with page_count, the APPROVED validity (not the requested one) "
            "and the chosen delivery type.\n"
            "3. Return the breakdown exactly as the tool gives it, with any new flags."
        ),
        expected_output="A fee breakdown: base fee, 15% VAT, total in BDT, delivery type, working days and data source.",
        agent=chancellor, context=[eligibility_task], output_pydantic=FeeBreakdown,
    )
    docs_task = Task(
        description=(
            "Using the Policy Guardian's verdict (context), call document_checklist_builder with age, "
            "profession, name_change_reason and has_previous_passport. Return the documents in English and "
            "Bangla, plus short practical notes."
        ),
        expected_output="A document checklist in English and Bangla with notes.",
        agent=document_architect, context=[eligibility_task], output_pydantic=DocumentChecklist,
    )
    report_task = Task(
        description=(
            "Write the final Passport Readiness Report in Markdown from the three specialists' outputs.\n"
            "Format exactly:\n"
            "# 🛂 Amar Passport: Passport Readiness Report\n"
            "## English\n"
            "A two-column Markdown table (| Item | Details |) with rows: Applicant, Validity, Page Count, "
            "Delivery Type, Base Fee, VAT (15%), **Total Fee**, Required ID, Documents Needed, Flags, "
            "Fee Data Source. Write amounts like '10,350 BDT'. If there are no flags, write "
            "'✅ None: profile is consistent'; otherwise prefix each flag with ⚠️.\n"
            "## বাংলা\n"
            "The same table translated into Bangla (| বিষয় | বিবরণ |) using Bangla numerals and 'টাকা'. "
            "Use the Bangla document names from the Document Architect.\n"
            "Finish with a short **Notes:** list. Copy every number exactly; do not recalculate."
        ),
        expected_output="A Markdown report with an English table and a Bangla table.",
        agent=report_officer, context=[eligibility_task, fee_task, docs_task],
        output_file=str(BASE_DIR / "passport_report.md"),
    )

    crew = Crew(
        agents=[policy_guardian, chancellor, document_architect, report_officer],
        tasks=[eligibility_task, fee_task, docs_task, report_task],
        process=Process.sequential, verbose=True,
    )
    return crew, {"user_text": user_text, "hints": json.dumps(hints)}, fee_task


PROVIDER_KEYS = {"anthropic": ["ANTHROPIC_API_KEY"], "openai": ["OPENAI_API_KEY"],
                 "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"], "groq": ["GROQ_API_KEY"]}


def check_llm_credentials() -> None:
    """Fail fast with a clear message instead of letting every agent retry without a key."""
    model = os.getenv("MODEL", DEFAULT_MODEL)
    provider = model.split("/")[0] if "/" in model else "openai"
    needed = PROVIDER_KEYS.get(provider)
    if needed and not any(os.getenv(k) for k in needed):
        raise RuntimeError(f"MODEL={model} needs {' or '.join(needed)} (set it in your shell or in .env)")


def run_crew(user_text: str, offline: bool = False) -> str:
    check_llm_credentials()
    crew, inputs, fee_task = build_crew(user_text, offline)
    result = crew.kickoff(inputs=inputs)
    report = result.raw

    # Guardrail: the total in the report must match the fee calculator's figure.
    fee = fee_task.output.pydantic if fee_task.output else None
    if fee and f"{fee.total_fee:,}" not in report and str(fee.total_fee) not in report:
        report += (f"\n\n> ⚠️ Audit check: the calculator's total is **{fee.total_fee:,} BDT**, "
                   "which does not appear in the report above. Use the calculator's figure.")
    return report


# ════════════════════════════════════════════════════════════════════════════
# 5. CLI
# ════════════════════════════════════════════════════════════════════════════

TEST_CASES = [
    EXAMPLE_INPUT,
    "I am a 15-year-old student and I want a 10-year passport with 48 pages. I have a birth registration.",
    "I am 70 years old, retired, and I need a 10-year passport, regular delivery is fine.",
    "I am a 35-year-old government employee. I need a 48 page passport, my flight is in 3 days.",
    "I am a 28-year-old doctor. I got married and changed my name, I want to renew my old passport.",
    "I am a 4-year-old's parent applying for my child. Age 4, normal delivery.",
    "I am a 22-year-old freelancer with no NID. I need a passport.",
]


def main() -> None:
    ap = argparse.ArgumentParser(description="Amar Passport: CrewAI Virtual Consular Officer")
    ap.add_argument("profile", nargs="?", default=EXAMPLE_INPUT, help="Applicant statement in plain English")
    ap.add_argument("--no-llm", action="store_true", help="Run the deterministic rule engine only (no API key needed)")
    ap.add_argument("--offline", action="store_true", help="Skip live scraping; use the local DB directly")
    ap.add_argument("--test-cases", action="store_true", help="Run the built-in edge cases through the rule engine")
    args = ap.parse_args()

    if args.test_cases:
        for case in TEST_CASES:
            print("\n" + "═" * 90 + f"\nINPUT: {case}\n" + "═" * 90)
            print(render_report(run_rule_engine(case, offline=True)))
        return

    print(f"\n📝 Applicant statement:\n{args.profile}\n")
    if args.no_llm:
        report = render_report(run_rule_engine(args.profile, args.offline))
        (BASE_DIR / "passport_report.md").write_text(report, encoding="utf-8")
    else:
        try:
            report = run_crew(args.profile, args.offline)
        except Exception as e:  # noqa: BLE001 - e.g. missing API key or provider outage
            print(f"\n[fallback] Crew run failed ({type(e).__name__}: {e}).\n"
                  "Falling back to the deterministic rule engine.\n", file=sys.stderr)
            report = render_report(run_rule_engine(args.profile, args.offline))
        (BASE_DIR / "passport_report.md").write_text(report, encoding="utf-8")

    print("\n" + "═" * 90 + "\n" + report + "\n" + "═" * 90)


if __name__ == "__main__":
    main()
