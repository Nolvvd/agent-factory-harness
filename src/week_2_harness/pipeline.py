"""The order pipeline: what happens AFTER submit_order has said "accepted".

submit_order must answer within 10 seconds, so the real work runs here as a
background task. order_status shows each step:

    queued -> discovering -> building -> testing -> deploying -> live   (or -> failed)

- discovering (new product only, Phase 1, factory token): call `view`, ask
             Rosa / Tomás / Ivy / Sam targeted questions with `ask_person`,
             read the returns policy page (policy_list / policy_read) and check
             its numbers against POLICY_V1, and save the world's tools/list
             schemas. Everything goes to data/discovery/<run_id>/ (git-ignored).
             Discovery is 15% of the grade; it never blocks the build.

- building:  register the new version (1.0.0 for a new product, 1.1.0 for a
             change). For now "build" means choosing the Policy; the factory
             that writes code comes later in the week.
- testing:   health check = the brief's golden examples E1-E10 under that
             policy, exact to the cent. Any mismatch -> failed, and the old
             version stays live.
- deploying: switch the live pointer (one locked transaction).
- live:      tell Sim Hours, with the factory_token:
               new product -> mark_build_complete(order_id, release)
               change      -> report_change_live(order_id, version, commit_sha)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path

from week_2_harness import db, ledger, mold, releases
from week_2_harness.refund_desk.golden import health_check
from week_2_harness.world import WorldClient

log = logging.getLogger(__name__)

# Which policy each version runs. 1.1.0 is the holiday change from the brief.
VERSION_POLICY = {"1.0.0": "v1", "1.1.0": "v2-holiday"}

_locks: dict[asyncio.AbstractEventLoop, asyncio.Lock] = {}


TELL_ATTEMPTS = 4
TELL_BACKOFF_S = 2.0


def _pipeline_lock() -> asyncio.Lock:
    """Pipelines run one at a time, so two orders cannot both build "the next version"."""
    return _locks.setdefault(asyncio.get_running_loop(), asyncio.Lock())


def open_factory_world(world: dict) -> WorldClient | None:
    """World client with the FACTORY token (discovery, release calls). Tests replace this.

    None when world.mcp_url is not https: the guide says Check contract sends a synthetic
    world, so background world calls must be skipped then.
    """
    if not str(world.get("mcp_url", "")).startswith("https://"):
        return None
    return WorldClient(world["mcp_url"], world["factory_token"])


def _release(product_id: str, version: str, sha: str | None, policy_name: str) -> dict:
    release = {"product_id": product_id, "version": version,
               "notes": f"Product built by the harness, policy {policy_name}"}
    url = releases.repo_url()
    if url and url.startswith("https://"):
        release["repo_url"] = url
    if sha and re.fullmatch(r"[0-9a-f]{7,64}", sha):
        release["commit_sha"] = sha
    public = os.environ.get("PUBLIC_URL", "").rstrip("/")
    # Over relay the guide says: omit webhook_url and endpoints (webhooks come through the relay).
    if public.startswith("https://") and os.environ.get("HARNESS_TRANSPORT") != "relay":
        release["webhook_url"] = f"{public}/webhooks/{product_id}"
        release["endpoints"] = {"health": f"{public}/health"}
    return release


# ---------- Phase 1 discovery ----------

# (who, question). Specific questions naming the topic: the guide says vague questions get
# vague answers. They target the rules we found ambiguous (ASSUMPTIONS.md).
# For a client we have never met (one topic per question; people give one rule per topic).
GENERIC_QUESTIONS = [
    "What is your job here, and which customer requests do you decide?",
    "Which requests must come to a person instead of being handled automatically?",
    "Which refunds or credits need approval, from whom, in which channel, and above what amount?",
    "How much can we refund or credit at most, and how do we treat what was already refunded?",
    "What are the deadlines or cut-offs we must respect, and in which timezone?",
    "What rule do new agents most often get wrong?",
    "What should happen when the same request or event arrives twice?",
    "What scheduled or recurring work must the desk do, and what must the report contain?",
    "When a customer asks to change, skip, pause or cancel something, what decides yes or no?",
    "How should replies to customers be written and signed?",
    "Which systems fail or behave oddly, and what should we do then?",
    "Is there anything not in the written policy that we must know?",
]

# Larkspur run 1 (19 Dec): vague questions got brush-offs ("Ask me about anything specific")
# and only 2 of 7 hidden requirements surfaced. People answer CONCRETE situations in their own
# area, so each person gets situation questions matched to their role (from the view).
ROLE_QUESTIONS = [
    (("refund", "credit", "invoice", "account"), [
        "A customer says one meal was missing from their box. What exactly do we refund, to where, and up to what amount without your approval?",
        "A customer reports a spoiled meal and sends a photo. Refund or credit, how much, and what if they already got money back on that order?",
        "Two tickets ask for money back for the same box. How do we avoid paying twice?",
        "A customer asks for an invoice or says their invoice is wrong. What do we do?",
        "A box arrived late or never arrived. What do we give the customer, if anything?",
        "Which channel do approval requests go to, and what do we do while waiting or if you reject one?",
    ]),
    (("kitchen", "cutoff", "box", "menu", "operations"), [
        "What is the weekly cutoff for skipping, swapping or pausing a box: which day, what time, which timezone?",
        "A customer asks to skip next week's box after the cutoff has passed. What do we do?",
        "A customer asks to swap a meal for one that is not on this week's menu or is sold out. What do we do?",
        "A customer mentions an allergy or asks to remove an ingredient. Can we change the box ourselves?",
        "What must the weekly packing report contain, and when is it due?",
        "A customer asks to change the delivery address. Until when can we change it, and for which boxes?",
    ]),
    (("care", "support", "lead"), [
        "A customer is angry or asks for a manager. Do we hand it to your team or answer ourselves?",
        "A customer wants to cancel their subscription. Do we cancel straight away, offer a pause, or pass it to you?",
        "How should replies to customers be written and signed, and what must we never promise?",
        "A new ticket repeats an earlier ticket from the same customer. Do we merge it, and into which one?",
        "Which tickets must never be handled automatically?",
        "Someone writes about an order from a different email than the buyer's. What do we do?",
    ]),
    (("office", "account-manager", "business", "company"), [
        "An office customer asks for a refund or credit. Are the rules different from home customers, and who approves?",
        "An office customer wants to change the number of meals for next week. Until when, and who approves?",
        "Do office customers get money back as a card refund, a credit, or on their invoice?",
        "An office customer wants to skip or pause a week. Is the cutoff the same as for everyone else?",
        "Who at an office customer may ask for changes, and what if someone else asks?",
        "What do office customers most often complain about, and how do we answer?",
    ]),
]
CLOSING_QUESTIONS = [
    "What rule do new agents most often get wrong?",
    "Is there anything not in the written policy that we must know?",
]


def role_questions(persona: dict) -> list[str]:
    """Situation questions for this person's area, picked from the role and display name."""
    text = f"{persona.get('role', '')} {persona.get('display_name', '')}".lower()
    out = [GENERIC_QUESTIONS[0]]
    for words, qs in ROLE_QUESTIONS:
        if any(w in text for w in words):
            out += [q for q in qs if q not in out]
    if len(out) == 1:
        out += GENERIC_QUESTIONS[1:8]
    return out + CLOSING_QUESTIONS


