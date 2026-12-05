import base64
import logging
import time
from collections.abc import Callable, Sequence

import httpx

from langapp.domain import ChatReply, GeneratedImage, ToolCall, ToolReply
from langapp.errors import ExternalSourceError, UpstreamRateLimited

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {500, 502, 503, 524, 529}


class OpenRouterError(ExternalSourceError):
    pass


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_seconds: float = 120.0,
        app_title: str = "TurtleTalk",
        max_retries: int = 1,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            transport=transport,
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-Title": app_title,
            },
        )
        self._max_retries = max_retries
        self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def chat(self, model: str, messages: list[dict], user: str | None = None) -> ChatReply:
        body: dict = {"model": model, "messages": messages}
        if user:
            body["user"] = user
        payload = self._post("/chat/completions", body)
        try:
            text = payload["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise OpenRouterError("The AI model sent an answer in an unexpected format.") from exc
        if not text.strip():
            raise OpenRouterError("The AI model sent an empty answer.")
        return ChatReply(text=text, model=payload.get("model", model))

    def chat_json(
        self, models: Sequence[str], messages: list[dict], user: str | None = None, max_tokens: int = 400
    ) -> ChatReply:
        names = [name for name in models if name]
        if not names:
            raise OpenRouterError("No AI model is configured.")
        body: dict = {"model": names[0], "messages": messages, "max_tokens": max_tokens, "temperature": 0.2}
        if len(names) > 1:
            body["models"] = names
        if user:
            body["user"] = user
        payload = self._post("/chat/completions", body)
        model = payload.get("model", names[0])
        try:
            choice = payload["choices"][0]
            text = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("OpenRouter %s sent an unexpected reply shape", model)
            raise OpenRouterError("The AI model sent an answer in an unexpected format.") from exc
        if not text.strip():
            finish = choice.get("finish_reason")
            logger.warning("OpenRouter %s sent an empty answer (finish_reason=%s)", model, finish)
            if finish == "length":
                raise OpenRouterError(f"The AI model {model} used up its token budget before answering.")
            raise OpenRouterError(f"The AI model {model} sent an empty answer.")
        usage = payload.get("usage") or {}
        tokens = usage.get("total_tokens") if isinstance(usage.get("total_tokens"), int) else None
        return ChatReply(text=text, model=model, tokens=tokens)

    def chat_with_tools(
        self,
        models: Sequence[str],
        messages: list[dict],
        tools: list[dict],
        user: str | None = None,
        max_tokens: int = 800,
        tool_choice: str | None = None,
    ) -> ToolReply:
        names = [name for name in models if name]
        if not names:
            raise OpenRouterError("No AI model is configured.")
        body: dict = {"model": names[0], "messages": messages, "max_tokens": max_tokens, "temperature": 0.2}
        if tools:
            body["tools"] = tools
            body["provider"] = {"require_parameters": True}
            if tool_choice:
                body["tool_choice"] = tool_choice
        if len(names) > 1:
            body["models"] = names
        if user:
            body["user"] = user
        payload = self._post("/chat/completions", body)
        model = payload.get("model", names[0])
        try:
            message = payload["choices"][0]["message"]
            calls = [
                ToolCall(id=item["id"], name=item["function"]["name"], arguments=item["function"].get("arguments") or "{}")
                for item in message.get("tool_calls") or []
            ]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("OpenRouter %s sent an unexpected tool reply shape", model)
            raise OpenRouterError("The AI model sent an answer in an unexpected format.") from exc
        usage = payload.get("usage") or {}
        tokens = usage.get("total_tokens") if isinstance(usage.get("total_tokens"), int) else None
        return ToolReply(text=message.get("content") or "", tool_calls=calls, message=message, model=model, tokens=tokens)

    def generate_image(self, model: str, prompt: str, user: str | None = None) -> GeneratedImage:
        body: dict = {"model": model, "prompt": prompt, "aspect_ratio": "1:1", "n": 1}
        if user:
            body["user"] = user
        payload = self._post("/images", body)
        try:
            first = payload["data"][0]
            data = base64.b64decode(first["b64_json"], validate=True)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise OpenRouterError("The image model sent no image.") from exc
        return GeneratedImage(data=data, media_type=first.get("media_type") or "image/png", model=model)

    def _post(self, path: str, body: dict) -> dict:
        attempt = 0
        while True:
            try:
                response = self._http.post(path, json=body)
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    self._sleep(2.0 * attempt)
                    continue
                raise OpenRouterError("Could not reach OpenRouter.") from exc

            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise OpenRouterError("OpenRouter sent a reply that is not JSON.") from exc
            if response.status_code == 429:
                logger.warning("OpenRouter %s answered 429: %s", path, response.text[:300])
                raise UpstreamRateLimited("The free AI models are busy or today's free limit is used up. Try again later.")
            if response.status_code in RETRYABLE_STATUS and attempt < self._max_retries:
                attempt += 1
                self._sleep(2.0 * attempt)
                continue
            logger.warning("OpenRouter %s failed with %s: %s", path, response.status_code, response.text[:300])
            raise OpenRouterError(f"OpenRouter request failed ({response.status_code}).")
