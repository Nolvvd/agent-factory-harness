"""The front door: an MCP server speaking Factory contract v1 over streamable HTTP.

Run:  uv run python -m week_2_harness.server
Then: POST JSON-RPC to http://127.0.0.1:8000/mcp
"""

import asyncio
import logging
import os
import re
import uuid
from typing import Literal

import uvicorn
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer  # mcp 2.x: FastMCP was renamed MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from week_2_harness import db, pipeline, releases
from week_2_harness.refund_desk.app import handle_delivery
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


def make_product_id(client_name: str) -> str:
    """'Acme Bakery Ltd' -> 'acme-bakery-ltd-3f9a1c'"""
    slug = re.sub(r"[^a-z0-9]+", "-", client_name.lower()).strip("-")[:40] or "client"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


@mcp.tool()
def describe() -> DescribeResult:
    """Say who this harness is and which contract it speaks."""
    return DescribeResult(
        contract_version=CONTRACT_VERSION, name=NAME, version=VERSION,
        repo_url="", harnesses=[], models=[],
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

    new_id = product_id if kind == "change" else make_product_id(client_name)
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
        message="order accepted" if is_new else "duplicate order_id: already accepted",
    )


@mcp.tool()
def order_status(order_id: str) -> OrderStatusResult:
    """Return where an order is in the pipeline (queued, building, testing, deploying, live, failed)."""
    row = db.get_order(order_id)
    if row is None:
        return OrderStatusResult(state="failed", stage="unknown", note="unknown order_id")
    progress = db.get_order_progress(order_id)
    return OrderStatusResult(state=row["state"], stage=row["state"],
                             note=progress["note"] or "received, waiting to start",
                             release=progress["release"])


def open_world(world: dict) -> WorldClient:
    """World client with the APP token, for deliveries. Tests replace this with a fake world."""
    return WorldClient(world["mcp_url"], world["app_token"])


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

    if kind.startswith("schedule."):
        status, summary = await handle_delivery(kind, payload, virtual_now, None, None)
    elif order is None:
        status, summary = "rejected", f"unknown product_id {product_id!r}"
    elif snap is None:
        status, summary = "rejected", f"product {product_id!r} has no live version yet"
    else:
        async with open_world(order["payload"]["world"]) as world:
            status, summary = await handle_delivery(kind, payload, virtual_now, world, snap.policy_for)

    result = DeliverResult(request_id=request_id, status=status,
                           served_by_version=served_by, summary=summary)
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


def build_app():
    # json_response + stateless: each POST gets one plain JSON reply, easy to test with curl.
    inner = mcp.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True,
        transport_security=transport_security(),
    )
    return SignatureMiddleware(inner, os.environ.get("SIMHOURS_SECRET"))


def main() -> None:
    uvicorn.run(build_app(), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
