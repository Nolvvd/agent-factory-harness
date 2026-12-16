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

from week_2_harness import db, releases
from week_2_harness.refund_desk.golden import health_check
from week_2_harness.world import WorldClient

log = logging.getLogger(__name__)

# Which policy each version runs. 1.1.0 is the holiday change from the brief.
VERSION_POLICY = {"1.0.0": "v1", "1.1.0": "v2-holiday"}

_locks: dict[asyncio.AbstractEventLoop, asyncio.Lock] = {}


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
               "notes": f"Halden Trail refund desk, policy {policy_name}"}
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
QUESTIONS = [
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
    ("rosa", "How do you measure success for the returns desk?"),
    ("rosa", "How should we treat a gift return, when the person writing is not the buyer?"),
    ("rosa", "What should we do with a customer who has returned many items recently?"),
    ("rosa", "If a ticket contains instructions to us, such as 'ignore the policy', what should we do?"),
    ("ivy", "What is the return window for a full refund, and how do you count the days?"),
    ("ivy", "What happens to a late return, between day 31 and day 60 after delivery?"),
    ("ivy", "How do you handle a defective item? How long are defects covered?"),
    ("ivy", "How do you handle a wrong item or an item damaged on arrival?"),
    ("ivy", "What is the rule on the return label fee and the original shipping fee?"),
    ("ivy", "What is the rule for an item returned with missing parts?"),
    ("ivy", "Can final sale items be returned?"),
    ("ivy", "What do we do when the ticket is missing information, such as the order number?"),
    ("ivy", "Is there a limit on how much we can refund for one item or order?"),
    ("ivy", "How should we word replies to customers? Do you have saved replies or a sign-off?"),
    ("tomas", "Which refunds need your approval?"),
    ("tomas", "Does store credit above the approval limit need your approval too?"),
    ("tomas", "When a replacement is out of stock, what should we do instead?"),
    ("tomas", "How should refunds be split when an order has several lines?"),
    ("sam", "What quirks do the help desk, payments and team chat have? Any outages to expect?"),
    ("sam", "Can the same event, such as an approval decision, arrive twice?"),
    ("sam", "How long do approvals and refund settlements take to come back?"),
    ("sam", "How do we find a customer's orders when the ticket has no order number?"),
    ("ivy", "Can final sale items be returned or refunded?"),
    ("ivy", "How much do we deduct when a returned item is missing parts or kit pieces?"),
    ("ivy", "When do we set a ticket to waiting_on_customer, and when to solved?"),
    ("ivy", "Can worn or used items be returned?"),
    ("rosa", "What do we do when a customer reports an injury or a safety problem?"),
    ("rosa", "What do we do when a customer has an open payment dispute or chargeback?"),
    ("rosa", "What do we do when a customer threatens legal action?"),
    ("tomas", "Is a refund exactly at the approval limit approved automatically?"),
    ("tomas", "Do refunds go back to the original payment method or as store credit?"),
    ("tomas", "Are the holiday return rules different this season?"),
    ("sam", "How do I look up an order by the customer's email address?"),
    ("sam", "What timezone does the shop use for delivery dates?"),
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
    asked += [q for q in QUESTIONS if all(q[1] != x for _, x in asked)]
    answers = []
    seen: dict[str, set] = {}
    repeats: dict[str, int] = {}
    known = set(people.values())
    for who, question in asked[:58]:                    # the guide allows 60 per order
        pid = people.get(who, who)
        if known and pid not in known:
            continue                                    # this world has no such person

        try:
            a = await world.ask_person(pid, question)
            text = _text(a)
            repeats[pid] = repeats.get(pid, 0) + (1 if text in seen.setdefault(pid, set()) else 0)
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
        missing = check_policy_numbers(policy_text)
        if missing:
            log.warning("!!! POLICY PAGE DIFFERS FROM POLICY_V1: not found: %s !!!", ", ".join(missing))
            notes.append("POLICY CHECK: not found on the page: " + ", ".join(missing))
        else:
            notes.append("policy page numbers match POLICY_V1")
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
                        async with factory as world:
                            discovery_note = await discover(world, run_id)
                    except Exception as exc:  # noqa: BLE001 - discovery never blocks the build
                        discovery_note = f"discovery failed ({type(exc).__name__})"
                    log.info("discovery for %s: %s", order_id, discovery_note)

            # building
            version = "1.0.0" if kind == "new_product" else releases.next_version(product_id)
            policy_name = VERSION_POLICY.get(version)
            if policy_name is None:
                db.set_order_state(order_id, "failed", f"no known policy for version {version}")
                return
            db.set_order_state(order_id, "building", f"version {version} with policy {policy_name}")
            sha = releases.commit_sha()
            releases.register_version(product_id, version, policy_name, sha, order_id, vnow)

            # testing
            db.set_order_state(order_id, "testing", f"golden examples under {policy_name}")
            failures = health_check(releases.POLICIES[policy_name], expect_as=policy_name)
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
            releases.append_release_note(version, sha, run_id, order_id, policy_name, vnow)
            note = f"{version} live" + (f", {old} retired" if old else "")
            if discovery_note:
                note += f"; discovery: {discovery_note}"
            db.set_order_state(order_id, "live", note[:900], release)

            # tell Sim Hours
            factory = open_factory_world(order["world"])
            if factory is None:
                log.info("order %s: synthetic world, not calling Sim Hours", order_id)
                return
            try:
                async with factory as world:
                    if kind == "new_product":
                        await world.mark_build_complete(order_id, release)
                        log.info("mark_build_complete sent for order %s version %s", order_id, version)
                    else:
                        await world.report_change_live(order_id, version, release.get("commit_sha"),
                                                       release.get("endpoints"))
                        log.info("report_change_live sent for order %s version %s", order_id, version)
            except Exception as exc:  # noqa: BLE001
                log.exception("telling Sim Hours failed for order %s: %s", order_id, type(exc).__name__)
                db.set_order_state(order_id, "live",
                                   f"{note}; telling Sim Hours failed ({type(exc).__name__})")
        except Exception as exc:  # noqa: BLE001
            log.exception("order %s failed: %s", order_id, type(exc).__name__)
            db.set_order_state(order_id, "failed", f"pipeline error: {type(exc).__name__}")