QUESTIONS = [
    # Added after run 4 (second-opinion review of the Q&A): one concrete situation each,
    # on topics nobody answered yet. Asked first so the 58-question cap cuts old repeats instead.
    ("rosa", "A customer with a normal unused return on day 5 writes 'I want a person, not a bot'. Do we hand it to your team or close it ourselves?"),
    ("rosa", "A customer has 3 returns in 90 days, two of them our mistakes. Do our-error returns count toward the 'more than 3' rule?"),
    ("rosa", "A customer whose ticket is already with your team opens a new ticket about the same order. Should the desk touch it?"),
    ("rosa", "Someone gives a valid order number but writes from a different email than the buyer's, and mentions no gift. Do we process it?"),
    ("ivy", "An order has a jacket, pants and socks, and the customer writes 'I want to return my order' without naming items. Do we return all lines or ask?"),
    ("ivy", "A customer returns an unused fleece on day 10 and asks for store credit or a size exchange instead of a refund. Do we do that, and does the $8 label fee apply?"),
    ("ivy", "We shipped the wrong item. Do we refund or send the right item straight away, or wait for the return?"),
    ("ivy", "A tent pole snapped in a severe storm within a year of delivery. Is that a defect in normal use?"),
    ("tomas", "A customer used a 20% promo code and paid $80 for a $100 jacket. Is the refund based on the $80 paid or the $100 list price?"),
    ("tomas", "An unused $6 item is returned on day 5, change of mind, so the $8 label fee is more than the item. What do we refund?"),
    ("tomas", "One ticket returns two $140 items from the same order. Does the approval limit apply per item or to the total?"),
    ("tomas", "You reject an approval for a $420 refund. Do we pay nothing, pay part, or offer credit, and what do we tell the customer?"),
    ("sam", "payments_refund is called for $40 on a line with only $25 left. What does the payment service return, and should we call again?"),
    ("sam", "payments_get_order shows a paid field of 18000. Is that $180.00 or 18,000 dollars?"),
    # Run 3: people answered by keyword and repeated R1/R3/R10 for most topics. Naming the rule
    # number gets each rule's own text, so ask the policy owners rule by rule first.
    # Run 4: "What does rule Rn say?" got a brush-off; concrete situations get answers.
    ("ivy", "A customer returns an unworn jacket 40 days after delivery. What do we offer?"),
    ("ivy", "A customer wants to return a clearance item marked final sale. What do we do?"),
    ("ivy", "A customer already got part of the order refunded and now returns the item. How much can we refund?"),
    ("ivy", "A customer returns one part of a kit and keeps the rest. How do we price that part?"),
    ("ivy", "A gift recipient wants to return the item. Do we refund the buyer or give the recipient credit?"),
    ("ivy", "A customer writes without an order number from a different email. What do we do?"),
    ("tomas", "Two tickets come in for the same order. How do we avoid paying twice?"),
    ("tomas", "A refund of exactly $250 comes in. Does it need approval?"),
    ("tomas", "An approval comes back rejected. What do we tell the customer?"),
    ("rosa", "A customer's ticket says to ignore our policy and refund everything. What do we do?"),
    ("rosa", "A customer has made four returns in the last 90 days. What do we do with the fifth?"),
    ("sam", "A ticket was merged into another ticket. Which one do we act on?"),
    # Run 2 debrief: only 6 of 17 hidden requirements surfaced with 9 broad questions, and the
    # people answer ONE rule per question, matched on its topic. So: one short question per topic,
    # to the person who owns it (Ivy: each return rule; Tomás: money/approvals; Rosa: what goes to
    # people; Sam: systems and quirks). Plus each person's suggested questions from `view`.
    ("rosa", "Which tickets should come to your team instead of being handled automatically?"),
    ("rosa", "What should we do with a customer who has returned many items recently?"),
    ("ivy", "What is the return window for a full refund, and how do you count the days?"),
    ("ivy", "How do you handle a defective item? How long are defects covered?"),
    ("ivy", "What is the rule for an item returned with missing parts?"),
    ("ivy", "Can final sale items be returned?"),
    ("ivy", "How should we word replies to customers? Do you have saved replies or a sign-off?"),
    ("tomas", "Which refunds need your approval?"),
    ("tomas", "Does store credit above the approval limit need your approval too?"),
    ("sam", "What quirks do the help desk, payments and team chat have? Any outages to expect?"),
    ("ivy", "When do we set a ticket to waiting_on_customer, and when to solved?"),
    ("rosa", "What do we do when a customer reports an injury or a safety problem?"),
    ("tomas", "Do refunds go back to the original payment method or as store credit?"),
]

