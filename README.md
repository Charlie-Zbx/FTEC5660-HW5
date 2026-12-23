# FTEC5660 Homework 5 · A self-improving analyst

## Homework 5 solution

A single rewrite took check accuracy from **57% to 100%** on the Harbour Equity Research desk. The selected analyst answered **99 of 100** public test questions correctly. Its only mistake was reporting a change in share as a fraction when the desk wanted percentage points.

[Implementation](hw5.py) · [Round history](history.csv) · [Learned instructions](best_instructions.txt) · [Test answers](results.csv) · [Reflection (PDF)](Reflection.pdf) · [Run locally](#run-locally)

### Task 1 and Task 2 · Design and evidence

#### How the loop works

![Flow from reading a table through type-specific formula proposals, replay, check selection and final test.](figures/method.png)

I start by scoring the general instructions on `check`. On `learn`, the analyst returns the raw cells and, for a type with no learned rule, its own formula in a single JSON reply. Python binds the numbers to the formula and calls the supplied `calc()`. For each type with an error, I show the optimizer up to five mistakes and three correct examples with the question, extracted values, prediction and desk answer. I ask it to infer up to four formulas per type, paying attention to signs, units, bases and elapsed years. Each formula is tried on **all usable learn rows of its type** using the saved values. A formula must improve the number correct and fit at least 60% of those rows, with at least two rows available. I combine the best qualifying changes into one instruction and keep it only if it gains at least two percentage points on the full check set. If the candidate misses this margin, I keep the previous version and resample within each type.

After an accepted rewrite, I score learn again if another round is needed. An unusable reply or a proposal that fails on learn consumes a round but skips check. Its check score stays blank. I stop after **two evaluated rewrites in a row fail the margin**, at 99% check accuracy, after five attempts, or when no usable errors remain. The loop reserves 20 calls beyond the projected round cost and checks an 18-minute time budget before starting each new stage after the initial check. The runner evaluates the selected instructions on test only after learning ends.

<details>
<summary>Full optimizer prompt and input format</summary>

The system message for `llm_creative` is reproduced from [hw5.py](hw5.py).

```text
You are editing an analyst's formula sheet using marked work.
For each listed question type infer the arithmetic convention that explains
the desk numbers across companies. Contrast errors with successes. Consider
different units, signs, bases, scales and time conventions. n is the number
of elapsed years, not a fixed constant. The extracted inputs may contain noise.
Suggest up to four distinct plausible expressions per listed type, best first.
Use only the given lower-case variables, small numeric constants, parentheses,
+ - * / ** and abs(). Use ** for powers. No rounding, assignments or examples.
Return ONLY JSON mapping the exact type names to arrays of expression strings.
Do not output any explanation, company names, row IDs or data values.
```

The user message contains the current instructions and the sampled examples. Each group identifies the question type, variable meanings and error count. The individual rows follow this format.

```text
<question> | <extracted inputs> | predicted <model answer> | desk <reference answer>
```

If the previous reply contained no usable expression, the next request adds this reminder.

```text
The previous reply had no usable expression. Return a JSON object with the listed type names as keys and arrays of formula strings as values.
```

</details>

#### Public run

![The initial check score was 57%, the first rewrite reached 100% and was kept. The final public test score was 99 out of 100.](figures/accuracy.png)

| Stage | Correct | Accuracy | Decision |
| --- | ---: | ---: | --- |
| Initial check | 57/100 | 57% | Establish the reference score |
| Learn before round 1 | 47/80 | 58.75% | Gather examples |
| Round 1 check | 100/100 | 100% | Keep and stop |
| Final test | 99/100 | 99% | Report only |

The clean-clone run took **1.5 minutes**. The improvement loop made **281 calls** (100 initial check, 80 learn, one optimizer, 100 candidate check). The runner used a separate 100 calls for testing. [Run log](evidence/public-run.txt) · [History](history.csv) · [Results](results.csv)

The public test covered all six families. The analyst got 25/25 change, 20/20 growth, 19/20 share, 15/15 “by how much,” 10/10 average and 10/10 ratio questions right. These are results for one public desk. They cannot establish accuracy on an unseen desk.

#### What the analyst learned

The [final instruction](best_instructions.txt) stores two learned formulas. Here, `a` and `b` are the earlier and later values of the named item, and `n` is the difference between the years.

| Question type | Saved formula | Interpretation |
| --- | --- | --- |
| Change | `((b-a)/a)*100` | Signed percentage change relative to the earlier value. |
| Growth | `((b/a)**(1/n)-1)*100` | Compound annual growth over the elapsed years, in percent. |
| Share | No saved rule | The model supplies a formula for each question. |
| Average | No saved rule | The model supplies a formula for each question. |
| Ratio | No saved rule | The model supplies a formula for each question. |
| By how much | No saved rule | The model supplies a formula for each question. |

On **T100**, drydocking fell from 119,303 out of 1,359,418 to 52,331 out of 1,369,567. The analyst used each year’s own denominator and returned −4.955046 percentage points, matching the desk’s −4.955. On **T003**, interest income fell from 1,826 to 1,737. Here the expected answer was the magnitude, 89. The sign depends on how the question is phrased.

Both saved formulas preserved the sign and intermediate precision on all 45 change and growth questions. They divide by the starting value, so a zero base remains a limitation. The four other types still depend on a formula generated for each question. The one test error came from this group.

#### Adapting to different reporting conventions

Before the official run, I started the same program from its general instruction on the **80 learn and 100 check questions with alternative targets**. I kept the real tables and wording, but scored change by the magnitude in table units, growth by the total percentage, share by the relative percentage change in the fraction, “by how much” by the signed difference, and ratios as percentages. The average rule stayed the same.

The alternative check score rose from **49/100 to 100/100**. For example, the optimizer learned `abs(b-a)` for change on that desk. The original public run learned a percentage formula. This comparison tests adaptation when conventions change on familiar tables. It does not measure generalization to new reports. No test rows entered this experiment. [Alternative history](evidence/alternative-history.csv) · [Paired check answers](evidence/alternative-check.csv)

#### Error analysis

**T021 was the only error in the [submitted results](results.csv).** The question asks how software delivery, support and maintenance changed as a share of total stock-based compensation expense.

| Year | Expense / total | Share |
| --- | --- | ---: |
| 2017 | 2,879 / 39,465 | 7.2951% |
| 2018 | 2,184 / 39,331 | 5.5529% |

The answer, **−0.017421998**, matches the difference between the two fractions. The desk expected the change in percentage points, **−1.7422**. The sign is right and the scale is off by a factor of 100. Rounding cannot explain that difference. The saved instructions contain no share rule, so the analyst had to choose the unit again on every share question. It chose the right scale on 19 of 20. One limitation of learning from errors is that a type answered perfectly on learn supplies no examples to the optimizer. A future experiment could test whether inferring a rule from consistent successes also reduces this kind of error.

**A real error before learning.** With the code and final instructions already fixed, I ran the initial analyst separately on [three examples](evidence/initial-diagnostic.csv). On **T084**, the tax benefit rose from 7,687 in 2017 to 10,321 in 2019. The initial analyst answered **34.2656%**, the cumulative growth. The desk wanted **15.8731% per year**. Taking the square root of the two-year growth factor before subtracting one and converting to a percentage fixed the error. The final analyst got T084 right.

**Column order check.** With the final instructions frozen, I reversed the year headings and all corresponding values together, preserving the row names and notes. Reversing twice restored each original report exactly. The analyst scored **100/100** on the [reordered inputs](evidence/reversed-columns.csv), including the correct scale on T021. This second observation cannot distinguish a layout effect from response variability. I kept the original **99/100** as the reported test score. Neither diagnostic fed back into learning or selection.

### Task 3 · Reflection on human–AI collaboration

[Download the one-page reflection (PDF)](Reflection.pdf) · [Early experiment data](evidence/early-rewrite.csv)

#### What a higher score can hide

An early rewrite of my analyst’s instructions raised its score from 56 to 65 out of 100. The headline result looked promising. Question C003 made me reconsider what I was rewarding.

**Ask what the number means.** The weighted average share count had fallen from 20,721 to 17,424, in thousands. Asked how much it fell, the analyst first gave the expected answer of 3,297 in the table’s units. After the rewrite, it gave −15.91%. Both figures describe the same event. Only one fits the reader’s request. Before I delegate a calculation, I want to agree on the unit, time period and intended decision with the person who will use it.

**Check what the rewrite broke.** That early rewrite corrected 44 answers and spoiled 35, including every question phrased “by how much.” A gain of nine hid a systematic failure. This is why I now want a comparison that shows both directions of change. I can ask AI to group the errors, then check one example from each group myself before accepting its explanation.

**Make a prediction before asking AI.** When I compare two versions of a research agent, I find it easy to explain a result once I know which version won. A better habit is to write down a prediction and one observation that would change my mind. For example, if I think an agent learned from its mistakes, I would give a second agent the same time and tools without the feedback. I can then ask AI to suggest a competing explanation. Making the first prediction myself gives me practice in forming a judgment, even when the model has a better idea.

**Keep the decision reversible.** For a financial report, I would give the reviewer the source cells, the formula and the previous answer. If the convention is unclear, the reviewer should be able to pause publication and ask the client. In my own work, keeping the earlier version makes it easier to admit when a change failed. I want to become quicker to revise my view and more precise about the evidence that changed it.

*AI assisted with implementation, testing, figures and writing, including this reflection.*

### Run locally

Use Python 3.10 or later. Create a local `.env` with a single line `DEEPSEEK_API_KEY=your_key_here` or supply the key as an environment variable. Keep the key out of Git. The runner calls DeepSeek and consumes API credit.

```powershell
git clone https://github.com/Charlie-Zbx/FTEC5660-HW5.git
cd FTEC5660-HW5
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# On macOS or Linux use source .venv/bin/activate instead
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python hw5.py --desk public_desk
```

The eight offline regression tests use synthetic replies. They cover recovery from two malformed responses, the round and call limits, clock checks, validation rejection and formula parsing.

The script writes `best_instructions.txt`, `history.csv` and `results.csv` in the current directory. The optimizer samples at temperature 0.8, so reruns may produce different instructions. The submitted run used Python 3.12.4, `langchain-core` 1.9.6 and `langchain-deepseek` 1.2.1 with the course model `deepseek-v4-flash`.

### Sources

The [course starter](https://github.com/BINH2702/FTEC5660-HW5) supplies the runner, data splits, questions and reference answers. The tables and notes come from [TAT-QA](https://github.com/NExTplusplus/TAT-QA), Zhu et al., ACL 2021, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
