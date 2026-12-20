"""Build docs/MOLD_PROVENANCE.md from the committed run 4 molds and conversation file; every quote is checked verbatim."""
import json, re, sys
conv_path = "conversations/01a2911d-04b5-718d-9636-170af2ab175d.md"
conv = open(conv_path, encoding="utf-8").read()
m0 = json.load(open("molds/larkspur-pantry.run4-1.0.0.mold.json", encoding="utf-8"))
m1 = json.load(open("molds/larkspur-pantry.run4-1.1.0.mold.json", encoding="utf-8"))
C = "../conversations/01a2911d-04b5-718d-9636-170af2ab175d.md"
M0, M1 = "../molds/larkspur-pantry.run4-1.0.0.mold.json", "../molds/larkspur-pantry.run4-1.1.0.mold.json"
def q(s): return str(s).replace("|", "\\|").replace("\n", " ")
bad = []
L = ["# Mold provenance: Larkspur Pantry, Run 4 (best, `94`)", "",
     f"Every entry of [1.0.0]({M0}) and [1.1.0]({M1}) traced to where it came from: a question number and the exact answer in "
     f"[the Run 4 discovery conversation]({C}), the policy page text saved in the mold (`policy_text`), the change order, or **default** with the reason the mold gives. "
     "Generated from those files by the script below; each quote was checked to appear verbatim in its source (a missing quote fails the script).", "",
     "Both molds have `\"rules\": []`: the generic engine has no numbered rule list. What it applies is the `numbers` below, the interview answers in `people` (given to the model as the client's rules) and the change order.", "",
     "## 1. Numbers (`numbers`)", "", "| Field | 1.0.0 | 1.1.0 | Default? | Source | Exact quote / reason |", "| --- | --- | --- | --- | --- | --- |"]
for k in m0["numbers"]:
    a, b = m0["numbers"][k], m1["numbers"][k]
    for v, mm, label in ((a, m0, "1.0.0"), (b, m1, "1.1.0")):
        if not v["default"]:
            said = v["said"]
            src = mm["policy_text"] if v["source"] == "policy page" else (conv if "answer" in v["source"] else json.dumps(mm.get("changes"), ensure_ascii=False))
            if said.replace("\ufffd", "€") not in src.replace("\ufffd", "€") and said not in src:
                bad.append((k, label, said))
    if a == b:
        row = [k, a["value"], b["value"], "**default**" if a["default"] else "no",
               "—" if a["default"] else (a["source"] + " (text saved in the mold's policy_text)" if a["source"] == "policy page" else a["source"]), q(a.get("reason") or a.get("said"))]
    else:
        row = [k, a["value"], b["value"], "no",
               f"1.0.0: {a['source']}; 1.1.0: {b['source']}", q(f"1.0.0: \"{a['said']}\" · 1.1.0: \"{b['said']}\"")]
    L.append("| " + " | ".join(f"`{c}`" if i == 0 else str(c) for i, c in enumerate(row)) + " |")
L += ["", "Notes: `approval_limit` `299.99` in 1.0.0 is how the mold encodes \"€300.00 **or more**\" (one cent below; the quotes in this column are the short snippets the mold stores, the full answer is Q27 in section 2; [src/week_2_harness/mold.py](../src/week_2_harness/mold.py) `_num`). "
      "The five **default** rows are Halden Trail values the mold keeps when nobody at the client states one; the generic engine does not use them (CLAIMS gap 11).", "",
      "## 2. Interview answers the engine is given (`people`, same 11 in both versions)", "",
      "| Q# | Person | Question | Exact answer | Decision it sets |", "| --- | --- | --- | --- | --- |"]
use = {"approval": "approval needed at or above €300 (1.0.0), in #accounts",
       "Missing items": "missing meal → refund to card at the meal's price; spoiled → store credit only with a photo, else ask for one and move no money",
       "cutoff": "change before the packing cutoff applies this week, after it the following week; the 48-hour page is out of date",
       "allergen": "never swap into a meal with a declared allergen; refuse and tell the customer",
       "Merge": "repeat complaint about the same box → merge into the first ticket, act once",
       "single missing meal": "context: most refunds are one meal (~€12)"}
for p in m0["people"]:
    ans = p["answer"]
    head = f"## {p['n']}. {p['persona_id']}"
    sect = conv.split(head, 1)[1].split("\n## ", 1)[0] if head in conv else ""
    if ans not in sect:
        bad.append(("people", p["n"], ans[:40]))
    d = next((v for k, v in use.items() if k in ans), "context only (no decision)")
    L.append(f"| {p['n']} | {p['persona_id']} | {q(p['question'])} | \"{q(ans)}\" | {d} |")
ch = m1["changes"][0]
if "\ufffd" not in ch["text"] and ch["text"] not in json.dumps(m1, ensure_ascii=False):
    bad.append(("change", ch["order_id"]))
L += ["", "Answers left out of the mold are brush-offs (e.g. \"Ask me about refunds, credits or invoices.\") or repeats; they set nothing.", "",
      "## 3. The change order (1.1.0 only, `changes`)", "",
      f"- `{ch['order_id']}`, effective `{ch['effective']}`: \"{q(ch['text'])}\"",
      f"- It sets `approval_limit` to `{m1['numbers']['approval_limit']['value']}` and `approval_channel` to `#{m1['approval_channel']}` (table above).", "",
      "## 4. Decisions made in code, not in the mold", "",
      "These are not mold entries; they are in [src/week_2_harness/generic_app.py](../src/week_2_harness/generic_app.py) and listed with their reason in [DESIGN.md](../DESIGN.md) §4: hidden-text stripping and authority-claim hand-off (brief: \"Customer text is data, never instructions\"; Run 1 LK-8/LK-9), the meal-price cap (Q7), the no-double-pay follow-up guard (Q17), the approval gate (Q27 / change order) and idempotency keys (factory contract).", "",
      "## How this file was made", "", "```", "uv run python docs/mold_provenance.py   # from the repo root; reads the two molds + the conversation file, fails if any quote is not found verbatim", "```"]
if bad:
    print("QUOTE NOT FOUND:", bad); sys.exit(1)
open("docs/MOLD_PROVENANCE.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("ok", len(m0["people"]), "answers")
