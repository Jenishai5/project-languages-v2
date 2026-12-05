from collections.abc import Sequence
from dataclasses import dataclass, field

from langapp.services.agents.base import LearnerContext, clip, json_object
from langapp.services.agents.tools import Toolbox
from langapp.services.ports import ToolChatModel

AGENT = "coach"
ACTIVITIES = {"match": 1, "shuffle": 3, "pronounce": 3, "picture": 2}
MAX_PLAN_STEPS = 4
FINAL_NUDGE = (
    "You have used all your tool calls. Do not call any more tools. "
    "Write your final plan now, as JSON only, in the shape from the instructions."
)


@dataclass(frozen=True)
class PlanStep:
    activity: str
    lesson_id: int | None
    minutes: int
    reason: str


@dataclass(frozen=True)
class TraceStep:
    step: int
    tool: str
    arguments: str
    ok: bool
    result_preview: str


@dataclass(frozen=True)
class CoachPlan:
    summary: str
    steps: tuple[PlanStep, ...] = ()
    trace: tuple[TraceStep, ...] = ()
    rounds: int = 0
    finished: bool = True
    model: str | None = None
    tokens: int | None = field(default=None, compare=False)


def build_messages(context: LearnerContext, goal: str, minutes: int) -> list[dict]:
    activities = ", ".join(f"{name} (~{length} min)" for name, length in ACTIVITIES.items())
    system = (
        f"You are a study coach in a language app. The learner studies {context.learning_name}, "
        f"their native language is {context.native_name} and their level is {context.level}. "
        "Your job is to plan a short practice session. Use the tools to look at real data before you decide: "
        "first check the learner's weak words and recent activity, then pick lessons that fit. "
        "Never invent lesson ids or words; use only what the tools returned. "
        f"Activities you can plan: {activities}. Plan at most {MAX_PLAN_STEPS} steps, about {minutes} minutes in total. "
        "When you are done, reply with JSON only, without markdown, in exactly this shape: "
        '{"summary": "...", "steps": [{"activity": "match", "lesson_id": 1, "minutes": 1, "reason": "..."}]}. '
        f"Write summary and reasons in simple {context.native_name}, one short sentence each."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": goal},
    ]


def parse_plan(text: str) -> tuple[str, tuple[PlanStep, ...]]:
    data = json_object(text)
    if data is None:
        return clip(text, 600), ()
    steps = []
    for item in data.get("steps") or []:
        if not isinstance(item, dict) or item.get("activity") not in ACTIVITIES:
            continue
        lesson_id = item.get("lesson_id")
        minutes = item.get("minutes")
        steps.append(
            PlanStep(
                activity=item["activity"],
                lesson_id=lesson_id if isinstance(lesson_id, int) and not isinstance(lesson_id, bool) else None,
                minutes=minutes if isinstance(minutes, int) and 0 < minutes <= 15 else ACTIVITIES[item["activity"]],
                reason=clip(item.get("reason"), 200),
            )
        )
    return clip(data.get("summary"), 600), tuple(steps[:MAX_PLAN_STEPS])


class StudyCoach:
    name = AGENT

    def __init__(self, model: ToolChatModel, models: Sequence[str], max_rounds: int = 6, max_tokens: int = 1500) -> None:
        self._model = model
        self._models = tuple(models)
        self._max_rounds = max(1, max_rounds)
        self._max_tokens = max_tokens

    @property
    def primary_model(self) -> str:
        return self._models[0] if self._models else "unknown"

    def run(self, context: LearnerContext, goal: str, minutes: int, toolbox: Toolbox) -> CoachPlan:
        messages = build_messages(context, goal, minutes)
        trace: list[TraceStep] = []
        tokens = 0
        model = None
        user = str(context.user_id)

        for round_number in range(1, self._max_rounds + 1):
            reply = self._model.chat_with_tools(self._models, messages, toolbox.schemas(), user=user, max_tokens=self._max_tokens)
            tokens += reply.tokens or 0
            model = reply.model

            if not reply.tool_calls:
                summary, steps = parse_plan(reply.text)
                return CoachPlan(summary, steps, tuple(trace), round_number, True, model, tokens or None)

            messages.append({"role": "assistant", "content": reply.text or None, "tool_calls": reply.message["tool_calls"]})
            for call in reply.tool_calls:
                result = toolbox.call(call.name, call.arguments)
                trace.append(TraceStep(round_number, call.name, call.arguments, result.ok, result.content[:200]))
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result.content})

        messages.append({"role": "user", "content": FINAL_NUDGE})
        reply = self._model.chat_with_tools(
            self._models, messages, toolbox.schemas(), user=user, max_tokens=self._max_tokens, tool_choice="none"
        )
        tokens += reply.tokens or 0
        summary, steps = parse_plan(reply.text) if not reply.tool_calls else ("", ())
        return CoachPlan(summary, steps, tuple(trace), self._max_rounds + 1, False, reply.model or model, tokens or None)


def trace_view(trace: Sequence[TraceStep]) -> list[dict]:
    return [
        {"step": t.step, "tool": t.tool, "arguments": t.arguments, "ok": t.ok, "result_preview": t.result_preview} for t in trace
    ]


def tools_used(trace: Sequence[TraceStep]) -> list[str]:
    return list(dict.fromkeys(t.tool for t in trace))
