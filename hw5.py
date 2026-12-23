#!/usr/bin/env python3
"""FTEC5660 HW5 starter: a self-improving analyst for an equity research desk.

How this file works
-------------------
Step 1. You run:  python3 hw5.py --desk public_desk
Step 2. The provided code loads the desk's three files:
          learn.json  last quarter's questions WITH the desk's answers
          check.json  more answered questions, to test a new version
          test.json   new questions (used only at the end, to score you)
Step 3. improve() (YOUR CODE) starts from INITIAL_INSTRUCTIONS, finds the
        analyst's mistakes on learn.json, asks an LLM to rewrite the
        instructions, keeps a new version only if it is better, and repeats.
Step 4. The provided code answers test.json with your best instructions,
        writes best_instructions.txt, history.csv and results.csv, and
        prints your score.

You write the part marked ### YOUR CODE HERE. You may also change
INITIAL_INSTRUCTIONS and answer(). Everything below the line
"Everything below is provided" is ready to use: read it to see what the
helpers do.

Grading: we run YOUR improve() on a DIFFERENT desk whose house style is not
the same as this desk's. Rules you copy from this desk's answers will not
help there: only a loop that really learns will.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import operator
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MODEL_NAME = "deepseek-v4-flash"
MAX_ROUNDS = 5      # improve() may rewrite the instructions at most this often
MAX_CALLS = 1500    # model calls improve() may make (about US$0.40)
WORKERS = 16        # questions answered at the same time

# The analyst's first instructions. You may change them, but remember: we
# grade on another desk, so do not write this desk's house style here.
INITIAL_INSTRUCTIONS = (
    "Use the annual report to answer the question in the table's units. "
    "Match the exact row and year headers. Treat parenthesized amounts as negative. "
    "Keep full precision. Express percentages as numbers (12.5 means 12.5%)."
)

# These describe the inputs of a question, without prescribing any calculation.
FIELDS = {
    "pair": "a and b = the named row at the first and second requested years, respectively",
    "ratio": "a and b = the first and second named items respectively, both at the requested year",
    "share": "a,b = first item at start,end respectively; c,d = second item at start,end respectively",
}
MARKER = "\nLearned formulas by question type:\n"


def family(question):
    q = question.lower()
    for prefix, kind in (("how did", "share"), ("by how much", "by_how_much"),
                         ("what was the change", "change"), ("what was the growth", "growth"),
                         ("what was the average", "average"), ("what was the ratio", "ratio")):
        if q.startswith(prefix):
            return kind
    return "other"


def layout(kind):
    return FIELDS.get(kind, FIELDS["pair"])


def read_rules(instructions):
    return parse_json(instructions.partition(MARKER)[2])


def render_rules(rules):
    legend = ["n = elapsed years. Use the default analyst for unlisted types."]
    for kind in sorted(rules):
        legend.append(kind + ": " + layout(kind))
    return INITIAL_INSTRUCTIONS + MARKER + "\n".join(legend) + "\n" + json.dumps(rules, sort_keys=True)


def normalize(expr):
    """Normalize equivalent notation, without guessing the scale of a percent sign."""
    if not isinstance(expr, str) or len(expr) > 150:
        return None
    symbols = str.maketrans({"×": "*", "·": "*", "÷": "/", "−": "-", "^": "**"})
    expr = expr.strip().lower().translate(symbols)
    if not re.fullmatch(r"(?:abs|[0-9. abcdn()+*/-])+", expr):
        return None
    if re.search(r"\d{12}", expr) or expr.count("**") > 2:
        return None
    return expr


def compute(expr, inputs):
    """Bind numbers to a small arithmetic expression. Only the course calc executes it."""
    expr = normalize(expr)
    if not expr:
        return None
    # Bind as floating-point literals. Parentheses preserve negative bases in powers.
    try:
        bound = re.sub(r"\b[abcdn]\b", lambda m: f"({float(inputs[m[0]])})", expr)
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    value = calc(bound)
    return value if value is not None and abs(value) < float("inf") else None


def finite_number(raw):
    try:
        value = to_float(raw)
    except OverflowError:
        return None
    return value if value is not None and abs(value) < float("inf") else None


def analyze(llm, instructions, item):
    question = item["question"]
    kind = family(question)
    expr = read_rules(instructions).get(kind)
    fields = "abcd" if kind == "share" else "ab"
    schema = {k: "<number>" for k in fields}
    if not expr:
        schema["formula"] = "<arithmetic expression using these letters>"
    years = re.findall(r"\b(?:19|20)\d\d\b", question)
    gap = int(years[-1]) - int(years[-2]) if len(years) >= 2 else None
    prompt = (instructions.split(MARKER)[0] + "\nExtract raw input values. " + layout(kind)
              + ". Follow the question order, even if columns are reversed. Copy printed "
              "values without currency signs, thousands separators or unit conversion. ")
    if expr:
        prompt += f"The desk uses {expr} for {kind}. Python computes it. Return only its raw inputs. "
    else:
        prompt += ("Also give your proposed numerical formula using the letters. "
                   "Use + - * / ** abs() and parentheses. n denotes elapsed years. "
                   "Do not use % or round(). ")
    prompt += "Reply with only one JSON object matching " + json.dumps(schema)
    data = parse_json(ask(llm, prompt, item["report"] + "\n\nQUESTION: " + question))
    inputs = {k: finite_number(data.get(k)) for k in fields}
    if gap is not None:
        inputs["n"] = gap
    result = compute(expr or data.get("formula"), inputs)
    if result is None:
        result = finite_number(data.get("answer"))
    return result, inputs


def answer(llm: Any, instructions: str, item: dict) -> float | None:
    return analyze(llm, instructions, item)[0]


def collect(llm, instructions, learn):
    # Keep the same model observations used for scoring, without a second call.
    observed = {}

    def trace(model, text, item):
        value, inputs = analyze(model, text, item)
        observed[item["id"]] = inputs
        return value

    accuracy, rows = score(llm, instructions, learn, answer_fn=trace)
    groups = {}
    for row in rows:
        inputs = observed.get(row["id"], {})
        if inputs and None not in inputs.values():
            row["inputs"] = inputs
            groups.setdefault(family(row["question"]), []).append(row)
    return accuracy, groups


def examples(groups, rnd):
    """Rotate mistakes within each family, retaining successful counterexamples."""
    blocks = []
    for kind, rows in sorted(groups.items()):
        bad = [r for r in rows if not r["correct"]]
        good = [r for r in rows if r["correct"]]
        if not bad:
            continue
        rng = random.Random(f"{kind}:{rnd}")
        rng.shuffle(bad)
        rng.shuffle(good)
        sample = bad[:5] + good[:3]
        blocks.append(f"{kind}: {layout(kind)}. Errors: {len(bad)}/{len(rows)}.")
        for r in sample:
            blocks.append(f'{r["question"]} | {r["inputs"]} | predicted {r["model_answer"]}'
                          f' | desk {r["correct_answer"]}')
    return "\n".join(blocks)


OPTIMIZER = """You are editing an analyst's formula sheet using marked work.
For each listed question type infer the arithmetic convention that explains
the desk numbers across companies. Contrast errors with successes. Consider
different units, signs, bases, scales and time conventions. n is the number
of elapsed years, not a fixed constant. The extracted inputs may contain noise.
Suggest up to four distinct plausible expressions per listed type, best first.
Use only the given lower-case variables, small numeric constants, parentheses,
+ - * / ** and abs(). Use ** for powers. No rounding, assignments or examples.
Return ONLY JSON mapping the exact type names to arrays of expression strings.
Do not output any explanation, company names, row IDs or data values."""


def refine(groups, rules, suggestions):
    """Use all usable learn rows to test each optimizer hypothesis."""
    updated = rules.copy()
    usable = 0
    for kind, rows in groups.items():
        options = suggestions.get(kind, [])
        if isinstance(options, dict):
            options = options.get("formulas", options.get("formula", []))
        if isinstance(options, str):
            options = [options]
        if not isinstance(options, list) or len(rows) < 2:
            continue
        best_hits = sum(r["correct"] for r in rows)
        for formula in options[:4]:
            formula = normalize(formula)
            if not formula or not re.search(r"\b[abcd]\b", formula):
                continue
            if any(float(x) > 100 for x in re.findall(r"\d+\.?\d*", formula)):
                continue
            values = [compute(formula, r["inputs"]) for r in rows]
            if all(value is None for value in values):
                continue
            usable += 1
            hits = sum(is_correct(v, r["correct_answer"]) for v, r in zip(values, rows))
            if hits > best_hits and hits >= 0.6 * len(rows):
                updated[kind], best_hits = formula, hits
    return updated, usable


def improve(llm: Any, llm_creative: Any, learn: list[dict], check: list[dict],
            max_rounds: int = MAX_ROUNDS) -> tuple[str, list[dict]]:
    start = time.monotonic()
    best, history, stale = INITIAL_INSTRUCTIONS, [], 0
    if not learn or not check or max_rounds <= 0:
        return best, history
    deadline = start + 18 * 60
    if llm.calls() + len(check) > MAX_CALLS - 20:
        return best, history
    initial, _ = score(llm, best, check)
    best_check = initial
    groups, learn_score = None, 0.0
    for rnd in range(1, min(max_rounds, MAX_ROUNDS) + 1):
        needed = (len(learn) if groups is None else 0) + 1 + len(check)
        if (llm.calls() + needed > MAX_CALLS - 20 or time.monotonic() >= deadline
                or best_check >= 99 or stale >= 2):
            break
        if groups is None:
            learn_score, groups = collect(llm, best, learn)
        data = examples(groups, rnd)
        if not data or time.monotonic() >= deadline:
            break
        prompt = best + "\n\nMarked learn examples:\n" + data
        if history and history[-1]["status"] == "unusable":
            prompt += ("\nThe previous reply had no usable expression. Return a JSON object "
                       "with the listed type names as keys and arrays of formula strings as values.")
        reply = ask(llm_creative, OPTIMIZER, prompt)
        old = read_rules(best)
        rules, usable = refine(groups, old, parse_json(reply))
        proposal, candidate_score = best, None
        status = "no_learn_gain" if usable else "unusable"
        if old != rules:
            proposal = render_rules(rules)
            if time.monotonic() >= deadline:
                status = "time_limit"
            else:
                candidate_score, _ = score(llm, proposal, check)
                if candidate_score >= best_check + 2:
                    best, best_check, groups, stale = proposal, candidate_score, None, 0
                    status = "kept"
                else:
                    stale += 1
                    status = "rejected"
        # Only measured rejections count toward patience. Every attempt uses a round.
        history.append(dict(round=rnd, learn_before=learn_score, initial_check=initial,
                            check_score=candidate_score, kept=status == "kept", status=status,
                            best_check=best_check, changed=old != rules, usable=usable,
                            calls=llm.calls(), instructions=proposal))
        print(f"Round {rnd}: check={candidate_score}, status={status}, best={best_check:.1f}")
    return best, history


# Everything below is provided. No edits are needed.


def load_env_file(path: Path = Path(".env")) -> None:
    """Load the simple KEY=VALUE entries used by this homework."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class LimitedLLM:
    """A DeepSeek model that counts its calls and tokens.

    After ``limit`` calls it stops calling DeepSeek and returns an empty
    reply, so a loop that runs too long cannot cost a lot of money.
    Use it like the usual model: llm.invoke(messages) or
    llm.with_structured_output(MyClass).invoke(messages).
    """

    def __init__(self, model: Any, limit: int, counter: dict | None = None,
                 structured: bool = False):
        from langchain_core.callbacks import UsageMetadataCallbackHandler

        self._model = model
        self._structured = structured
        self.limit = limit
        self.counter = counter if counter is not None else {
            "calls": 0, "lock": threading.Lock(),
            "usage": UsageMetadataCallbackHandler()}

    def invoke(self, messages: Any, config: dict | None = None, **kwargs: Any):
        from langchain_core.messages import AIMessage

        with self.counter["lock"]:
            self.counter["calls"] += 1
            over = self.counter["calls"] > self.limit
        if over:
            return None if self._structured else AIMessage(content="")
        config = dict(config or {})
        config["callbacks"] = list(config.get("callbacks") or []) + [
            self.counter["usage"]]
        return self._model.invoke(messages, config=config, **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "LimitedLLM":
        inner = self._model.with_structured_output(schema, **kwargs)
        return LimitedLLM(inner, self.limit, self.counter, structured=True)

    def calls(self) -> int:
        return min(self.counter["calls"], self.limit)

    def tokens(self) -> tuple[int, int]:
        meta = self.counter["usage"].usage_metadata.values()
        return (sum(m.get("input_tokens", 0) for m in meta),
                sum(m.get("output_tokens", 0) for m in meta))


def make_llms(limit: int) -> tuple[LimitedLLM, LimitedLLM]:
    """llm (temperature 0) does the work; llm_creative (0.8) rewrites.

    Both share one call counter and one limit.
    """
    from langchain_deepseek import ChatDeepSeek

    kw: dict[str, Any] = dict(model=os.environ.get("HW5_MODEL", MODEL_NAME),
                              timeout=60, max_retries=2)
    if os.environ.get("DEEPSEEK_API_BASE"):
        kw["api_base"] = os.environ["DEEPSEEK_API_BASE"]
    llm = LimitedLLM(ChatDeepSeek(temperature=0, **kw), limit)
    creative = LimitedLLM(ChatDeepSeek(temperature=0.8, **kw), limit, llm.counter)
    return llm, creative


def ask(llm: Any, system: str, user: str) -> str:
    """One call: a system message and a user message; returns the reply text."""
    try:
        reply = llm.invoke([("system", system), ("user", user)])
    except Exception as exc:  # a failed call counts as an empty reply
        print(f"  (model call failed: {str(exc)[:80]})")
        return ""
    return str(getattr(reply, "content", reply) or "")


def parse_json(text: str) -> dict:
    """The first {...} in the text as a dictionary ({} if there is none)."""
    match = re.search(r"\{.*\}", str(text), re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def to_float(value: Any) -> float | None:
    """12.5, '12.5', '12.5%', '$1,452.4', '(135)' -> a float; else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    negative = text.startswith("(") and text.endswith(")")
    try:
        number = float(text.strip("()"))
    except ValueError:
        return None
    return -number if negative else number


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(formula: str) -> float | None:
    """A safe calculator: + - * / ** ( ), round() and abs() on numbers.

    calc("(1496.5 - 1202.9) / 1202.9 * 100") -> 24.408...
    Returns None if the formula is not valid.
    """

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("power too large")
            return _OPS[type(node.op)](ev(node.left), right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("round", "abs") and not node.keywords):
            return {"round": round, "abs": abs}[node.func.id](*map(ev, node.args))
        raise ValueError("not allowed")

    try:
        text = re.sub(r"(?<=\d),(?=\d{3})", "", str(formula))  # 1,452.4 -> 1452.4
        return float(ev(ast.parse(text, mode="eval")))
    except Exception:
        return None


def is_correct(model_answer: float | None, correct_answer: float) -> int:
    """1 if within 0.5% of the correct number (or within 0.01), else 0."""
    if model_answer is None:
        return 0
    tolerance = max(0.005 * abs(correct_answer), 0.01)
    return int(abs(model_answer - correct_answer) <= tolerance)


def question_only(item: dict) -> dict:
    """The item without its answer: what answer() is allowed to see."""
    return {"id": item["id"], "report": item["report"], "question": item["question"]}


def score(llm: Any, instructions: str, items: list[dict],
          answer_fn: Any = None) -> tuple[float, list[dict]]:
    """Answer every item (WORKERS at a time); return (accuracy %, rows)."""
    answer_fn = answer_fn or answer

    def one(item: dict) -> float | None:
        try:
            return answer_fn(llm, instructions, question_only(item))
        except Exception as exc:
            print(f"  (answer() failed on {item['id']}: {str(exc)[:80]})")
            return None

    with ThreadPoolExecutor(WORKERS) as pool:
        answers = list(pool.map(one, items))
    rows = []
    for item, model_answer in zip(items, answers):
        rows.append({"id": item["id"], "question": item["question"],
                     "report": item["report"], "model_answer": model_answer,
                     "correct_answer": item["answer"],
                     "correct": is_correct(model_answer, item["answer"])})
    accuracy = 100 * sum(r["correct"] for r in rows) / max(len(rows), 1)
    return accuracy, rows


def mistake_text(row: dict) -> str:
    """One wrong answer as text, ready to paste into an optimizer prompt."""
    return (f"--- {row['id']}\n{row['report']}\n\nQUESTION: {row['question']}\n"
            f"ANALYST ANSWERED: {row['model_answer']}\n"
            f"CORRECT ANSWER: {row['correct_answer']}")


def load_desk(folder: Path) -> dict[str, Any]:
    """The desk's name and its learn, check and test questions."""
    desk = json.loads((folder / "desk.json").read_text(encoding="utf-8"))
    for name in ("learn", "check", "test"):
        desk[name] = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    return desk


def write_history(history: Any, path: Path) -> None:
    rows = [h for h in (history or []) if isinstance(h, dict)]
    keys = sorted({k for h in rows for k in h}, key=lambda k: (k == "instructions", k))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["round"])
        writer.writeheader()
        writer.writerows(rows)


def write_results(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "model_answer", "correct_answer", "correct"])
        for r in rows:
            writer.writerow([r["id"], r["question"], r["model_answer"],
                             r["correct_answer"], r["correct"]])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run FTEC5660 HW5 on one desk")
    parser.add_argument("--desk", required=True, type=Path,
                        help="folder with desk.json, learn.json, check.json, test.json")
    parser.add_argument("--rounds", type=int, default=MAX_ROUNDS,
                        help=f"rounds for improve() (at most {MAX_ROUNDS})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file()                                        # read the API key
    desk = load_desk(args.desk)                            # Step 2
    print(f"Desk: {desk['desk']}  learn {len(desk['learn'])}, "
          f"check {len(desk['check'])}, test {len(desk['test'])}")
    start = time.time()

    llm, creative = make_llms(MAX_CALLS)                   # Step 3: your loop
    instructions, history = improve(llm, creative, desk["learn"], desk["check"],
                                    min(args.rounds, MAX_ROUNDS))
    if not isinstance(instructions, str) or not instructions.strip():
        raise SystemExit("improve() must return the instructions as text")
    t_in, t_out = llm.tokens()
    print(f"improve(): {llm.calls()} model calls, {t_in:,} / {t_out:,} tokens"
          + ("  (call limit reached!)" if llm.calls() >= MAX_CALLS else ""))
    Path("best_instructions.txt").write_text(instructions, encoding="utf-8")
    write_history(history, Path("history.csv"))

    test_llm, _ = make_llms(5 * len(desk["test"]))         # Step 4: the test
    accuracy, rows = score(test_llm, instructions, desk["test"])
    write_results(rows, Path("results.csv"))
    minutes = (time.time() - start) / 60
    print(f"Wrote best_instructions.txt, history.csv, results.csv ({minutes:.1f} min).")
    print(f"Test score: {sum(r['correct'] for r in rows)}/{len(rows)} "
          f"({accuracy:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
