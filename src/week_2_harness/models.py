"""Contract v1 shapes, written as pydantic models.

Why pydantic: the MCP SDK reads these classes to (1) publish a JSON schema for
each tool, so callers know exactly what to send, (2) reject bad input before our
code runs, and (3) return results as structuredContent (real JSON fields), not
just a text blob.
"""

from typing import Literal

from pydantic import BaseModel, Field

OrderState = Literal["queued", "discovering", "building", "testing", "deploying", "live", "failed"]


class World(BaseModel):
    mcp_url: str
    # repr=False: the tokens never show up if a World object is printed or logged.
    factory_token: str = Field(repr=False)
    app_token: str = Field(repr=False)
    # Signs the webhooks the world POSTs to our release.webhook_url (approval.decided, refund.settled).
    webhook_secret: str | None = Field(default=None, repr=False)
    inbound_url: str | None = None
    inbound_secret: str | None = Field(default=None, repr=False)
    expires_at: str | None = None   # lenient: never reject an order over a missing extra field


class DescribeResult(BaseModel):
    contract_version: str
    name: str
    version: str
    repo_url: str
    harnesses: list[str]
    models: list[str]


class SubmitOrderResult(BaseModel):
    accepted: bool
    product_id: str | None
    message: str


class OrderStatusResult(BaseModel):
    state: OrderState
    stage: str
    note: str
    release: str | None = None   # the contract wants the version string, e.g. "1.0.0"


class DeliverResult(BaseModel):
    request_id: str
    status: Literal["handled", "deferred", "rejected"]
    served_by_version: str
    summary: str
