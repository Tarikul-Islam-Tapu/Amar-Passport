# 🛂 Amar Passport: a CrewAI "Virtual Consular Officer"

A multi-agent system that reads an applicant's profile in plain English and produces a
**Passport Readiness Report** in English (Markdown table) and Bangla.

## Files

| File | Purpose |
|---|---|
| `Amar_Passport.ipynb` | Colab-ready notebook version, split into explained sections (runs on free Gemini, `gemini/gemini-2.5-flash`) |
| `amar_passport.py` | The whole system: scraper with fallback, rule engine, CrewAI tools, agents, tasks, CLI |
| `VIDEO_SCRIPT.md` | Narration and screen plan for the workflow video |
| `local_db.json` | Local fallback database: 2026 fees, required documents, policy rules, delivery times, Bangla names |
| `requirements.txt` | Python dependencies |
| `.env.example` | Template for `MODEL` and the API key |
| `passport_report.md` | The last report generated (written on every run) |

## Setup

```powershell
pip install -r requirements.txt
copy .env.example .env      # then put your API key in .env
python amar_passport.py
```

The default model is `anthropic/claude-opus-5-5`. Set `MODEL` in `.env` to use another
provider, for example `openai/gpt-4o-mini` or `gemini/gemini-2.5-flash`, along with that
provider's key.

## Usage

```powershell
python amar_passport.py                                   # the assignment's example scenario
python amar_passport.py "I am a 15-year-old and want a 10-year passport"
python amar_passport.py --offline "..."                   # skip scraping, use local DB
python amar_passport.py --no-llm "..."                    # rule engine only, no API key
python amar_passport.py --test-cases                      # 7 edge cases, no API key
```

## Workflow

```
 Applicant statement (free text)
            │
            ▼
 ┌──────────────────────────┐   tool: passport_policy_rules
 │ 1. Policy Guardian       │── age → validity (5/10), NID vs Birth Registration, flags
 └────────────┬─────────────┘
              │ context (EligibilityVerdict)
      ┌───────┴────────────────────────────┐
      ▼                                    ▼
 ┌──────────────────────────┐   ┌──────────────────────────┐
 │ 2. Chancellor of the     │   │ 3. Document Architect    │
 │    Exchequer             │   │  tool: document_         │
 │  tools: delivery_planner │   │        checklist_builder │
 │         passport_fee_    │   └────────────┬─────────────┘
 │         calculator       │                │
 └────────────┬─────────────┘                │
              │  (live scrape → local DB fallback)
              └──────────────┬───────────────┘
                             ▼
              ┌──────────────────────────┐
              │ 4. Bilingual Report      │── English Markdown table + Bangla table
              │    Officer               │
              └────────────┬─────────────┘
                           ▼
              Audit check: the report's total must match the calculator's total
```

### How each requirement is met

| Requirement | Where |
|---|---|
| At least 3 specialised agents | `build_crew()`: Policy Guardian, Chancellor, Document Architect, plus a Bilingual Report Officer |
| Persona design | Each `Agent` has a detailed `role`, `goal` and `backstory` |
| Task delegation | `fee_task` has `context=[eligibility_task]`, so the Chancellor uses the **approved** validity, not the requested one |
| English Markdown table | `report_task` sets the exact table format; `render_report()` produces the same format without an LLM |
| Error handling / flags | `check_eligibility()` flags a 10-year request from anyone under 18 or over 65 and lowers it to 5 years. It also flags a missing NID, an NID offered by a minor, impossible deadlines and unknown options |
| Scraping fallback | `get_fee_table()` tries `scrape_live_fees()` on epassport.gov.bd. On any failure (network, page rendered by JavaScript, implausible numbers) it logs `[fallback]` and uses `local_db.json` |
| Extra resilience | No API key or a provider outage → the deterministic rule engine produces the report. The fee total in the report is checked against the calculator |
| `verbose=True` | On every agent and on the crew |

### Fee logic

The official fees in `local_db.json` **include** 15% VAT. The calculator shows the split:
`base = total / 1.15`, `VAT = total − base`. Example: 64 pages, 10 years, Express →
9,000 + 1,350 VAT = **10,350 BDT**.

Delivery is the cheapest speed that arrives at least 2 days before travel
(Regular ≈ 15 working days, Express ≈ 7, Super Express ≈ 2). Words like "urgent" or
"emergency" decide when no date is given.

### Policy rules (`local_db.json → policy_rules`)

- Under 18: 5-year validity only, English Birth Registration Certificate, parents' NIDs; 3R photo under age 6
- Age 18–19: NID or Birth Registration accepted
- Age 20+: NID mandatory
- Over 65: 5-year validity only
- Government staff: GO/NOC. Name change after marriage: Nikahnama + spouse NID. Renewal: previous passport

## Example output (assignment scenario)

| Item | Details |
|---|---|
| Validity | 10 Years |
| Delivery Type | Express (about 7 working days) |
| **Total Fee** | **10,350 BDT** |
| Documents Needed | NID Card, Profession Proof, Application Summary, Payment Slip, Appointment Slip |

## Suggested video outline (3–5 minutes)

1. **Problem (20 s):** rules differ by age, profession and delivery speed.
2. **Architecture (60 s):** walk through the workflow diagram above and the four agents' personas.
3. **Live run (90 s):** `python amar_passport.py` with `verbose=True`. Point out the Policy Guardian
   calling its tool, the Chancellor receiving its output as context, and the `[fallback]` line when
   the scrape fails.
4. **Error handling (45 s):** run the 15-year-old asking for a 10-year passport and show the ⚠️ flag
   and the validity lowered to 5 years.
5. **Resilience (30 s):** `--test-cases`, and what happens without an API key.

> Fees and rules come from the assignment's local DB and the public e-Passport guidelines.
> Check https://www.epassport.gov.bd before you actually apply.
