"""The tool registry: schemas match the functions, and calls fail as observations.

None of this runs the Fuse pipeline, so it needs none of Fuse's dependencies.
"""
import inspect
import json

from agent_tools import REGISTRY, call, schemas
from agent_tools.registry import tool


def test_every_schema_matches_its_function():
    assert REGISTRY
    for t in REGISTRY.values():
        sig = inspect.signature(t.fn).parameters
        props, required = t.parameters["properties"], t.parameters["required"]
        assert set(props) == set(sig), t.name
        assert set(required) <= set(props), t.name
        # a required argument must not have a default, and an optional one must
        for name, p in sig.items():
            assert (p.default is inspect.Parameter.empty) == (name in required), (t.name, name)


def test_schemas_are_chat_template_shaped():
    specs = schemas()
    assert len(specs) == len(REGISTRY)
    for s in specs:
        assert s["type"] == "function"
        assert set(s["function"]) == {"name", "description", "parameters"}
        json.dumps(s)  # must serialise for the prompt
    assert all(s["function"]["name"].startswith("fuse_") for s in schemas("fuse.brand"))


def test_bad_calls_come_back_as_errors():
    assert not call("no_such_tool", {})["ok"]
    assert "missing" in call("fuse_write_script", {})["error"]
    assert "unknown" in call("fuse_write_script", {"topic": "x", "colour": "red"})["error"]
    assert "JSON" in call("fuse_write_script", "{not json")["error"]


def test_call_runs_the_function_and_catches_its_failure():
    class Detail(Exception):
        detail = "audio not found"

    @tool("_test_echo", "echo", {"x": {"type": "integer"}}, required=("x",))
    def echo(x):
        if x < 0:
            raise Detail()
        return {"x": x}

    try:
        assert call("_test_echo", '{"x": 3}') == {"ok": True, "result": {"x": 3}}
        assert call("_test_echo", {"x": -1}) == {"ok": False, "error": "audio not found"}
    finally:
        del REGISTRY["_test_echo"]
