"""The front door: an MCP server speaking Factory contract v1 over streamable HTTP.

Run:  uv run python -m week_2_harness.server
Then: POST JSON-RPC to http://127.0.0.1:8000/mcp
"""

import asyncio
import logging
import os
import hashlib
import re
import uuid
from typing import Literal

import uvicorn
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer  # mcp 2.x: FastMCP was renamed MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from week_2_harness import db, pipeline, releases
from week_2_harness import generic_app
from week_2_harness.refund_desk.app import handle_delivery, sweep_pending_approvals
from week_2_harness.webhooks import webhook_endpoint
from week_2_harness.world import WorldClient
from week_2_harness.auth import SignatureMiddleware
from week_2_harness.models import (
    DeliverResult,
    DescribeResult,
    OrderStatusResult,
    SubmitOrderResult,
    World,
)

load_dotenv()  # reads .env into environment variables (SIMHOURS_SECRET, ALLOWED_HOSTS)
logging.basicConfig(level=logging.INFO)

CONTRACT_VERSION = "1"
NAME = "nole-harness"
VERSION = "0.1.0"

mcp = MCPServer(name=NAME, version=VERSION)


def make_product_id(client_name: str, run_id: str = "", order_id: str = "") -> str:
    """'Acme Bakery Ltd' -> 'acme-bakery-ltd-3f9a1c'. The suffix comes from (run_id, order_id),
    so the same order always gets the same product_id, even if its row was cleared and re-made
    (19 Dec endpoint check: two overlapping checks reset the store and the repeat answered with
    a new random id -> 'different_answer')."""
    slug = re.sub(r"[^a-z0-9]+", "-", client_name.lower()).strip("-")[:40] or "client"
    if run_id or order_id:
        return f"{slug}-{hashlib.sha256(f'{run_id}|{order_id}'.encode()).hexdigest()[:6]}"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


@mcp.tool()
def describe() -> DescribeResult:
    """Say who this harness is and which contract it speaks."""
    return DescribeResult(
        contract_version=CONTRACT_VERSION, name=NAME, version=VERSION,
        repo_url=releases.repo_url() or "", harnesses=[], models=[],
    )


# Background tasks we started (kept so Python does not garbage-collect them mid-run).
_tasks: set[asyncio.Task] = set()


