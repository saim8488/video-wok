"""Tools the agent can call. Importing the package registers all of them."""
from agent_tools import fuse  # noqa: F401  (registers the fuse_* tools)
from agent_tools.registry import REGISTRY, Tool, call, schemas, tool

__all__ = ["REGISTRY", "Tool", "call", "schemas", "tool"]
