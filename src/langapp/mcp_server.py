from collections.abc import Callable
from functools import wraps
from typing import Annotated, Literal, ParamSpec, TypedDict, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from langapp.config import get_settings
from langapp.db.session import make_engine, make_session_factory
from langapp.errors import AppError
from langapp.services.insights import Insights

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

LangCode = Literal["eng", "spa", "rus", "cat"]
Learning = Annotated[LangCode, Field(description="Language the learner studies: eng, spa, rus or cat.")]
Native = Annotated[LangCode, Field(description="Learner's native language, used for translations. Must differ from learning.")]
UserId = Annotated[
    str,
    Field(
        description="The learner's id, a UUID like 3f2b1c9e-…. Get real ids from list_learners; never invent one.",
        min_length=36,
        max_length=36,
    ),
]

server = MCPServer(
    "turtletalk-dev",
    instructions=(
        "Read-only view of the TurtleTalk language-learning database, for developers. Nothing can be changed.\n"
        "Language codes are eng (English), spa (Spanish), rus (Russian) and cat (Catalan).\n"
        "Typical flow: list_learners to get a user_id → get_weak_vocabulary and get_learning_history for that learner; "
        "list_lessons to get lesson ids → get_lesson_words. get_ai_usage shows AI cost and failures for the whole app.\n"
        "Learners are identified only by UUID; there are no names or e-mails in this data."
    ),
)


class Lesson(TypedDict):
    id: int
    slug: str
    title: str
    position: int
    word_count: int
    sentence_count: int


class LessonWord(TypedDict):
    concept_id: int
    slug: str
    word: str
    translation: str
    emoji: str | None
    image_url: str | None


class Learner(TypedDict):
    user_id: str
    attempts: int
    correct: int
    last_practice_at: str


class WeakWord(TypedDict):
    concept_id: int
    slug: str
    word: str
    translation: str
    emoji: str | None
    attempts: int
    correct: int


class Outcome(TypedDict):
    agent: str
    kind: str
    concept_id: int | None
    detail: dict
    model: str | None
    created_at: str


class UsageRow(TypedDict):
    day: str
    agent: str
    model: str
    calls: int
    failures: int
    tokens: int
    learners: int


_insights: Insights | None = None
P = ParamSpec("P")
R = TypeVar("R")


def insights() -> Insights:
    global _insights
    if _insights is None:
        _insights = Insights(make_session_factory(make_engine(get_settings().database_url)))
    return _insights


def clear_errors(tool: Callable[P, R]) -> Callable[P, R]:
    @wraps(tool)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return tool(*args, **kwargs)
        except AppError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


@server.tool(annotations=READ_ONLY)
@clear_errors
def list_learners(
    limit: Annotated[int, Field(ge=1, le=100, description="How many learners to return, newest practice first.")] = 20,
) -> list[Learner]:
    """List learners who have practised, newest first, with their total attempts and correct answers.
    Use this to find a real user_id for the learner tools."""
    return insights().learners(limit)


@server.tool(annotations=READ_ONLY)
@clear_errors
def list_lessons(learning: Learning = "eng", native: Native = "spa") -> list[Lesson]:
    """List the vocabulary topics (lessons) for a language pair, in learning order.
    word_count is how many words have both languages; lessons with 0 words cannot be studied."""
    return insights().lessons(learning, native)


@server.tool(annotations=READ_ONLY)
@clear_errors
def get_lesson_words(
    lesson_id: Annotated[int, Field(ge=1, description="A lesson id from list_lessons.")],
    learning: Learning = "eng",
    native: Native = "spa",
) -> list[LessonWord]:
    """Return the words of one lesson with their translation and emoji. An unknown lesson id returns an empty list."""
    return insights().lesson_words(lesson_id, learning, native)


@server.tool(annotations=READ_ONLY)
@clear_errors
def get_weak_vocabulary(
    user_id: UserId,
    learning: Learning = "eng",
    native: Native = "spa",
    limit: Annotated[int, Field(ge=1, le=20, description="How many words to return.")] = 5,
) -> list[WeakWord]:
    """Return the words this learner gets wrong most often, hardest first (lowest share of correct answers).
    Only words with at least one wrong answer are listed; an empty list means no mistakes recorded yet."""
    return insights().weak_words(user_id, learning, native, limit)


@server.tool(annotations=READ_ONLY)
@clear_errors
def get_learning_history(
    user_id: UserId,
    limit: Annotated[int, Field(ge=1, le=100, description="How many outcomes to return, newest first.")] = 20,
) -> list[Outcome]:
    """Return what the AI teachers saved about this learner, newest first: grammar mistakes, words used in
    conversations, culture notes, study plans and pronunciation scores. Chat text is never stored."""
    return insights().recent_outcomes(user_id, limit)


@server.tool(annotations=READ_ONLY)
@clear_errors
def get_ai_usage(
    days: Annotated[int, Field(ge=1, le=90, description="How many days back to look, today included.")] = 7,
) -> list[UsageRow]:
    """Return AI calls for the whole app, one row per day, agent and model: calls, failures, tokens and how many
    different learners. Use it to spot failing models or cost spikes."""
    return insights().ai_usage(days)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
