import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from langapp.errors import InvalidRequest, NotFound

MAX_RESULT_CHARS = 3000


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[..., object]

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


@dataclass(frozen=True)
class ToolResult:
    content: str
    ok: bool


class Toolbox:
    def __init__(self, tools: Sequence[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict]:
        return [tool.schema() for tool in self._tools.values()]

    def call(self, name: str, raw_arguments: str) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(f"Error: there is no tool called {name!r}. Use one of: {', '.join(self.names)}.", False)
        try:
            arguments = json.loads(raw_arguments or "{}")
        except ValueError:
            return ToolResult("Error: the arguments are not valid JSON. Send a JSON object.", False)
        if not isinstance(arguments, dict):
            return ToolResult("Error: the arguments must be a JSON object.", False)
        allowed = set(tool.parameters.get("properties", {}))
        unknown = set(arguments) - allowed
        if unknown:
            return ToolResult(f"Error: unknown arguments {sorted(unknown)}. Allowed: {sorted(allowed)}.", False)
        try:
            value = tool.run(**arguments)
        except (InvalidRequest, NotFound, TypeError, ValueError) as exc:
            return ToolResult(f"Error: {exc}", False)
        text = json.dumps(value, ensure_ascii=False, default=str)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + " …(cut)"
        return ToolResult(text, True)
