import asyncio
import uuid

import pytest
from sqlalchemy import text

pytest.importorskip("mcp")

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from langapp import mcp_server  # noqa: E402
from langapp.services.insights import Insights  # noqa: E402

LEARNER = uuid.UUID("11111111-1111-1111-1111-111111111111")


def run(coroutine):
    return asyncio.run(coroutine)


def tool_list() -> dict:
    return {tool.name: tool for tool in run(mcp_server.server.list_tools())}


def test_every_tool_is_read_only_and_described():
    tools = tool_list()
    assert set(tools) == {
        "list_learners",
        "list_lessons",
        "get_lesson_words",
        "get_weak_vocabulary",
        "get_learning_history",
        "get_ai_usage",
    }
    for tool in tools.values():
        assert tool.annotations.read_only_hint is True
        assert len(tool.description) > 40
        for name, schema in tool.input_schema.get("properties", {}).items():
            assert schema.get("description"), f"{tool.name}.{name} has no description"


def test_schemas_tell_the_agent_valid_values_and_output_fields():
    tools = tool_list()
    learning = tools["list_lessons"].input_schema["properties"]["learning"]
    assert learning["enum"] == ["eng", "spa", "rus", "cat"]
    assert "list_learners" in tools["get_weak_vocabulary"].input_schema["properties"]["user_id"]["description"]
    output = str(tools["get_weak_vocabulary"].output_schema)
    for field in ("word", "translation", "attempts", "correct"):
        assert field in output


@pytest.fixture
def db_tools(session_factory, monkeypatch):
    monkeypatch.setattr(mcp_server, "_insights", Insights(session_factory))
    with session_factory.begin() as session:
        session.execute(
            text(
                "INSERT INTO user_progress VALUES (:u, 'word', 'eng:woman', 5, 1, 0, now(), now()), "
                "(:u, 'word', 'eng:boy', 2, 2, 2, now(), now())"
            ),
            {"u": LEARNER},
        )
    return mcp_server


def test_list_learners_gives_ids_the_other_tools_accept(db_tools):
    result = run(db_tools.server.call_tool("list_learners", {}))
    learners = result.structured_content["result"]
    assert learners == [
        {"user_id": str(LEARNER), "attempts": 7, "correct": 3, "last_practice_at": learners[0]["last_practice_at"]}
    ]
    history = run(db_tools.server.call_tool("get_learning_history", {"user_id": str(LEARNER)}))
    assert history.structured_content["result"] == []


def test_a_wrong_user_id_explains_the_mistake(db_tools):
    with pytest.raises(ToolError, match="user_id must be a UUID"):
        run(db_tools.server.call_tool("get_weak_vocabulary", {"user_id": "x" * 36}))


def test_arguments_outside_the_schema_are_rejected_with_a_reason(db_tools):
    with pytest.raises(ToolError, match="learning"):
        run(db_tools.server.call_tool("list_lessons", {"learning": "klingon"}))
