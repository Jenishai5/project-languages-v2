import json
import uuid

from langapp.domain import ToolCall, ToolReply
from langapp.services.agents.base import LearnerContext
from langapp.services.agents.coach import StudyCoach, parse_plan
from langapp.services.agents.tools import Tool, Toolbox

CONTEXT = LearnerContext(user_id=uuid.UUID(int=1), learning="eng", native="spa", level="A2")


def call(id_: str, name: str, arguments: str = "{}") -> ToolCall:
    return ToolCall(id=id_, name=name, arguments=arguments)


def tool_reply(*calls: ToolCall, tokens: int = 10) -> ToolReply:
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls],
    }
    return ToolReply(text="", tool_calls=list(calls), message=message, model="fake/model", tokens=tokens)


def text_reply(text: str, tokens: int = 10) -> ToolReply:
    return ToolReply(text=text, tool_calls=[], message={"role": "assistant", "content": text}, model="fake/model", tokens=tokens)


PLAN = json.dumps(
    {
        "summary": "Repasa las palabras difíciles.",
        "steps": [
            {"activity": "match", "lesson_id": 1, "minutes": 1, "reason": "doctor es difícil"},
            {"activity": "dance", "lesson_id": 1, "minutes": 5, "reason": "not a real activity"},
        ],
    }
)


class ScriptedModel:
    def __init__(self, replies: list[ToolReply]) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []

    def chat_with_tools(self, models, messages, tools, user=None, max_tokens=800, tool_choice=None):
        self.requests.append({"messages": [dict(m) for m in messages], "tools": tools, "tool_choice": tool_choice})
        return self.replies.pop(0)


def make_toolbox(seen: list) -> Toolbox:
    def weak_words(limit: int = 5):
        seen.append(("get_weak_words", limit))
        return [{"word": "doctor", "translation": "médico", "attempts": 4, "correct": 1}]

    def lesson_words(lesson_id: int):
        seen.append(("get_lesson_words", lesson_id))
        if lesson_id != 1:
            raise ValueError(f"lesson {lesson_id} does not exist")
        return [{"word": "doctor", "translation": "médico"}]

    return Toolbox(
        [
            Tool("get_weak_words", "weak words", {"type": "object", "properties": {"limit": {"type": "integer"}}}, weak_words),
            Tool(
                "get_lesson_words",
                "lesson words",
                {"type": "object", "properties": {"lesson_id": {"type": "integer"}}, "required": ["lesson_id"]},
                lesson_words,
            ),
        ]
    )


def test_loop_runs_tools_until_the_model_answers():
    seen: list = []
    model = ScriptedModel(
        [
            tool_reply(call("c1", "get_weak_words", '{"limit": 3}')),
            tool_reply(call("c2", "get_lesson_words", '{"lesson_id": 1}')),
            text_reply(PLAN),
        ]
    )

    plan = StudyCoach(model, ["fake/model"]).run(CONTEXT, "Plan my practice", 10, make_toolbox(seen))

    assert seen == [("get_weak_words", 3), ("get_lesson_words", 1)]
    assert plan.finished is True
    assert plan.rounds == 3
    assert plan.tokens == 30
    assert plan.summary == "Repasa las palabras difíciles."
    assert [s.activity for s in plan.steps] == ["match"]
    assert [t.tool for t in plan.trace] == ["get_weak_words", "get_lesson_words"]
    assert all(t.ok for t in plan.trace)


