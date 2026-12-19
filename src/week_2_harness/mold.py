"""The mold: what the harness learned about a client, as data the app is built from.

Discovery (pipeline.discover) leaves three files per run in data/discovery/<run_id>/:
view.json, answers.json (every question to the client's people) and policy_v1.txt
(the policy pages). build_mold() turns them into mold.json:

- rules:   every numbered rule ("R5 Shipping. ...") with its text and WHERE it came from
           (a policy page, or a person's answer: persona + question number);
- numbers: the values the app needs (approval limit, label fee, windows, ...), each with
           its source sentence, or marked "default": true with the reason when nobody said it;
- people:  each substantive answer, de-duplicated, with the question that produced it.

No model is needed: rules and numbers are read with patterns, so the same answers always
give the same mold. Every default is marked, so a reviewer can see what was assumed.
It also writes conversations/<run_id>.md (the question-and-answer log behind the mold).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

RULE_RE = re.compile(r"\b(R\d{1,2})\s+([A-Z][A-Za-z\- ]{2,40})\.\s+(.+?)(?=\s*\bR\d{1,2}\s+[A-Z][A-Za-z\- ]{2,40}\.|\n\n|$)",
                     re.S)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
BRUSH_OFFS = ("ask me about", "walk you through", "can't help with", "not something i")

# (name, pattern on a rule's text, how to read the match, default, why that default)
NUMBERS = [
    # Larkspur run 1: "Refunds of €300.00 or more need my approval" was missed ($ only), so code
    # enforced no limit at all. Any currency sign; "X or more" is read as just under X.
    ("approval_limit", r"(?:above|over|more than|exceeding)\s*[$€£]\s?(\d+(?:\.\d\d)?)|"
                       r"[$€£]\s?(\d+(?:\.\d\d)?) or more[^.]*approv", "dollars", "250.00",
     "Halden Trail's limit; nobody at this client stated one"),
    ("label_fee", r"\$(\d+(?:\.\d\d)?) label fee", "dollars", "8.00",
     "Halden Trail's fee; nobody at this client stated one"),
    ("window_days", r"within (\d+) days", "int", 30, "a common 30-day return window"),
    ("late_window_days", r"day \d+ to day (\d+)", "int", 60, "Halden Trail's late window"),
    ("incomplete_deduction", r"(\d+)% deduction", "percent", "0.15", "Halden Trail's 15%"),
    ("defect_days", r"covered for (\d+) year", "years", 365, "one year of defect cover"),
    ("max_returns_90d", r"more than (\d+) returns", "int", 3, "Halden Trail's limit of 3"),
]


def _mask(text: str) -> str:
    return EMAIL_RE.sub("[email]", text or "")


def _policy_text(raw: str) -> str:
    """policy_v1.txt holds '=== page ===' headers followed by JSON or plain text."""
    out = []
    for block in re.split(r"^=== .*? ===\s*$", raw or "", flags=re.M):
        block = block.strip()
        if not block:
            continue
        try:
            data = json.loads(block)
            page = data.get("page", data) if isinstance(data, dict) else {}
            out.append(str(page.get("text") or page.get("body") or block))
        except ValueError:
            out.append(block)
    return "\n\n".join(out)


def extract_rules(text: str, source: str) -> list[dict]:
    rules = []
    for m in RULE_RE.finditer(text or ""):
        body = " ".join(m.group(3).split())
        rules.append({"id": m.group(1), "title": m.group(2).strip(), "text": body, "source": source})
    return rules


def _num(kind: str, m) -> str:
    """The first group that matched; 'X or more' (approval at X itself) becomes X - 0.01."""
    raw = next(g for g in m.groups() if g) if m.groups() else m.group(0)
    if kind == "dollars" and "or more" in m.group(0).lower():
        return f"{float(raw) - 0.01:.2f}"
    return _read_number(kind, raw)


def _read_number(kind: str, raw: str):
    if kind == "dollars":
        return f"{float(raw):.2f}"
    if kind == "percent":
        return f"{int(raw) / 100:.2f}"
    if kind == "years":
        return int(raw) * 365
    return int(raw)


def build_mold(folder: Path, product_id: str, client: str, run_id: str) -> dict:
    folder = Path(folder)
    answers = json.loads((folder / "answers.json").read_text(encoding="utf-8")) \
        if (folder / "answers.json").exists() else []
    policy = _policy_text((folder / "policy_v1.txt").read_text(encoding="utf-8")) \
        if (folder / "policy_v1.txt").exists() else ""

    # Rules: policy pages first (the written source), then what people said (fills gaps).
    rules: dict[str, dict] = {}
    for r in extract_rules(policy, "policy page"):
        rules.setdefault(r["id"], r)
    people, seen = [], set()
    for i, a in enumerate(answers, 1):
        text = a.get("answer") or ""
        for r in extract_rules(text, f"answer #{i} ({a.get('persona_id')})"):
            rules.setdefault(r["id"], r)
        key = (a.get("persona_id"), text)
        if text and key not in seen and not any(b in text.lower() for b in BRUSH_OFFS):
            seen.add(key)
            people.append({"n": i, "persona_id": a.get("persona_id"), "question": a.get("question"),
                           "answer": _mask(text)})

    numbers = {}
    all_rules = sorted(rules.values(), key=lambda r: int(r["id"][1:]))
    for name, pattern, kind, default, why in NUMBERS:
        hit = None
        for r in all_rules:
            m = re.search(pattern, r["text"], re.I)
            if m:
                hit = {"value": _num(kind, m), "default": False,
                       "source": f"{r['id']} ({r['source']})", "said": m.group(0)}
                break
        if hit is None:
            # No numbered rule says it: look in the policy prose, then in what people said.
            sources = [("policy page", policy)] + [(f"answer #{p['n']} ({p['persona_id']})", p["answer"])
                                                   for p in people]
            for where, text in sources:
                m = re.search(pattern, text or "", re.I)
                if m:
                    hit = {"value": _num(kind, m), "default": False,
                           "source": where, "said": m.group(0)}
                    break
        numbers[name] = hit or {"value": default, "default": True, "reason": why}

    mold = {
        "product_id": product_id, "client": client, "run_id": run_id,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rules": all_rules, "policy_text": policy[:12000], "numbers": numbers, "people": people,
        "defaults": [n for n, v in numbers.items() if v["default"]],
        "questions_asked": len(answers),
    }
    (folder / "mold.json").write_text(json.dumps(mold, indent=2), encoding="utf-8")
    return mold


def write_conversation(folder: Path, run_id: str, out_dir: Path) -> Path:
    """conversations/<run_id>.md: every question and answer behind the mold (emails masked)."""
    answers = json.loads((Path(folder) / "answers.json").read_text(encoding="utf-8")) \
        if (Path(folder) / "answers.json").exists() else []
    lines = [f"# Discovery conversation, run {run_id}", "",
             f"{len(answers)} questions, in the order asked.", ""]
    for i, a in enumerate(answers, 1):
        lines += [f"## {i}. {a.get('persona_id')}", f"**Q:** {a.get('question')}", "",
                  f"**A:** {_mask(a.get('answer') or ('(error: ' + str(a.get('error')) + ')'))}", ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{run_id}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