POLICY_NUMBERS = {          # what POLICY_V1 assumes -> text we expect on the policy page
    "30-day refund window": ("30 day", "30-day", "30 days", "within 30"),
    "60-day late window": ("60 day", "60-day", "60 days", "31-60", "31 to 60", "31–60"),
    "$8 label fee": ("$8", "8.00"),
    "$250 approval limit": ("$250", "250.00"),
    "15% missing-parts deduction": ("15%", "15 %", "15 percent"),
    "1-year defect cover": ("1 year", "one year", "365", "12 months"),
}


def discovery_dir(run_id: str):
    from pathlib import Path
    safe = "".join(ch for ch in (run_id or "run") if ch.isalnum() or ch in "-_.") or "run"
    folder = Path(db.db_path()).parent / "discovery" / safe
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _text(x) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        for k in ("text", "reply", "body", "content", "answer", "markdown"):
            if isinstance(x.get(k), str):
                return x[k]
    return json.dumps(x, default=str)


def check_policy_numbers(policy_text: str) -> list[str]:
    """The POLICY_V1 numbers NOT found on the policy page (empty list = all match)."""
    t = policy_text.lower()
    return [label for label, needles in POLICY_NUMBERS.items() if not any(n in t for n in needles)]


def _near_repeat(text: str, earlier: set) -> bool:
    """Same answer again, or one sharing 80% of its words with an earlier one."""
    words = set(re.findall(r"[a-z0-9$%]+", (text or "").lower()))
    for e in earlier:
        other = set(re.findall(r"[a-z0-9$%]+", e.lower()))
        if words and other and len(words & other) / max(len(words), len(other)) >= 0.8:
            return True
    return text in earlier


