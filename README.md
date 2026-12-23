# FTEC5660 Homework 5 · A self-improving analyst

## Homework 5 solution

A single rewrite took check accuracy from **56% to 100%** on the Harbour Equity Research desk. The selected analyst answered **100 of 100** public test questions correctly. The main change was learning which calculation a question calls for while keeping the job of reading the table separate.

[Implementation](hw5.py) · [Round history](history.csv) · [Learned instructions](best_instructions.txt) · [Test answers](results.csv) · [Reflection](#reflection) · [Run locally](#run-locally)

### Task 1 and Task 2 · Design and evidence

#### How the loop works

![Flow from reading a table through type-specific formula proposals, replay, check selection and final test.](figures/method.png)

I start by scoring the general instructions on `check`. On `learn`, the analyst returns the raw cells and, for a type with no learned rule, its own formula in a single JSON reply. Python binds the numbers to the formula and calls the supplied `calc()`. For each type with an error, I show the optimizer up to five mistakes and three correct examples with the question, extracted values, prediction and desk answer. I ask it to infer up to four formulas per type, paying attention to signs, units, bases and elapsed years. Each formula is tried on **all usable learn rows of its type** using the saved values. A formula must improve the number correct and fit at least 60% of those rows, with at least two rows available. I combine the best qualifying changes into one instruction and keep it only if it gains at least two percentage points on the full check set. Otherwise I keep the old instruction and resample the evidence.

An accepted rewrite triggers a fresh learn pass if another round is needed. The loop stops at 99% check accuracy, after two rounds without an accepted change, when there is no usable error left, or after five rounds. Before starting a round it checks elapsed time and reserves enough calls for the round plus a 20-call buffer. It starts no new round beyond 18 minutes. Check answers determine acceptance only. Test examples never enter the optimizer.

#### Public run

![The initial check score was 56%, the first rewrite reached 100% and was kept. The final public test score was 100 out of 100.](figures/accuracy.png)

| Stage | Correct | Accuracy | Decision |
| --- | ---: | ---: | --- |
| Initial check | 56/100 | 56% | Establish the reference score |
| Learn before round 1 | 44/80 | 55% | Gather examples |
| Round 1 check | 100/100 | 100% | Keep and stop |
| Final test | 100/100 | 100% | Report only |

The clean-clone run took **1.6 minutes**. The improvement loop made **281 calls** (100 initial check, 80 learn, one optimizer, 100 candidate check). The runner used a separate 100 calls for testing. [Run log](evidence/public-run.txt) · [History](history.csv) · [Results](results.csv)

The public test covered all six families. The analyst got 25/25 change, 20/20 growth, 20/20 share, 15/15 “by how much,” 10/10 average and 10/10 ratio questions right. These are results for one public desk. They cannot establish accuracy on an unseen desk.

#### What the analyst learned

The [final instruction](best_instructions.txt) contains three formula entries. Here, `a` and `b` are the earlier and later values of the first item, `c` and `d` are the corresponding totals, and `n` is the difference between the years.

| Wording | Formula in the saved instruction | Interpretation |
| --- | --- | --- |
| Change | `((b-a)/a)*100` | Signed percentage change relative to the starting value. |
| Growth | `(((b/a)**(1/n))-1)*100` | Compound annual growth over the elapsed years. |
| Share | `((b/d)-(a/c))*100` | Later share minus earlier share, in percentage points. |

For example, on **T100**, drydocking fell from 119,303 out of 1,359,418 to 52,331 out of 1,369,567. The learned rule yields −4.955046 percentage points, matching the desk’s −4.955. It uses the appropriate total for each year and retains the negative sign. None of the three learned expressions rounds intermediate values.

The other three families still use the model’s default formula. For instance, on **T003**, interest income fell from 1,826 to 1,737. The model correctly gave the size of the decrease, 89. There is no explicit rule for this in the saved instruction, so another model response could still choose a signed difference. Also, both learned percentage formulas require a nonzero starting value. The public score does not tell us how a desk would report growth from zero.

#### Error analysis

There was **no incorrect row** in [the submitted test results](results.csv). A separate replay with the same frozen instruction reproduced all 100 numeric answers. One residual numerical issue is visible on **T078**. The decrease from 10.8 to 7.2 is exactly 3.6, but the program saved `3.6000000000000005`. Binary floating-point subtraction introduces that tiny discrepancy. It passes the grading tolerance. I would format the displayed number separately while retaining full precision for scoring.

To isolate a genuine interpretation error, I also ran the **initial** analyst on [three test questions after selection](evidence/initial-diagnostic.csv). On **T084**, the tax benefit increased from 7,687 in 2017 to 10,321 in 2019. The initial analyst returned **34.2656%**, the cumulative growth. The desk expected **15.8731%** per year. The learned instruction takes the square root of the two-year growth factor before subtracting one and converting to a percentage. This fixed the error in the submitted run. Neither diagnostic changed the code, instructions or official results.

<a id="reflection"></a>

### Task 3 · My guidelines for working with AI

**Decide what counts as success before asking for help.** One word in this assignment, “change,” can reasonably mean either an amount or a percentage. If I ask an AI for a convincing explanation, it can give me one for either answer. I need to establish who will use the answer, what convention they follow, and what evidence would settle the question. In this project, a useful rule had to explain several marked examples and improve the score on a separate set of reports.

**Keep a record of what went wrong.** An early version of the loop taught me why an overall score is a poor substitute for looking at individual answers. Its [first rewrite](evidence/early-rewrite.csv) raised check accuracy from 56% to 65%. It fixed 44 mistakes but broke 35 previously correct answers, including all 15 questions about the size of an increase or decrease. The optimizer had generalized a percentage rule beyond the questions that supported it. I would now ask for both a gain and a loss when reviewing any model change. Which cases did it fix, and which cases did it break?

**Practise the skill I am delegating.** Before I read a generated formula, I can pick one row, mark the two year columns and estimate the sign and size of the answer. Then I can ask the model to propose a different interpretation. This takes a minute and gives me an independent point of comparison. For a research idea, I would do something similar by writing down a prediction and one result that would change my mind before looking at the experiment.

**Keep consequential choices in human hands.** An analyst should be able to inspect the inputs, question the convention and reject a recommendation. If a number is going into a client report, I would check the original table and confirm the intended unit with the recipient when the examples are ambiguous. A high historical score cannot tell me whether a client has just changed their reporting policy.

The habit I want to take from building agents is the willingness to revise a decision without losing the reasoning behind it. A rejected formula is useful evidence. Saving the earlier version makes it easier to admit that a promising change failed, recover what worked, and try a more precise idea.

*AI assistance was used for implementation, testing, figures and writing, including this reflection.*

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
python hw5.py --desk public_desk
```

The script writes `best_instructions.txt`, `history.csv` and `results.csv` in the current directory. The optimizer samples at temperature 0.8, so reruns may produce different instructions. The submitted run used Python 3.12.4, `langchain-core` 1.9.6 and `langchain-deepseek` 1.2.1 with the course model `deepseek-v4-flash`.

### Sources

The [course starter](https://github.com/BINH2702/FTEC5660-HW5) supplies the runner, data splits, questions and reference answers. The tables and notes come from [TAT-QA](https://github.com/NExTplusplus/TAT-QA), Zhu et al., ACL 2021, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
