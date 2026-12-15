"""The order pipeline: what happens AFTER submit_order has said "accepted".

submit_order must answer within 10 seconds, so the real work runs here as a
background task. order_status shows each step:

    queued -> building -> testing -> deploying -> live      (or -> failed)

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


def open_factory_world(world: dict) -> WorldClient:
    """World client with the FACTORY token (release steps). Tests replace this."""
    return WorldClient(world["mcp_url"], world["factory_token"])


def _release(product_id: str, version: str, sha: str | None, policy_name: str) -> dict:
    release = {"product_id": product_id, "version": version,
               "notes": f"Halden Trail refund desk, policy {policy_name}"}
    url = releases.repo_url()
    if url and url.startswith("https://"):
        release["repo_url"] = url
    if sha and re.fullmatch(r"[0-9a-f]{7,64}", sha):
        release["commit_sha"] = sha
    public = os.environ.get("PUBLIC_URL", "")
    if public.startswith("https://"):
        release["endpoints"] = {"mcp": public.rstrip("/") + "/mcp"}
    return release


async def run_order(order_id: str) -> None:
    """Take one accepted order all the way to live (or failed)."""
    async with _pipeline_lock():
        row = db.get_order(order_id)
        order = json.loads(row["payload"])
        kind, product_id = order["kind"], order["product_id"]
        vnow, run_id = order["virtual_now"], order.get("run_id", "")
        try:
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
            db.set_order_state(order_id, "live", note, release)

            # tell Sim Hours
            try:
                async with open_factory_world(order["world"]) as world:
                    if kind == "new_product":
                        await world.mark_build_complete(order_id, release)
                        log.info("mark_build_complete sent for order %s version %s", order_id, version)
                    else:
                        await world.report_change_live(order_id, version, release.get("commit_sha"),
                                                       release.get("endpoints"))
                        log.info("report_change_live sent for order %s version %s", order_id, version)
            except Exception as exc:  # noqa: BLE001
                log.info("telling Sim Hours failed for order %s: %s", order_id, type(exc).__name__)
                db.set_order_state(order_id, "live",
                                   f"{note}; telling Sim Hours failed ({type(exc).__name__})")
        except Exception as exc:  # noqa: BLE001
            log.info("order %s failed: %s", order_id, type(exc).__name__)
            db.set_order_state(order_id, "failed", f"pipeline error: {type(exc).__name__}")