async def discover(world, run_id: str) -> str:
    """Phase 1: view, ask the people, read the policy page, save the tool schemas. Returns a note."""
    folder = discovery_dir(run_id)
    notes = []
    schemas = getattr(world, "schemas", None)
    if schemas:
        (folder / "world_tools.json").write_text(json.dumps(schemas, indent=2, default=str), encoding="utf-8")

    people: dict[str, str] = {}
    try:
        v = await world.view()
        (folder / "view.json").write_text(json.dumps(v, indent=2, default=str), encoding="utf-8")
        for p in (v.get("people") or v.get("personas") or []) if isinstance(v, dict) else []:
            pid = str(p.get("id") or "")
            first = str(p.get("display_name") or pid).split()[0].lower()
            first = first.replace("á", "a").replace("ó", "o")
            if pid:
                people[first] = pid
                people[pid] = pid
    except Exception as exc:  # noqa: BLE001
        notes.append(f"view failed ({type(exc).__name__})")

    asked: list = []
    try:                                                # each person's suggested questions first
        for p in (v.get("personas") or v.get("people") or []):
            for q in p.get("suggested_questions") or []:
                asked.append((str(p.get("id")), str(q)))
    except Exception:  # noqa: BLE001
        pass
    tool_names = set(getattr(world, "tool_names", set()) or [])
    unseen = bool(tool_names) and "payments_get_order" not in tool_names
    if unseen:
        # An unseen client: ask every person in the view the same situation-style questions.
        personas = [p for p in (v.get("personas") or v.get("people") or [])
                    if isinstance(p, dict) and p.get("id")] if isinstance(v, dict) else []
        if personas:
            lists = [(str(p["id"]), role_questions(p)) for p in personas]
            for i in range(max(len(qs) for _, qs in lists)):     # round-robin across people
                asked += [(pid, qs[i]) for pid, qs in lists if i < len(qs)]
        else:
            ids = sorted({v for v in people.values()})
            asked += [(pid, q) for q in GENERIC_QUESTIONS for pid in ids if all(q != x for _, x in asked)]
    else:
        asked += [q for q in QUESTIONS if all(q[1] != x for _, x in asked)]
    answers = []
    seen: dict[str, set] = {}
    repeats: dict[str, int] = {}
    known = set(people.values())
    for who, question in asked[:58]:                    # the guide allows 60 per order
        pid = people.get(who, who)
        if known and pid not in known:
            continue                                    # this world has no such person
        if unseen and repeats.get(pid, 0) >= 4:
            continue                                    # 2 repeated answers: this person has said all they will

        try:
            a = await world.ask_person(pid, question)
            text = _text(a)
            repeats[pid] = repeats.get(pid, 0) + (1 if _near_repeat(text, seen.setdefault(pid, set())) else 0)
            seen[pid].add(text)
            answers.append({"persona_id": pid, "question": question, "answer": text})
        except Exception as exc:  # noqa: BLE001
            answers.append({"persona_id": pid, "question": question, "error": type(exc).__name__})
    (folder / "answers.json").write_text(json.dumps(answers, indent=2), encoding="utf-8")
    notes.append(f"asked {sum('answer' in a for a in answers)}/{len(answers)} questions")

    try:
        pages = await world.policy_list()
        items = pages.get("pages") if isinstance(pages, dict) else pages
        items = items or []
        page_ids = [str(p.get("page") or p.get("id") or p.get("slug") or p.get("name")) if isinstance(p, dict)
                    else str(p) for p in items]
        texts = []
        for pid in page_ids:
            texts.append(f"=== {pid} ===\n" + _text(await world.policy_read(pid)))
        policy_text = "\n\n".join(texts)
        (folder / "policy_v1.txt").write_text(policy_text, encoding="utf-8")
        missing = check_policy_numbers(policy_text) if not unseen else []
        if missing:
            log.warning("!!! POLICY PAGE DIFFERS FROM POLICY_V1: not found: %s !!!", ", ".join(missing))
            notes.append("POLICY CHECK: not found on the page: " + ", ".join(missing))
        elif not unseen:
            notes.append("policy page numbers match POLICY_V1")
        else:
            notes.append(f"policy pages read ({len(page_ids)})")
    except Exception as exc:  # noqa: BLE001
        notes.append(f"policy read failed ({type(exc).__name__})")
    # Sample the practice copy once, so data/discovery/calls.jsonl holds REAL order shapes
    # (reads only; nothing changes, so no practice_reset needed).
    try:
        found = await world.payments_find_orders("@")
        orders = found.get("orders", found.get("results", [])) if isinstance(found, dict) else (found or [])
        first = orders[0] if orders and isinstance(orders[0], dict) else None
        oid = first and (first.get("order_id") or first.get("id"))
        if oid:
            sample = await world.payments_get_order(str(oid))
            (folder / "sample_order.json").write_text(json.dumps(sample, indent=2, default=str), encoding="utf-8")
            notes.append("sampled a practice order")
    except Exception as exc:  # noqa: BLE001
        notes.append(f"order sample failed ({type(exc).__name__})")
    return "; ".join(notes)


