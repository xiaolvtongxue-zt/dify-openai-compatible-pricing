"""OpenAI-compatible LLM with per-model prices and native Dify usage accounting."""

from collections.abc import Mapping

from dify_plugin.entities.model import AIModelEntity
from dify_plugin.errors.model import CredentialsValidateFailedError

from models.llm import llm as upstream
from models.pricing import rates, schema_credentials


class PricedLargeLanguageModel(upstream.OpenAILargeLanguageModel):
    def validate_credentials(self, model: str, credentials: dict) -> None:
        try:
            rates(credentials)
        except ValueError as exc:
            raise CredentialsValidateFailedError(str(exc)) from exc
        return super().validate_credentials(model, credentials)

    def get_customizable_model_schema(self, model: str, credentials: Mapping) -> AIModelEntity:
        return super().get_customizable_model_schema(model, schema_credentials(credentials))

    def _handle_responses_stream_response(self, model, credentials, response, prompt_messages, tools=None):
        # 0.0.89 estimates token counts even when a Responses terminal event reports usage.
        # Keep the official parser and replace only the final estimate if both counts exist.
        actual = None

        def observe():
            nonlocal actual
            for event in response:
                if getattr(event, "type", "") in {"response.completed", "response.incomplete"}:
                    usage = getattr(getattr(event, "response", None), "usage", None)
                    pair = (getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None))
                    if all(type(value) is int and value >= 0 for value in pair):
                        actual = pair
                yield event

        stream = super()._handle_responses_stream_response(
            model, credentials, observe(), prompt_messages, tools
        )
        for chunk in stream:
            reported = chunk.delta.usage
            if (
                actual is not None
                and reported is not None
                and actual != (reported.prompt_tokens, reported.completion_tokens)
            ):
                chunk.delta.usage = self._calc_response_usage(model, credentials, *actual)
            yield chunk
