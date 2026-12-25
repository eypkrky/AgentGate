"""Server-owned tool definitions. Resolving a request never runs its handler."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType

from .decisions import ORDER, Control

from .proposals import JsonProposal, Proposal
from .store import now

ORDER_STATUS = "orders.get_status"
NAME = r"^[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,47}$"


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    minimum: Control
    valid: Callable[[str], bool]
    run: Callable[..., dict]
    # A changed destination or operation must invalidate outstanding grants.
    scope: str
    hint: str = ""
    options: tuple[str, ...] = ()
    prepare: Callable[[str, dict], Proposal] | None = None
    verify: Callable[[str, Proposal], None] | None = None
    classification: str = "read_trusted"
    accepts_args: Callable[[dict], dict] | None = None
    root_dir: str | None = None


@dataclass(frozen=True)
class Action:
    tool: Tool
    resource: str
    target: str
    review: bool = False

    def floor(self, volume: Control) -> Control:
        controls = [volume, self.tool.minimum]
        if self.review:
            controls.append(
                Control(
                    "APPROVAL",
                    "GRANT_REVIEW",
                    "Bu yetki her çalıştırmada onay gerektirir.",
                    75,
                    "HIGH",
                )
            )
        return max(controls, key=lambda c: ORDER.index(c.action))

    def execute(self, proposal=None, arguments=None):
        if self.tool.prepare:
            if not isinstance(proposal, Proposal):
                raise ValueError("Onaylanmış içerik gerekli.")
            return self.tool.run(self.resource, proposal)
        if self.tool.accepts_args is not None:
            if isinstance(proposal, JsonProposal):
                return self.tool.run(self.resource, proposal.arguments)
            return self.tool.run(self.resource, arguments or {})
        return self.tool.run(self.resource)


class Registry:
    def __init__(self, definitions):
        tools = {}
        for tool in definitions:
            if (
                not re.fullmatch(NAME, tool.name)
                or tool.name in tools
                or tool.minimum.action not in ORDER
                or (tool.prepare is not None and tool.minimum.action != "APPROVAL")
                or not tool.scope
            ):
                raise ValueError("Geçersiz veya yinelenen araç tanımı.")
            tools[tool.name] = tool
        self.tools = MappingProxyType(tools)

    def bind(self, name, store, resource, review=False):
        tool = self.tools.get(name)
        if not tool or not tool.valid(resource):
            return None
        if name == ORDER_STATUS:
            # Retain the original target identity for historical rolling quotas.
            key = f"{store}/{resource}"
        else:
            key = json.dumps(
                [store, name, tool.scope, tool.minimum.action, resource, review],
                separators=(",", ":"),
            )
        return Action(tool, resource, hashlib.sha256(key.encode()).hexdigest(), review)


def order_tool(get_source):
    def read(resource):
        source = get_source()
        oid = int(resource)
        return {
            "id": oid,
            "status": source.fetch(oid),
            "checked": now(),
            "source": source.mode,
        }

    return Tool(
        ORDER_STATUS,
        "Sipariş durumu",
        Control("ALLOW", "PERMITTED", "Sipariş ataması doğrulandı."),
        lambda value: bool(re.fullmatch(r"[1-9][0-9]{0,9}", value)),
        read,
        "orders-v1",
    )
