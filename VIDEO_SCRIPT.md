# 🎬 Video Script: Amar Passport (about 4–5 minutes)

**Notebook:** https://colab.research.google.com/drive/1dsTBoE2qyWXTqkJW595uavHGh7xOBChZ

## Recording er age (before you record)
- Notebook ta khulun. Shob output age thekei save kora ache, tai abar run korar dorkar nei.
- Screen recorder (OBS, ba Windows e `Win + Alt + R`, ba Xbox Game Bar) on korun.
- Browser zoom 110–125% korun jate code pora jay.
- GitHub repo ta arekta tab e khule rakhun: https://github.com/Tarikul-Islam-Tapu/Amar-Passport
- Bam pasher **Table of contents** (☰ icon) khule rakhun. Er theke section e jump kora shohoj hobe.

> Niche **Screen** = screen e ki dekhaben, **Say** = ki bolben (English e). Nijer moto kore bolte paren, word-by-word mukhosto korar dorkar nei.

---

## 1. Introduction (0:00 – 0:25)
**Screen:** Notebook er ekdom upore title cell ("Amar Passport: a CrewAI Virtual Consular Officer").

**Say:**
> "Hi, I'm Tarikul Islam Tapu. This is Amar Passport, a multi-agent system built with CrewAI that works like a virtual consular officer for the Bangladesh e-Passport. Passport rules change with age, profession and delivery speed, so this system reads an applicant's profile in plain English and gives a Passport Readiness Report in both English and Bangla."

## 2. The four agents (0:25 – 1:05)
**Screen:** Title cell er agent table ta mouse diye dekhan, ek ek row.

**Say:**
> "The crew has four agents. The Policy Guardian decides the validity, 5 or 10 years, and which ID is needed, NID or Birth Registration. The Chancellor of the Exchequer calculates the exact fee including 15% VAT. The Document Architect builds a customised checklist, for example a GO or NOC for government staff, or the Nikahnama after a name change. Finally, the Bilingual Report Officer writes the final report in English and Bangla."

## 3. Setup and local database (1:05 – 1:35)
**Screen:** Section **1** (✅ Dependencies installed) → Section **2** (API key) → Section **3** (`local_db.json` cell, `fees_2026` part ta dekhan).

**Say:**
> "First we install CrewAI. The agents run on Google Gemini, and the key is read from Colab secrets so it never appears in the code. Section 3 is the local fallback database: the 2026 fee table from the assignment, the required documents, and the age rules. These fees already include 15% VAT, so 3,500 taka plus 525 VAT is 4,025."

## 4. Rule engine and tools (1:35 – 2:05)
**Screen:** Section **6** e scroll korun, `check_eligibility` function dekhan, especially `INCONSISTENCY` lekha line ta.

**Say:**
> "The business rules are written as Python functions, and each agent calls them as tools. This is important: the agents reason and explain, but every number comes from code, so the AI can never invent a fee. Here is the check for applicants under 18 or over 65: if they ask for a 10-year passport, it flags an inconsistency and adjusts the validity to 5 years."

## 5. Agents, personas and delegation (2:05 – 2:50)
**Screen:** Section **8b** e jan. Prothome `policy_guardian = Agent(` er `role`, `goal`, `backstory` dekhan. Tarpor niche `fee_task` e `context=[eligibility_task]` line ta highlight korun (mouse diye select korun). Sheshe `verbose=True` dekhan.

**Say:**
> "Each agent has its own role, goal and backstory. For example, the Policy Guardian is a senior passport officer who never bends a rule."

> "This line is the task delegation. The fee task receives the Policy Guardian's output as context, so the Chancellor always charges for the approved validity, not just what the applicant asked for. Every agent and the crew use verbose equals True, so we can watch the agents think."

## 6. Scraping fallback (2:50 – 3:15)
**Screen:** Section **10** er output: `[fallback] Live fee scrape failed ... Using local DB.` line ta dekhan.

**Say:**
> "The fee calculator first tries to scrape the official e-Passport portal. Here the portal refuses the automated request, so scraping fails, and the system automatically falls back to the local database, as the assignment asks."

## 7. Run 1: the example scenario (3:15 – 3:50)
**Screen:** Section **11** er output. Prothome applicant statement, tarpor English table e **Validity 10 Years**, **Express**, **10,350 BDT**, **Documents Needed** dekhan. Tarpor niche **বাংলা** table e scroll korun.

**Say:**
> "Here is the example from the assignment: a 24-year-old private sector employee who needs a 64-page passport for a business trip in two weeks. The result: a 10-year passport, Express delivery because Regular takes about 15 working days, and a total of 10,350 taka, which is 9,000 plus 1,350 VAT. The documents are NID, profession proof and the application summary. And below is the same report in Bangla."

> "In this saved run the Gemini key wasn't available, so you can see the fallback line at the top: when the AI model can't be reached, the system still produces the same report from the rule engine."

## 8. Run 2: error handling (3:50 – 4:20)
**Screen:** Section **12** er output, **Flags** row er ⚠️ INCONSISTENCY lekha ta, tarpor **Validity 5 Years** ar **4,025 BDT**.

**Say:**
> "Now the error-handling case: a 15-year-old asks for a 10-year passport. The system flags it as an inconsistency, because applicants under 18 can only get 5 years. The validity is adjusted, and because the fee uses the approved validity, the fee is 4,025 taka for 5 years, not the 10-year price. The checklist also switches to Birth Registration and parents' NID."

## 9. Edge cases (4:20 – 4:40)
**Screen:** Section **13** e scroll korte korte 2–3 ta case dekhan: 70 bochor (over 65 flag), government employee (GO/NOC, Super Express), doctor married (Nikahnama).

**Say:**
> "Section 13 runs more edge cases: a 70-year-old who is also limited to 5 years, a government employee who needs a GO or NOC and travels in 3 days so Super Express is chosen, and a married doctor who needs the marriage certificate for the name change."

## 10. Closing (4:40 – 4:55)
**Screen:** GitHub repo tab.

**Say:**
> "The full code, the local database and this notebook are on GitHub. Thank you for watching."

---

### Tips
- Mouse diye je line er kotha bolchen, sei line ta highlight korun.
- Kono jaygay atke gele recording pause kore abar shuru korun. Pore edit kore jora dite paren.
- Video 5 minute er beshi na korai bhalo.