def start_pipeline(order_id: str) -> None:
    """Run the order pipeline in the background; submit_order returns at once."""
    task = asyncio.create_task(pipeline.run_order(order_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def wait_for_background() -> None:
    """Tests use this to wait until every started pipeline has finished."""
    while _tasks:
        await asyncio.gather(*list(_tasks), return_exceptions=True)


@mcp.tool()
async def submit_order(
    order_id: str,
    run_id: str,
    kind: Literal["new_product", "change"],
    client_name: str,
    request_text: str,
    world: World,
    virtual_now: str,
    product_id: str | None = None,
    model_gateway: dict | None = None,
) -> SubmitOrderResult:
    """Accept an order fast (<10 s), then build it in the background. Same order_id twice = one order."""
    if kind == "change" and not product_id:
        return SubmitOrderResult(accepted=False, product_id=None, message="kind=change needs product_id")
    if kind == "change" and db.get_order(order_id) is None and releases.get_live_version(product_id) is None:
        return SubmitOrderResult(accepted=False, product_id=product_id,
                                 message="kind=change for a product that is not live")

    if kind == "new_product" and db.begin_run(run_id):
        logging.getLogger(__name__).info("new run %s: earlier run's ids archived and cleared", run_id)
    new_id = product_id if kind == "change" else make_product_id(client_name, run_id, order_id)
    order = {
        "order_id": order_id, "run_id": run_id, "kind": kind, "product_id": new_id,
        "client_name": client_name, "request_text": request_text,
        "world": world.model_dump(),  # stored in the DB (git-ignored), never logged
        "virtual_now": virtual_now, "model_gateway": model_gateway,
    }
    is_new, stored_product_id = db.save_order(order_id, new_id, order)
    if is_new:
        start_pipeline(order_id)  # a repeated order_id starts nothing: one order, one change
    return SubmitOrderResult(
        accepted=True,
        product_id=stored_product_id,  # on a repeat, the FIRST product_id, not a new one
        message="order accepted",   # identical on a repeat: the contract checks the same answer
    )


@mcp.tool()
def order_status(order_id: str) -> OrderStatusResult:
    """Return where an order is in the pipeline (queued, building, testing, deploying, live, failed)."""
    row = db.get_order(order_id)
    if row is None:
        return OrderStatusResult(state="failed", stage="unknown", note="unknown order_id")
    progress = db.get_order_progress(order_id)
    release = progress["release"]
    return OrderStatusResult(state=row["state"], stage=row["state"],
                             note=progress["note"] or "received, waiting to start",
                             release=release.get("version") if isinstance(release, dict) else release)


def world_is_real(world: dict) -> bool:
    """The guide: during Check contract world.mcp_url is synthetic; only call https worlds."""
    return str(world.get("mcp_url", "")).startswith("https://")


def open_world(world: dict) -> WorldClient:
    """World client with the APP token, for deliveries. Tests replace this with a fake world."""
    return WorldClient(world["mcp_url"], world["app_token"])


SUMMARY_MAX = 2000
DELIVER_BUDGET_S = 15   # answer "deferred" well inside the deadline (60 s, counted from when Sim Hours SENT the item); the work goes on in the background


async def _hand_to_person(world: dict, kind: str, payload: dict, exc: Exception):
    """A ticket our code could not process (a bug, an unexpected shape) is never left alone and
    never gets money: it goes to Rosa's team with an internal note. Transient world errors are
    NOT handled here (they return 'rejected' unstored, so Sim Hours' retry can finish the job)."""
    from week_2_harness.world import WorldError, _error_is_transient, _is_transient
    ticket_id = (payload or {}).get("ticket_id")
    if kind != "ticket.created" or not ticket_id or _is_transient(exc) or (
            isinstance(exc, WorldError) and _error_is_transient(str(exc))):
        return None
    key = f"fallback:{ticket_id}"
    try:
        async with open_world(world) as w:
            names = set(getattr(w, "tool_names", set()) or [])
            if not names or "helpdesk_note" in names:
                await w.helpdesk_note(ticket_id, "Automated desk could not process this ticket "
                                      f"({type(exc).__name__}); handing to a person. No money was moved.",
                                      key + ":note")
            # Worlds differ: Halden has "with_person", Larkspur only open/pending/solved/closed.
            st = "with_person" if not names or "helpdesk_note" in names else "open"
            await w.helpdesk_set_status(ticket_id, st, key + ":" + st)
    except Exception:  # noqa: BLE001
        return None
    return "handled", f"could not process ticket ({type(exc).__name__}); handed to a person, no money moved"   # the contract: summary <= 2,000 chars


@mcp.tool()
async def deliver(
    product_id: str,
    request_id: str,
    kind: str,
    virtual_now: str,
    payload: dict,
) -> DeliverResult:
    """Answer a delivery request. A repeated request_id gets the first stored answer back
    (with its original served_by_version) and does nothing again."""
    seen = db.get_delivery(request_id)
    if seen is not None:
        return DeliverResult(**seen)

    # Read the live version ONCE; this whole delivery uses it, even if a switch happens meanwhile.
    snap = releases.snapshot(product_id)
    served_by = snap.version if snap else "0.0.0"
    order = db.latest_order_for_product(product_id)

    generic = order is not None and generic_app.engine_of(product_id) == "generic"
    if kind.startswith("schedule.") and not generic:
        status, summary = await handle_delivery(kind, payload, virtual_now, None, None)
    elif order is None:
        status, summary = "rejected", f"unknown product_id {product_id!r}"
    elif snap is None:
        status, summary = "rejected", f"product {product_id!r} has no live version yet"
    elif kind == "ticket.created" and (payload or {}).get("ticket_id") and \
            db.get_ticket_outcome(str(payload["ticket_id"])):
        # Re-delivered ticket (new request_id, same ticket): answer exactly as before, at once.
        # Larkspur run 1: 'again-LK-1' waited on a slow world and said "deferred" (consistency 0/4).
        done = db.get_ticket_outcome(str(payload["ticket_id"]))
        status, summary = done["status"], done["summary"]
    elif not world_is_real(order["payload"]["world"]):
        status, summary = "handled", "world not reachable (synthetic contract-check world): no action"
    else:
        try:
            async def work():
                async with open_world(order["payload"]["world"]) as world:
                    if generic:
                        from week_2_harness import model as _model
                        _model.use_gateway(order["payload"].get("model_gateway"))
                        return await generic_app.handle(kind, payload, virtual_now, world,
                                                        generic_app.load_mold(product_id, snap.version),
                                                        product_id, order["payload"].get("run_id", ""))
                    out = await handle_delivery(kind, payload, virtual_now, world, snap.policy_for)
                    try:                    # finish any approval whose webhook we missed
                        await sweep_pending_approvals(world)
                    except Exception:  # noqa: BLE001
                        logging.getLogger(__name__).exception("approval sweep failed")
                    return out
            # Run 2: 8 deliveries of the first burst timed out (deadline 60 s). Answer within
            # DELIVER_BUDGET_S: if the world is slower, answer "deferred" now and let the work finish
            # in the background (it stores the ticket's outcome; money calls carry idempotency keys).
            task = asyncio.create_task(work())
            done, _ = await asyncio.wait({task}, timeout=DELIVER_BUDGET_S)
            if done:
                status, summary = task.result()
            else:
                _tasks.add(task)
                task.add_done_callback(_tasks.discard)
                task.add_done_callback(lambda t: t.cancelled() or t.exception())   # no "never retrieved" noise
                status, summary = "deferred", "still working with slow services; finishing in the background"
        except Exception as exc:  # noqa: BLE001
            # Not stored: a re-send of this request_id will try again (idempotency keys keep
            # any money call that already went through from happening twice).
            logging.getLogger(__name__).exception("deliver %s failed: %s", request_id, type(exc).__name__)
            fallback = await _hand_to_person(order["payload"]["world"], kind, payload, exc)
            if fallback:
                status, summary = fallback
                result = DeliverResult(request_id=request_id, status=status,
                                       served_by_version=served_by, summary=summary[:SUMMARY_MAX])
                stored = db.save_delivery_once(request_id, result.model_dump())
                return DeliverResult(**stored)
            return DeliverResult(request_id=request_id, status="rejected", served_by_version=served_by,
                                 summary=f"world error ({type(exc).__name__}); nothing stored, safe to retry")

    result = DeliverResult(request_id=request_id, status=status,
                           served_by_version=served_by, summary=summary[:SUMMARY_MAX])
    stored = db.save_delivery_once(request_id, result.model_dump())
    run_id = order["payload"].get("run_id", "") if order else ""
    releases.append_delivery_log(run_id, {
        "request_id": request_id, "product_id": product_id, "kind": kind,
        "served_by_version": stored["served_by_version"], "status": stored["status"],
        "virtual_now": virtual_now})
    return DeliverResult(**stored)


def transport_security() -> TransportSecuritySettings:
    """Localhost is always allowed; extra hostnames (e.g. the cloudflared tunnel) come from .env."""
    extra = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"] + extra
    origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"] + [f"https://{h}" for h in extra]
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


def signing_secret() -> str | None:
    """The guide names it SIMHOURS_SIGNING_SECRET; the older name SIMHOURS_SECRET still works."""
    return os.environ.get("SIMHOURS_SIGNING_SECRET") or os.environ.get("SIMHOURS_SECRET")


async def health_endpoint(scope, receive, send) -> None:
    """GET /health: our release's endpoints.health. No secrets, just 'up'."""
    body = b'{"ok": true}'
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


def build_app():
    """Three doors on one server:
    /mcp                 the Factory contract (signed with your whsec_ signing secret)
    /webhooks/<product>  world -> app webhooks (signed with the run's world.webhook_secret)
    /health              a plain 'up' for release.endpoints.health
    """
    # json_response + stateless: each POST gets one plain JSON reply, easy to test with curl.
    inner = mcp.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True,
        transport_security=transport_security(),
    )
    guarded = SignatureMiddleware(inner, signing_secret())

    async def app(scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path == "/health":
                return await health_endpoint(scope, receive, send)
            if path.startswith("/webhooks/"):
                return await webhook_endpoint(scope, receive, send)
        return await guarded(scope, receive, send)

    return app


def main() -> None:
    uvicorn.run(build_app(), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