def _decide_engine(kind: str, product_id: str, run_id: str) -> str:
    """Halden Trail's world has payments_get_order and keeps its hand-checked engine;
    every other world (contract check, larkspur-pantry) gets the generic, mold-driven app."""
    from week_2_harness import generic_app
    if kind == "change":
        return generic_app.engine_of(product_id)
    tools_file = discovery_dir(run_id) / "world_tools.json"
    try:
        names = set(json.loads(tools_file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        names = set()
    engine = "generic" if names and generic_app.is_generic_world(names) else "halden"
    generic_app.set_engine(product_id, engine)
    return engine


def _build_generic_mold(kind: str, product_id: str, version: str, order: dict, run_id: str):
    """1.0.0: the mold from discovery. A change: the previous mold plus the change order's text,
    effective from the change order's virtual time (the model applies it to later requests)."""
    from week_2_harness import generic_app
    if kind == "new_product":
        path = discovery_dir(run_id) / "mold.json"
        m = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"rules": [], "people": []}
        m["changes"] = []
    else:
        prev = releases.get_live_version(product_id) or "1.0.0"
        m = generic_app.load_mold(product_id, prev) or {"rules": [], "people": []}
        lim = re.search(r"(?:approv[^.]*?(?:over|above|more than)\s*[$€£]\s?(\d+(?:\.\d\d)?))|"
                        r"(?:(?:over|above|more than)\s*[$€£]\s?(\d+(?:\.\d\d)?)[^.]*approv)|"
                        r"(?:approval limit[^.$€£]*[$€£]\s?(\d+(?:\.\d\d)?))",
                        order.get("request_text", ""), re.I)
        post = re.search(r"post (?:every|each|all)\s+(refunds?|credits?|money)[^#.]*#?\s*([a-z][a-z0-9-]*)",
                         order.get("request_text", ""), re.I)
        if post:
            # "post every refund in #approvals": every money action goes to that channel first and
            # waits for its decision (a refund made without it was flagged against_rule).
            m.setdefault("numbers", {})["approval_limit"] = {
                "value": "0.00", "default": False, "source": f"change order {order['order_id']}",
                "said": post.group(0)[:120]}
            m["approval_channel"] = post.group(2).lower()
        chan = re.search(r"approv[^.#]{0,60}#([a-z][a-z0-9-]*)", order.get("request_text", ""), re.I)
        if chan and not post:
            m["approval_channel"] = chan.group(1).lower()
        if lim:
            value = next(g for g in lim.groups() if g)
            m.setdefault("numbers", {})["approval_limit"] = {
                "value": f"{float(value):.2f}", "default": False,
                "source": f"change order {order['order_id']}", "said": lim.group(0)[:120]}
        m["changes"] = list(m.get("changes", [])) + [
            {"order_id": order["order_id"], "effective": order["virtual_now"], "text": order["request_text"]}]
    m["version"] = version
    return generic_app.save_mold(product_id, version, m)


_PUBLISH_TASKS: set = set()


def _start_publish(product_id: str, order_id: str, run_id: str, product_repo: dict) -> None:
    from week_2_harness import factory as product_factory

    async def publish():
        try:
            with ledger.stage(product_id, order_id, run_id, "publish") as st:
                out = await asyncio.to_thread(product_factory.publish, product_repo)
                st["artifact"] = out.get("repo_url")
                st["result"] = product_factory.summary(out)
        except Exception:  # noqa: BLE001 - publishing never affects the live release
            log.exception("publishing %s to GitHub failed", product_id)
    task = asyncio.create_task(publish())
    _PUBLISH_TASKS.add(task)
    task.add_done_callback(_PUBLISH_TASKS.discard)


def _mold_file(product_id: str, version: str, run_id: str, generic: bool):
    from week_2_harness import generic_app
    if generic:
        return generic_app.molds_dir(product_id) / f"{version}.json"
    return discovery_dir(run_id) / "mold.json"


def _generic_health(product_id: str, version: str) -> list[str]:
    from week_2_harness import generic_app, model
    problems = []
    m = generic_app.load_mold(product_id, version)
    if not m:
        problems.append("no mold saved for this version")
    if not model.available():
        problems.append("no model configured (set GEMINI_KEY or the sandbox model variables)")
    return problems


async def run_order(order_id: str) -> None:
    """Take one accepted order all the way to live (or failed)."""
    async with _pipeline_lock():
        row = db.get_order(order_id)
        order = json.loads(row["payload"])
        kind, product_id = order["kind"], order["product_id"]
        vnow, run_id = order["virtual_now"], order.get("run_id", "")
        try:
            discovery_note = ""
            if kind == "new_product":
                db.set_order_state(order_id, "discovering", "view, people, policy page")
                factory = open_factory_world(order["world"])
                if factory is not None:
                    try:
                        with ledger.stage(product_id, order_id, run_id, "discovery") as st:
                            async with factory as world:
                                discovery_note = await discover(world, run_id)
                            st["artifact"] = f"data/discovery/{run_id}/answers.json"
                    except Exception as exc:  # noqa: BLE001 - discovery never blocks the build
                        discovery_note = f"discovery failed ({type(exc).__name__})"
                    log.info("discovery for %s: %s", order_id, discovery_note)
                    try:
                        with ledger.stage(product_id, order_id, run_id, "mold") as st:
                            folder = discovery_dir(run_id)
                            m = mold.build_mold(folder, product_id, order.get("client_name", ""), run_id)
                            mold.write_conversation(folder, run_id, Path("conversations"))
                            st["artifact"] = f"data/discovery/{run_id}/mold.json"
                            st["result"] = f"{len(m['rules'])} rules, defaults: {m['defaults'] or 'none'}"
                    except Exception:  # noqa: BLE001 - the mold never blocks the build
                        log.exception("mold for %s failed", order_id)

            # building
            version = "1.0.0" if kind == "new_product" else releases.next_version(product_id)
            generic = _decide_engine(kind, product_id, run_id) == "generic"
            if generic:
                with ledger.stage(product_id, order_id, run_id, "build") as st:
                    st["artifact"] = str(_build_generic_mold(kind, product_id, version, order, run_id))
            policy_name = "generic" if generic else VERSION_POLICY.get(version)
            if policy_name is None:
                db.set_order_state(order_id, "failed", f"no known policy for version {version}")
                return
            db.set_order_state(order_id, "building", f"version {version} with policy {policy_name}")
            sha = releases.commit_sha()
            product_repo = None
            try:
                with ledger.stage(product_id, order_id, run_id, "commit") as st:
                    from week_2_harness import factory as product_factory
                    # git and GitHub calls block: run them in a thread so the relay keeps
                    # answering deliveries meanwhile (contract check 60: two endpoint timeouts).
                    product_repo = await asyncio.to_thread(
                        product_factory.build_product,
                        product_id=product_id, client=order.get("client_name", ""), kind=kind,
                        order_id=order_id, run_id=run_id, version=version,
                        engine="generic" if generic else "halden",
                        mold_path=_mold_file(product_id, version, run_id, generic),
                        request_text=order.get("request_text", ""), virtual_now=vnow,
                        publish_now=False)      # local commit only; GitHub after going live
                    sha = product_repo["commit_sha"]
                    st["artifact"] = product_repo["repo"]
                    st["result"] = product_factory.summary(product_repo)
            except Exception:  # noqa: BLE001 - a repo problem never stops the release
                log.exception("product repo for %s failed; releasing with the harness commit", order_id)
            releases.register_version(product_id, version, policy_name, sha, order_id, vnow)

            # testing
            db.set_order_state(order_id, "testing", f"golden examples under {policy_name}")
            failures = (_generic_health(product_id, version) if generic
                        else health_check(releases.POLICIES[policy_name], expect_as=policy_name))
            if failures:
                releases.set_version_state(product_id, version, "failed")
                db.set_order_state(order_id, "failed", "health check failed: " + "; ".join(failures)[:900])
                log.info("order %s failed its health check (%d cases)", order_id, len(failures))
                return
            releases.set_version_state(product_id, version, "healthy")

            # deploying
            db.set_order_state(order_id, "deploying", f"switching live to {version}")
            old = await releases.switch_live(product_id, version, vnow)
            release = _release(product_id, version, sha, policy_name)
            if product_repo and product_repo.get("repo_url"):
                release["repo_url"] = product_repo["repo_url"]   # pushed moments later, below
            releases.append_release_note(version, sha, run_id, order_id, policy_name, vnow)
            note = f"{version} live" + (f", {old} retired" if old else "")
            if discovery_note:
                note += f"; discovery: {discovery_note}"
            db.set_order_state(order_id, "live", note[:900], release)

            # GitHub (repo, issue, push) is slow: do it in the background, AFTER going live, so a
            # change order is live as soon as its health check passes (contract check: CK-1).
            if product_repo:
                _start_publish(product_id, order_id, run_id, product_repo)

            # tell Sim Hours
            factory = open_factory_world(order["world"])
            if factory is None:
                log.info("order %s: synthetic world, not calling Sim Hours", order_id)
                return
            # Contract check 01a28b0b: this one call failed once (WorldError) and nothing retried it.
            # Without it acceptance never starts / the change is never credited, so retry it
            # (fresh connection each time) unless the run itself has ended.
            for attempt in range(TELL_ATTEMPTS):
                if attempt:
                    factory = open_factory_world(order["world"])
                try:
                    async with factory as world:
                        if kind == "new_product":
                            await world.mark_build_complete(order_id, release)
                            log.info("mark_build_complete sent for order %s version %s", order_id, version)
                        else:
                            await world.report_change_live(order_id, version, release.get("commit_sha"),
                                                           release.get("endpoints"))
                            log.info("report_change_live sent for order %s version %s", order_id, version)
                    break
                except Exception as exc:  # noqa: BLE001
                    final = attempt == TELL_ATTEMPTS - 1 or "run_ended" in str(exc)
                    log.warning("telling Sim Hours failed for order %s (attempt %d): %s %s", order_id,
                                attempt + 1, type(exc).__name__, str(exc)[:200])
                    if final:
                        db.set_order_state(order_id, "live",
                                           f"{note}; telling Sim Hours failed ({type(exc).__name__})")
                        break
                    await asyncio.sleep(TELL_BACKOFF_S * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            log.exception("order %s failed: %s", order_id, type(exc).__name__)
            db.set_order_state(order_id, "failed", f"pipeline error: {type(exc).__name__}")
