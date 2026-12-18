"""OpenAI-compatible LLM with per-model prices and native Dify usage accounting."""

from collections.abc import Mapping

from dify_plugin.entities.model import AIModelEntity
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError

from models.llm import llm as upstream
from models.pricing import rates, schema_credentials


def _check_completion(response, event="response.completed"):
    """Allow gateways to omit status, but never override an explicit error with a success."""
    status = getattr(response, "status", None)
    if event == "response.incomplete" or status == "incomplete":
        reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
        detail = f" ({reason})" if reason in ("max_output_tokens", "content_filter") else ""
        raise InvokeError(f"Responses API returned incomplete output{detail}.")
    if (
        event != "response.completed"
        or response is None
        or status not in (None, "completed")
        or getattr(response, "error", None) is not None
    ):
        raise InvokeError("Responses API did not complete successfully.")


def _prefix_lines(stream, held):
    """Scan complete lines once. An explicit opening tag can stream immediately."""
    prefix = ""
    line = []
    for chunk in stream:
        held.append(chunk)
        text = chunk.delta.message.content
        if not isinstance(text, str) or not text:
            continue
        if len(prefix) < len("<think>"):
            prefix = (prefix + text).lstrip()[:len("<think>")]
            if prefix == "<think>":
                return
        for index, part in enumerate(text.split("\n")):
            if index:
                yield "".join(line).removesuffix("\r")
                line.clear()
            line.append(part)
    if line:
        yield "".join(line)


class PricedLargeLanguageModel(upstream.OpenAILargeLanguageModel):
    def validate_credentials(self, model: str, credentials: dict) -> None:
        try:
            rates(credentials)
        except ValueError as exc:
            raise CredentialsValidateFailedError(str(exc)) from exc
        return super().validate_credentials(model, credentials)

    def get_customizable_model_schema(self, model: str, credentials: Mapping) -> AIModelEntity:
        return super().get_customizable_model_schema(model, schema_credentials(credentials))

    @classmethod
    def _restore_prefilled_think_stream(cls, stream):
        # A thinking-capable model may answer directly. Only restore an omitted
        # opening tag for a standalone closing delimiter outside Markdown fences.
        stream = iter(stream)
        held = []
        fence = None
        for line in _prefix_lines(stream, held):
            marker = cls._FENCE_PATTERN.match(line)
            if marker:
                run = marker.group(1)
                if fence is None:
                    fence = run
                elif run.startswith(fence):
                    fence = None
            elif fence is None:
                if "<think>" in line:
                    break
                if cls._PREFILLED_THINK_END.fullmatch(line):
                    for chunk in held:
                        message = chunk.delta.message
                        if isinstance(message.content, str) and message.content.strip():
                            message.content = "<think>\n" + message.content
                            break
                    break
        yield from held
        held.clear()
        yield from stream

    def _handle_responses_response(self, model, credentials, response, prompt_messages, tools=None):
        _check_completion(response)
        return super()._handle_responses_response(model, credentials, response, prompt_messages, tools)

    def _handle_responses_stream_response(self, model, credentials, response, prompt_messages, tools=None):
        # The upstream parser treats normal iterator exhaustion as success. Only let
        # it reach its final usage/stop chunk after the endpoint confirms completion.
        actual = None

        def observe():
            nonlocal actual
            for event in response:
                kind = getattr(event, "type", "")
                if kind in (
                    "response.completed", "response.incomplete", "response.failed",
                    "response.cancelled", "response.canceled", "response.error", "error",
                ):
                    terminal = getattr(event, "response", None)
                    _check_completion(terminal, kind)
                    usage = getattr(terminal, "usage", None)
                    pair = (getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None))
                    if all(type(value) is int and value >= 0 for value in pair):
                        actual = pair
                    return
                yield event
            raise InvokeError("Responses API stream ended without response.completed.")

        stream = super()._handle_responses_stream_response(
            model, credentials, observe(), prompt_messages, tools
        )
        # Dify may execute a tool as soon as its chunk arrives. Hold the first
        # tool and subsequent chunks in order until the validated final chunk.
        pending = []
        try:
            for chunk in stream:
                if chunk.delta.finish_reason is None:
                    if pending or chunk.delta.message.tool_calls:
                        pending.append(chunk)
                    else:
                        yield chunk
                    continue
                if actual is not None:
                    chunk.delta.usage = self._calc_response_usage(model, credentials, *actual)
                yield from pending
                yield chunk
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