def test_every_round_sends_the_whole_history_with_matching_tool_call_ids():
    model = ScriptedModel([tool_reply(call("c1", "get_weak_words")), text_reply(PLAN)])

    StudyCoach(model, ["fake/model"]).run(CONTEXT, "Plan my practice", 10, make_toolbox([]))

    second = model.requests[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool"]
    assert second[2]["tool_calls"][0]["id"] == "c1"
    assert second[3]["tool_call_id"] == "c1"
    assert "doctor" in second[3]["content"]
    assert model.requests[0]["tools"][0]["function"]["name"] == "get_weak_words"


def test_several_tool_calls_in_one_round_each_get_their_own_result():
    model = ScriptedModel(
        [tool_reply(call("a", "get_weak_words"), call("b", "get_lesson_words", '{"lesson_id": 1}')), text_reply(PLAN)]
    )

    StudyCoach(model, ["fake/model"]).run(CONTEXT, "Plan", 10, make_toolbox([]))

    tool_messages = [m for m in model.requests[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["a", "b"]


def test_tool_errors_are_sent_back_so_the_model_can_fix_them():
    model = ScriptedModel(
        [
            tool_reply(call("c1", "get_lesson_words", '{"lesson_id": 99}')),
            tool_reply(call("c2", "delete_everything")),
            tool_reply(call("c3", "get_weak_words", "{not json")),
            tool_reply(call("c4", "get_weak_words", '{"user_id": "someone-else"}')),
            text_reply(PLAN),
        ]
    )

    plan = StudyCoach(model, ["fake/model"]).run(CONTEXT, "Plan", 10, make_toolbox([]))

    assert plan.finished is True
    assert [t.ok for t in plan.trace] == [False, False, False, False]
    results = [m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"]
    assert "lesson 99 does not exist" in results[0]
    assert "no tool called 'delete_everything'" in results[1]
    assert "not valid JSON" in results[2]
    assert "unknown arguments ['user_id']" in results[3]


def test_the_loop_stops_after_max_rounds_and_forces_an_answer():
    model = ScriptedModel([tool_reply(call(f"c{i}", "get_weak_words")) for i in range(3)] + [text_reply(PLAN)])

    plan = StudyCoach(model, ["fake/model"], max_rounds=3).run(CONTEXT, "Plan", 10, make_toolbox([]))

    assert plan.finished is False
    assert plan.rounds == 4
    assert len(model.requests) == 4
    assert model.requests[-1]["tools"] == model.requests[0]["tools"]
    assert model.requests[-1]["tool_choice"] == "none"
    assert all(request["tool_choice"] is None for request in model.requests[:-1])
    assert "Do not call any more tools" in model.requests[-1]["messages"][-1]["content"]
    assert plan.summary == "Repasa las palabras difíciles."


def test_plan_without_json_keeps_the_text():
    summary, steps = parse_plan("Just practise Match today.")
    assert summary == "Just practise Match today."
    assert steps == ()


def test_plan_fills_in_default_minutes_and_drops_fake_lesson_ids():
    summary, steps = parse_plan('{"summary": "ok", "steps": [{"activity": "shuffle", "lesson_id": "one", "minutes": 99}]}')
    assert steps[0].lesson_id is None
    assert steps[0].minutes == 3


def test_long_tool_results_are_cut():
    toolbox = Toolbox([Tool("big", "big", {"type": "object", "properties": {}}, lambda: "x" * 10_000)])
    result = toolbox.call("big", "{}")
    assert result.ok
    assert len(result.content) < 3100
    assert result.content.endswith("(cut)")


class FakeOrchestrator:
    def learner(self, user_id, learning, native):
        return LearnerContext(user_id=user_id, learning=learning, native=native)

    def ask(self, context, name, agent, key, call, usable):
        from langapp.services.agents.orchestrator import Answer

        return Answer(value=call(agent))

    def remaining_today(self, user_id):
        return 29


class FakeLessons:
    def list_lessons(self, learning, native):
        return [{"id": 1, "title": "People", "word_count": 5}, {"id": 2, "title": "Empty", "word_count": 0}]


class FakeOutcomes:
    def __init__(self):
        self.saved = []

    def add(self, user_id, agent, kind, detail, model=None, concept_id=None):
        self.saved.append((agent, kind, detail))


class PlanningAgent:
    primary_model = "fake/model"

    def run(self, context, goal, minutes, toolbox):
        from langapp.services.agents.coach import CoachPlan, PlanStep, TraceStep

        self.goal = goal
        self.tool_names = toolbox.names
        steps = (PlanStep("match", 1, 1, "real"), PlanStep("shuffle", 42, 3, "invented"), PlanStep("picture", 2, 2, "empty"))
        return CoachPlan("Plan", steps, (TraceStep(1, "list_lessons", "{}", True, "[]"),), 2, True, "fake/model", 50)


def test_service_removes_lesson_ids_the_model_invented_and_saves_the_plan():
    from langapp.services.agents.coach_service import CoachService

    outcomes = FakeOutcomes()
    agent = PlanningAgent()
    service = CoachService(FakeOrchestrator(), agent, FakeLessons(), learner=None, outcomes=outcomes)

    view = service.plan(uuid.UUID(int=7), "eng", "spa", "  ", 10)

    assert agent.goal == "Plan my next practice session."
    assert agent.tool_names == ["list_lessons", "get_lesson_words", "get_weak_words", "get_recent_activity"]
    assert [(s["lesson_id"], s["lesson_title"]) for s in view["steps"]] == [(1, "People"), (None, None), (None, None)]
    assert view["available"] is True
    assert view["trace"][0]["tool"] == "list_lessons"
    assert outcomes.saved[0][0:2] == ("coach", "plan")
    assert outcomes.saved[0][2]["tools"] == ["list_lessons"]
