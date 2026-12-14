"""Per-model rates and local metering for SDK results without usage fields."""

import json
import logging
import struct
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext

from dify_plugin.config.logger_format import plugin_logger_handler
from dify_plugin.entities.model import PriceConfig

from models.pricing import CURRENCY, UNIT, optional_rate, rates

EMBED = "embedding_price_per_1m"
RERANK = "rerank_price_per_1m"
REQUEST = "rerank_request_price_per_1m"
MINUTE = "speech_price_per_minute"
SPEECH = ("speech_input_price_per_1m", "speech_output_price_per_1m")
TTS = "tts_price_per_1m_chars"
FIELDS = {
    "text-embedding": (EMBED,),
    "rerank": (RERANK, REQUEST),
    "speech2text": (MINUTE, *SPEECH),
    "tts": (TTS,),
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
logger.addHandler(plugin_logger_handler)
logger.propagate = False


@dataclass(frozen=True)
class Rate:
    basis: str
    price: PriceConfig


def rate_for(kind: str, credentials: Mapping) -> Rate | None:
    field = FIELDS[kind][0]
    value = optional_rate(credentials.get(field))
    output = None
    basis = {TTS: "characters", MINUTE: "minutes"}.get(field, "tokens")
    if kind == "rerank":
        request = optional_rate(credentials.get(REQUEST))
        if request is not None:
            if value is not None:
                raise ValueError("Choose either token or request pricing for reranking.")
            value, basis = request, "requests"
    elif kind == "speech2text":
        pair = rates(credentials, SPEECH)
        if pair is not None:
            if value is not None:
                raise ValueError("Choose either audio minutes or token pricing for transcription.")
            value, output = map(Decimal, pair)
            basis = "tokens"
    if value is None:
        return None
    unit = Decimal(1) if basis == "minutes" else Decimal(UNIT)
    return Rate(basis, PriceConfig(input=value, output=output, unit=unit, currency=CURRENCY))


def _count(usage: Mapping, *keys: str) -> int | None:
    for key in keys:
        value = usage.get(key)
        if type(value) is int and 0 <= value <= 2**63 - 1:
            return value
    return None


def _usage(body: Mapping) -> Mapping:
    usage = body.get("usage")
    return usage if isinstance(usage, Mapping) else {}


def embedding_response(body: Mapping, credentials: Mapping) -> Mapping:
    """Exclude endpoint monetary fields before upstream batch accumulation with a local rate."""
    if optional_rate(credentials.get(EMBED)) is None:
        return body
    tokens = _count(_usage(body), "prompt_tokens", "input_tokens", "total_tokens")
    if tokens is None:
        logger.info('pricing {"model_type":"text-embedding","status":"missing_batch_usage"}')
    return {**body, "usage": {"prompt_tokens": tokens or 0}}


def _amount(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.0000001"), rounding=ROUND_HALF_UP), "f")


def log_cost(kind: str, rate: Rate, quantity, output=None) -> None:
    """Only log quantities and cost. Never log request bodies, credentials or identities."""
    data = {"model_type": kind, "basis": rate.basis, "currency": CURRENCY}
    price = rate.price
    if quantity is None or (price.output is not None and output is None):
        data["status"] = "missing_usage"
    else:
        with localcontext() as ctx:
            ctx.prec = 50
            data["quantity"] = str(quantity)
            cost = _amount(quantity * price.input * price.unit)
            if price.output is not None:
                data["output_tokens"] = output
                completion = _amount(output * price.output * price.unit)
                cost = _amount(Decimal(cost) + Decimal(completion))
            data["total_price"] = cost
    logger.info("pricing %s", json.dumps(data, separators=(",", ":")))


def record_rerank(credentials: Mapping, body: Mapping) -> None:
    rate = rate_for("rerank", credentials)
    if rate is None:
        return
    quantity = 1 if rate.basis == "requests" else _count(
        _usage(body), "prompt_tokens", "input_tokens", "total_tokens"
    )
    log_cost("rerank", rate, quantity)


def _minutes(usage: Mapping, body: Mapping, audio) -> Decimal | None:
    for seconds in (usage.get("seconds"), usage.get("duration"), body.get("duration")):
        if type(seconds) in (int, float) and 0 <= seconds <= 2**63 - 1:
            return Decimal(str(seconds)) / 60
    # Standard transcriptions may only return text. Inspect seekable WAV metadata locally.
    try:
        position = audio.tell()
        try:
            audio.seek(0)
            with wave.open(audio, "rb") as wav:
                return Decimal(wav.getnframes()) / wav.getframerate() / 60
        finally:
            audio.seek(position)
    except (AttributeError, EOFError, OSError, ValueError, struct.error, wave.Error):
        return None


def record_speech(credentials: Mapping, body: Mapping, audio) -> None:
    rate = rate_for("speech2text", credentials)
    if rate is None:
        return
    usage = _usage(body)
    if rate.basis == "minutes":
        log_cost("speech2text", rate, _minutes(usage, body, audio))
    else:
        log_cost(
            "speech2text", rate, _count(usage, "input_tokens", "prompt_tokens"),
            _count(usage, "output_tokens", "completion_tokens"),
        )
