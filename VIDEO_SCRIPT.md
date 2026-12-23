# 🎬 Video Script: Amar Passport (about 4 minutes)

**Before recording**
- Open `Amar_Passport.ipynb` in Google Colab and add your `ANTHROPIC_API_KEY` as a Colab secret.
- Run every cell once so the install is finished, then restart the recording from section 4.
- Have the GitHub repo open in another tab: https://github.com/Tarikul-Islam-Tapu/Amar-Passport

---

## 1. Introduction (0:00 – 0:25)
**Screen:** notebook title cell.

> "Hi, I'm Tarikul Islam Tapu. This is Amar Passport, a multi-agent system built with CrewAI that acts as a
> virtual consular officer for the Bangladesh e-Passport. Rules change with age, profession and delivery
> speed, so the system reads an applicant's profile in plain English and produces a Passport Readiness
> Report in English and Bangla."

## 2. The crew (0:25 – 1:15)
**Screen:** the agent table in the first cell, then scroll to section 8b (agent definitions).

> "There are four agents. The Policy Guardian decides the validity, 5 or 10 years, and which ID is
> needed, NID or Birth Registration. The Chancellor of the Exchequer calculates the exact fee including
> 15% VAT. The Document Architect builds a customised checklist, for example a GO or NOC for government
> staff or the Nikahnama after a name change. Finally, a Bilingual Report Officer writes the final report."

> "Each agent has its own role, goal and backstory. The agents reason, but every number comes from a
> tool written in Python, so the AI can't invent a fee."

## 3. Task delegation (1:15 – 1:40)
**Screen:** highlight `context=[eligibility_task]` in `fee_task`.

> "This is the delegation. The fee task receives the Policy Guardian's output as context, so the
> Chancellor always charges for the approved validity, not just what the applicant asked for."

## 4. Live run: the example scenario (1:40 – 2:40)
**Screen:** run section 11. Scroll slowly through the verbose output.

> "Here is the example: a 24-year-old private sector employee who needs a 64-page passport for a business
> trip in two weeks. With verbose mode on you can see each agent thinking. The Policy Guardian calls the
> policy tool and approves 10 years. The Chancellor picks Express because Regular takes about 15 working
> days, and calculates 9,000 taka plus 1,350 VAT, so 10,350 taka in total."

**Screen:** the final English table, then the Bangla table.

> "The final report is a Markdown table in English, followed by the same report in Bangla."

## 5. Error handling (2:40 – 3:20)
**Screen:** run section 12, then point to the ⚠️ Flags row.

> "What if a 15-year-old asks for a 10-year passport? The Policy Guardian flags it as an inconsistency,
> because applicants under 18 only get 5 years. The validity is adjusted, and since the Chancellor uses
> the Policy Guardian's output, the fee is charged for 5 years: 4,025 taka."

## 6. Fallback (3:20 – 3:50)
**Screen:** section 10 output with the `[fallback]` line.

> "The fee calculator first tries to scrape the official e-Passport portal. When that fails, as it does
> here, it falls back to the local database. And if the AI provider itself is unavailable, the system
> still produces the report from the rule engine."

**Screen:** section 13, scroll through a couple of edge cases (over 65, government employee, name change).

## 7. Closing (3:50 – 4:05)
**Screen:** the GitHub repo.

> "The full code, the local database and this notebook are on GitHub. Thank you."
