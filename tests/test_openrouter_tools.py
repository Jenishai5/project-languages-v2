import json

import httpx
import pytest
import respx

from langapp.domain import ToolCall, ToolReply
from langapp.integrations.openrouter import OpenRouterClient, OpenRouterError

BASE = "https://openrouter.test/api/v1"

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weak_vocabulary",
            "description": "Words the learner gets wrong most often.",
            "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": []},
        },
    }
]

MESSAGES = [{"role": "user", "content": "Plan my practice."}]


def make_client() -> OpenRouterClient:
    return OpenRouterClient(api_key="sk-test", base_url=BASE, sleep=lambda _: None)


@respx.mock
def test_sends_tools_and_returns_final_text():
    route = respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "some/model",
                "choices": [{"message": {"role": "assistant", "content": "Practise Match first."}}],
                "usage": {"total_tokens": 42},
            },
        )
    )

    reply = make_client().chat_with_tools(["some/model"], MESSAGES, TOOLS, user="u1")

    body = json.loads(route.calls.last.request.content)
    assert body["tools"] == TOOLS
    assert body["messages"] == MESSAGES
    assert body["model"] == "some/model"
    assert isinstance(reply, ToolReply)
    assert reply.text == "Practise Match first."
    assert reply.tool_calls == []
    assert reply.model == "some/model"
    assert reply.tokens == 42


@respx.mock
def test_returns_tool_calls_with_raw_arguments():
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "get_weak_vocabulary", "arguments": '{"limit": 5}'},
            }
        ],
    }
    respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, json={"model": "some/model", "choices": [{"message": message}]})
    )

    reply = make_client().chat_with_tools(["some/model"], MESSAGES, TOOLS)

    assert reply.text == ""
    assert reply.tool_calls == [ToolCall(id="call_1", name="get_weak_vocabulary", arguments='{"limit": 5}')]
    assert reply.message == message


@respx.mock
def test_tool_choice_is_sent_only_when_asked():
    route = respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, json={"model": "m", "choices": [{"message": {"role": "assistant", "content": "ok"}}]})
    )

    make_client().chat_with_tools(["m"], MESSAGES, TOOLS)
    assert "tool_choice" not in json.loads(route.calls.last.request.content)

    make_client().chat_with_tools(["m"], MESSAGES, TOOLS, tool_choice="none")
    assert json.loads(route.calls.last.request.content)["tool_choice"] == "none"


@respx.mock
def test_unexpected_shape_raises():
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(200, json={"choices": []}))

    with pytest.raises(OpenRouterError):
        make_client().chat_with_tools(["some/model"], MESSAGES, TOOLS)
