"""A small registry of tools the agent can call.

A tool is a plain function plus a JSON-schema description of its arguments.
`schemas()` returns them in the OpenAI function-calling shape, which is also what
Qwen3's chat template takes as `tools=`. Tools import their heavy dependencies
inside the function body, so the registry loads (and its tests run) without them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON schema of the keyword arguments
    fn: Callable[..., dict]
    group: str = ""

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, properties: dict | None = None, required: tuple[str, ...] = (), group: str = ""):
    """Register the decorated function as a tool."""

    def wrap(fn):
        if name in REGISTRY:
            raise ValueError(f"tool {name!r} is registered twice")
        params = {"type": "object", "properties": properties or {}, "required": list(required)}
        REGISTRY[name] = Tool(name, description, params, fn, group)
        return fn

    return wrap


def schemas(group: str | None = None) -> list[dict]:
    """Tool specs for the chat template, optionally only those whose group starts with `group`."""
    return [t.schema() for t in REGISTRY.values() if group is None or t.group.startswith(group)]


def call(name: str, arguments: dict | str | None = None) -> dict:
    """Run one tool call and return an observation the agent can read.

    Failures come back as `{"ok": False, "error": ...}` rather than raising: a
    bad argument is something the policy should see and recover from, not a crash
    of the rollout. `arguments` may be the raw JSON string a model emitted.
    """
    if name not in REGISTRY:
        return {"ok": False, "error": f"unknown tool {name!r}"}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
    except json.JSONDecodeError as e:
        return {"ok": False, "error": f"arguments are not valid JSON: {e}"}
    t = REGISTRY[name]
    unknown = set(args) - set(t.parameters["properties"])
    missing = [k for k in t.parameters["required"] if k not in args]
    if unknown or missing:
        return {"ok": False, "error": f"unknown arguments {sorted(unknown)}, missing {missing}"}
    try:
        return {"ok": True, "result": t.fn(**args)}
    except Exception as e:  # FastAPI's HTTPException carries the useful message in .detail
        return {"ok": False, "error": str(getattr(e, "detail", None) or e) or type(e).__name__}
