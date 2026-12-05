from langapp.repositories.lessons import LessonRepository
from langapp.repositories.outcomes import LearningOutcomeRepository
from langapp.services.agents.base import LearnerContext
from langapp.services.agents.tools import Tool, Toolbox
from langapp.services.learner import LearnerService
from langapp.services.lessons import word_cards


def _limit(value: object, default: int, highest: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return min(max(value, 1), highest)


class LearnerTools:
    def __init__(
        self,
        context: LearnerContext,
        lessons: LessonRepository,
        learner: LearnerService,
        outcomes: LearningOutcomeRepository,
    ) -> None:
        self._context = context
        self._lessons = lessons
        self._learner = learner
        self._outcomes = outcomes
        self._lesson_titles: dict[int, str] | None = None

    def lesson_titles(self) -> dict[int, str]:
        if self._lesson_titles is None:
            rows = self._lessons.list_lessons(self._context.learning, self._context.native)
            self._lesson_titles = {row["id"]: row["title"] for row in rows if row["word_count"]}
        return self._lesson_titles

    def list_lessons(self) -> list[dict]:
        return [{"lesson_id": id_, "title": title} for id_, title in self.lesson_titles().items()]

    def get_lesson_words(self, lesson_id: int) -> list[dict]:
        if lesson_id not in self.lesson_titles():
            raise ValueError(f"lesson {lesson_id} does not exist. Call list_lessons to see the real ids.")
        cards = word_cards(self._lessons.lesson_concepts(lesson_id), self._context.learning, self._context.native)
        return [{"word": card["word"], "translation": card["translation"]} for card in cards]

    def get_weak_words(self, limit: int = 5) -> list[dict]:
        words = self._learner.weak_words(
            self._context.user_id, self._context.learning, self._context.native, limit=_limit(limit, 5, 10)
        )
        return [
            {"word": w["word"], "translation": w["translation"], "attempts": w["attempts"], "correct": w["correct"]}
            for w in words
        ]

    def get_recent_activity(self, limit: int = 10) -> list[dict]:
        rows = self._outcomes.recent_for_user(self._context.user_id, limit=_limit(limit, 10, 30))
        return [
            {"agent": row.agent, "kind": row.kind, "detail": row.detail, "when": row.created_at.date().isoformat()}
            for row in rows
        ]

    def toolbox(self) -> Toolbox:
        no_arguments = {"type": "object", "properties": {}, "required": []}
        return Toolbox(
            [
                Tool(
                    "list_lessons",
                    "List the vocabulary topics (lessons) the learner can study, with their ids and titles.",
                    no_arguments,
                    self.list_lessons,
                ),
                Tool(
                    "get_lesson_words",
                    "Return the words of one lesson with their translations. Use a lesson_id from list_lessons.",
                    {
                        "type": "object",
                        "properties": {"lesson_id": {"type": "integer", "description": "Id from list_lessons."}},
                        "required": ["lesson_id"],
                    },
                    self.get_lesson_words,
                ),
                Tool(
                    "get_weak_words",
                    "Return the words this learner gets wrong most often, with attempts and correct answers. "
                    "An empty list means there is no practice history yet.",
                    {
                        "type": "object",
                        "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}},
                        "required": [],
                    },
                    self.get_weak_words,
                ),
                Tool(
                    "get_recent_activity",
                    "Return what the learner did recently with the AI teachers: mistakes, words used, notes.",
                    {
                        "type": "object",
                        "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 30}},
                        "required": [],
                    },
                    self.get_recent_activity,
                ),
            ]
        )
