"""Model adapters for the four input types beyond chat and completions."""

from collections.abc import Mapping

from dify_plugin.entities.model import AIModelEntity, PriceType
from dify_plugin.errors.model import CredentialsValidateFailedError

from models.metering import FIELDS, log_cost, rate_for
from models.rerank import rerank
from models.speech2text import speech2text
from models.text_embedding import text_embedding
from models.tts import tts


class _PricedModel:
    def validate_credentials(self, model: str, credentials: dict) -> None:
        kind = self.model_type.value
        try:
            rate_for(kind, credentials)
        except ValueError as exc:
            raise CredentialsValidateFailedError(str(exc)) from exc
        # A credential probe is not an application request. Suppress its local cost event.
        probe = dict(credentials)
        if kind != "text-embedding":
            for field in FIELDS[kind]:
                probe.pop(field, None)
        return super().validate_credentials(model, probe)

    def get_customizable_model_schema(self, model: str, credentials: Mapping) -> AIModelEntity:
        entity = super().get_customizable_model_schema(model, credentials)
        rate = rate_for(self.model_type.value, credentials or {})
        if rate is not None:
            entity.pricing = rate.price
        return entity


class PricedEmbeddingModel(_PricedModel, text_embedding.OpenAITextEmbeddingModel):
    def _embed_in_batches(self, model, credentials, *args, **kwargs):
        rate = rate_for(self.model_type.value, credentials)
        result = super()._embed_in_batches(model, credentials, *args, **kwargs)
        if rate is not None:
            # Both multimodal wire formats and ordinary embedding calls converge here.
            usage = result.usage
            price = self.get_price(model, credentials, PriceType.INPUT, usage.tokens)
            usage.unit_price = price.unit_price
            usage.price_unit = price.unit
            usage.currency = price.currency
            usage.total_price = price.total_amount
        return result


class PricedRerankModel(_PricedModel, rerank.OpenAIRerankModel):
    """The two response readers record usage before the SDK discards it."""


class PricedSpeech2TextModel(_PricedModel, speech2text.OpenAISpeech2TextModel):
    """The transcription reader records usage before returning the text."""


class PricedTTSModel(_PricedModel, tts.OpenAIText2SpeechModel):
    def _invoke(self, model, tenant_id, credentials, content_text, voice, user=None):
        rate = rate_for(self.model_type.value, credentials)
        produced_audio = False
        for chunk in super()._invoke(model, tenant_id, credentials, content_text, voice, user):
            produced_audio = produced_audio or bool(chunk)
            yield chunk
        # No settlement on a cancelled, failed or empty stream. Count the unsplit input once.
        if rate is not None and produced_audio:
            log_cost("tts", rate, len(content_text))
