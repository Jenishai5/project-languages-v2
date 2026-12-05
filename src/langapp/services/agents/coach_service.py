import uuid

from langapp.repositories.lessons import LessonRepository
from langapp.repositories.outcomes import LearningOutcomeRepository
from langapp.services.agents.coach import AGENT, CoachPlan, StudyCoach, tools_used, trace_view
from langapp.services.agents.coach_tools import LearnerTools
from langapp.services.agents.orchestrator import AgentOrchestrator
from langapp.services.learner import LearnerService

DEFAULT_GOAL = "Plan my next practice session."


class CoachService:
    def __init__(
        self,
        orchestrator: AgentOrchestrator,
        agent: StudyCoach | None,
        lessons: LessonRepository,
        learner: LearnerService,
        outcomes: LearningOutcomeRepository,
    ) -> None:
        self._orchestrator = orchestrator
        self._agent = agent
        self._lessons = lessons
        self._learner = learner
        self._outcomes = outcomes

    def plan(self, user_id: uuid.UUID, learning: str, native: str, goal: str | None, minutes: int) -> dict:
        context = self._orchestrator.learner(user_id, learning, native)
        tools = LearnerTools(context, self._lessons, self._learner, self._outcomes)
        goal_text = (goal or "").strip() or DEFAULT_GOAL
        answer = self._orchestrator.ask(
            context,
            AGENT,
            self._agent,
            None,
            lambda agent: agent.run(context, goal_text, minutes, tools.toolbox()),
            lambda plan: bool(plan.summary or plan.steps),
        )
        plan = answer.value if isinstance(answer.value, CoachPlan) else None
        steps = self._real_steps(plan, tools.lesson_titles()) if plan else []
        if plan is not None:
            detail = {"goal": goal_text[:200], "steps": steps, "tools": tools_used(plan.trace), "rounds": plan.rounds}
            self._outcomes.add(user_id, agent=AGENT, kind="plan", model=plan.model, detail=detail)
        return {
            "available": plan is not None,
            "summary": plan.summary if plan else None,
            "steps": steps,
            "trace": trace_view(plan.trace) if plan else [],
            "rounds": plan.rounds if plan else 0,
            "finished": plan.finished if plan else False,
            "model": plan.model if plan else None,
            "message": answer.message,
            "remaining_today": self._orchestrator.remaining_today(user_id),
        }

    @staticmethod
    def _real_steps(plan: CoachPlan, titles: dict[int, str]) -> list[dict]:
        steps = []
        for step in plan.steps:
            lesson_id = step.lesson_id if step.lesson_id in titles else None
            steps.append(
                {
                    "activity": step.activity,
                    "lesson_id": lesson_id,
                    "lesson_title": titles.get(lesson_id) if lesson_id is not None else None,
                    "minutes": step.minutes,
                    "reason": step.reason,
                }
            )
        return steps
