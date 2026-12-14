"""Offline integration tests with the real Dify model factory and synthetic endpoints."""

import base64
import io
import json
import wave
from decimal import Decimal as D
from unittest.mock import Mock, patch

import pytest
from dify_plugin import DifyPluginEnv
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.entities.model import ModelType
from dify_plugin.entities.model.text_embedding import MultiModalContent
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError

from models.metering import EMBED, FIELDS, MINUTE, REQUEST, RERANK, SPEECH, TTS
from models.pricing import INPUT, OUTPUT

PROVIDER = "openai_compatible_pricing"
BASE = {"endpoint_url": "https://example.invalid/v1", "api_key": "example-only", "display_name": "Example"}
MODEL = "sample"
TEXT = MultiModalContent(content_type="text", content="test input")
IMAGE = MultiModalContent(content_type="image", content="iVBORw0KGgo=")


@pytest.fixture(scope="module")
def registration():
    return PluginRegistration(DifyPluginEnv())


@pytest.fixture
def instance(registration):
    def get(kind):
        return registration.get_model_instance(PROVIDER, ModelType(kind))

    return get


@pytest.fixture
def events():
    result = []

    def collect(message, *args):
        text = message % args
        assert "example-only" not in text and "test input" not in text and "example.invalid" not in text
        result.append(json.loads(text.removeprefix("pricing ")))

    with patch("models.metering.logger.info", side_effect=collect):
        yield result


def response(**body):
    result = Mock(status_code=200)
    result.json.return_value = body
    return result


@pytest.mark.parametrize("kind", ["llm", *FIELDS])
def test_prices_visible_only_for_selected_type(registration, kind):
    config = registration.models_mapping[PROVIDER][0]
    price_fields = [
        f for f in config.model_credential_schema.credential_form_schemas if "_price_per_" in f.variable
    ]
    expected = {**FIELDS, "llm": (INPUT, OUTPUT)}
    visible = [
        f for f in price_fields if all(s.variable == "__model_type" and s.value == kind for s in f.show_on)
    ]
    assert tuple(f.variable for f in visible) == expected[kind]
    assert all(not f.required and f.label.zh_hans and f.label.en_us for f in visible)


@pytest.mark.parametrize(
    "kind,values,unit",
    [
        ("text-embedding", {EMBED: "0.5"}, "0.000001"),
        ("rerank", {RERANK: "0.5"}, "0.000001"),
        ("rerank", {REQUEST: "0.5"}, "0.000001"),
        ("speech2text", {MINUTE: "0.5"}, "1"),
        ("speech2text", {SPEECH[0]: "0.5", SPEECH[1]: "5"}, "0.000001"),
        ("tts", {TTS: "0.5"}, "0.000001"),
    ],
)
def test_saved_schema_and_isolation(instance, kind, values, unit):
    model = instance(kind)
    original = model.get_model_schema(MODEL, BASE)
    cfg = {**BASE, **values, INPUT: "50", OUTPUT: "55"}
    for _ in range(2):
        priced = model.get_model_schema(MODEL, cfg)
        assert priced.model_dump(exclude={"pricing"}) == original.model_dump(exclude={"pricing"})
        assert priced.pricing.input == D("0.5") and priced.pricing.unit == D(unit)
        assert priced.pricing.currency == "RMB"
        assert priced.pricing.output == (5 if SPEECH[1] in values else None)
        assert model.get_model_schema(MODEL, {**BASE, **dict.fromkeys(values, " ")}) == original
        assert model.get_model_schema(MODEL, {**BASE, **dict.fromkeys(values, 0)}).pricing.input == 0


@pytest.mark.parametrize(
    "kind,values",
    [(k, {f: "-1"}) for k, fields in FIELDS.items() for f in fields]
    + [
        ("text-embedding", {EMBED: "NaN"}),
        ("tts", {TTS: False}),
        ("rerank", {RERANK: "1", REQUEST: 0}),
        ("speech2text", {SPEECH[0]: "3"}),
        ("speech2text", {MINUTE: "1", SPEECH[0]: 0, SPEECH[1]: "5"}),
    ],
)
def test_invalid_fields_fail_before_io(instance, kind, values):
    with patch("requests.post") as post, pytest.raises(CredentialsValidateFailedError):
        instance(kind).validate_credentials(MODEL, {**BASE, **values})
    post.assert_not_called()


def test_embedding_combines_batches_then_rounds_once(instance):
    data = [
        response(data=[{"embedding": [0.1]}], usage={key: 1, "total_price": "999", "currency": "USD"})
        for key in ("prompt_tokens", "input_tokens", "total_tokens")
    ]
    with patch("requests.post", side_effect=data) as post:
        result = instance("text-embedding").invoke(MODEL, {**BASE, EMBED: "0.05"}, ["A", "B", "C"])
    assert post.call_count == 3
    assert all(EMBED not in c.kwargs["json"] for c in post.call_args_list)
    assert result.usage.tokens == result.usage.total_tokens == 3
    assert result.usage.unit_price == D("0.05") and result.usage.price_unit == D("0.000001")
    assert result.usage.total_price == D("0.0000002") and result.usage.currency == "RMB"


@pytest.mark.parametrize("wire", ["input_array", "chat_embeddings"])
def test_multimodal_embedding(instance, wire):
    cfg = {**BASE, EMBED: "1.25", "multimodal_embedding_format": wire}
    data = [response(data=[{"embedding": [x]}], usage={"total_tokens": 400}) for x in (1, 2)]
    chat = Mock(data=[Mock(embedding=[2.0])])
    chat.model_dump.return_value = {"usage": {"prompt_tokens": 400, "total_price": "0.3"}}
    with (
        patch("requests.post", side_effect=data),
        patch("models.text_embedding.text_embedding.OpenAI"),
        patch("models.text_embedding.text_embedding.create_chat_embeddings", return_value=chat),
    ):
        result = instance("text-embedding").invoke_multimodal(MODEL, cfg, [TEXT, IMAGE])
    assert result.embeddings == [[1.0], [2.0]]
    assert result.usage.tokens == 800 and result.usage.total_price == D("0.001")


@pytest.mark.parametrize("value,cost", [(None, 4), ("", 4), (0, 0), ("2.5", D("0.0025"))])
def test_embedding_endpoint_cost_or_override(instance, value, cost):
    data = response(data=[{"embedding": [1]}], usage={"total_tokens": 1000, "total_price": 4})
    with patch("requests.post", return_value=data):
        result = instance("text-embedding").invoke(MODEL, {**BASE, EMBED: value}, ["A"])
    assert result.usage.total_price == cost


def test_embedding_missing_usage_marks_unreported_batch(instance, events):
    with patch("requests.post", return_value=response(data=[{"embedding": [1]}])):
        result = instance("text-embedding").invoke(MODEL, {**BASE, EMBED: 2}, ["A"])
    assert result.usage.tokens == 0
    assert events == [{"model_type": "text-embedding", "status": "missing_batch_usage"}]


@pytest.mark.parametrize("multimodal", [True, False])
@pytest.mark.parametrize(
    "prices,usage,cost",
    [
        ({RERANK: "1.2"}, {"total_tokens": 2000, "total_price": 45}, "0.0024000"),
        ({RERANK: "2"}, {"input_tokens": 1250}, "0.0025000"),
        ({RERANK: "0"}, {"prompt_tokens": 100}, "0.0000000"),
        ({REQUEST: "500"}, {}, "0.0005000"),
        ({RERANK: "2"}, {}, None),
        ({RERANK: "2"}, {"total_tokens": -1}, None),
    ],
)
def test_rerank_cost_and_wire_contract(instance, events, multimodal, prices, usage, cost):
    cfg = {**BASE, **prices}
    m = instance("rerank")
    data = response(results=[{"index": 0, "relevance_score": 0.7}], usage=usage)
    with patch("requests.post", return_value=data) as post:
        if multimodal:
            result = m.invoke_multimodal(MODEL, cfg, TEXT, [TEXT, IMAGE])
        else:
            result = m.invoke(MODEL, cfg, TEXT.content, [TEXT.content, "B"])
    assert post.call_count == 1 and set(prices).isdisjoint(post.call_args.kwargs["json"])
    assert result.docs[0].score == 0.7 and set(result.model_dump()) == {"model", "docs"}
    assert len(events) == 1 and events[0].get("total_price") == cost
    if cost is None:
        assert events[0]["status"] == "missing_usage"


def test_rerank_no_charge_for_probe_empty_or_failed_call(instance, events):
    model = instance("rerank")
    cfg = {**BASE, REQUEST: "100"}
    with patch("requests.post", return_value=response(results=[])) as post:
        model.validate_credentials(MODEL, cfg)
        model.invoke(MODEL, cfg, "Q", [])
        model.invoke(MODEL, BASE, "Q", ["A"])
        post.return_value = response(results=[None])
        with pytest.raises(InvokeError):
            model.invoke(MODEL, cfg, "Q", ["A"])
    assert events == []


@pytest.mark.parametrize(
    "prices,metadata,cost",
    [
        ({MINUTE: "0.06"}, {"usage": {"seconds": 30}}, "0.0300000"),
        ({MINUTE: "0.12"}, {"duration": 1.25}, "0.0025000"),
        ({MINUTE: "0.06"}, {"duration": 0}, "0.0000000"),
        ({MINUTE: "0.06"}, {}, None),
        ({SPEECH[0]: 6, SPEECH[1]: 2}, {"usage": {"input_tokens": 1000, "output_tokens": 20}}, "0.0060400"),
        ({SPEECH[0]: 6, SPEECH[1]: 2}, {"usage": {"input_tokens": 10}}, None),
    ],
)
def test_transcription(instance, events, prices, metadata, cost):
    with patch("requests.post", return_value=response(text="test input", **metadata)) as post:
        assert instance("speech2text").invoke(MODEL, {**BASE, **prices}, io.BytesIO(b"audio")) == "test input"
    assert post.call_args.kwargs["data"] == {"model": MODEL}
    assert len(events) == 1 and events[0].get("total_price") == cost
    if cost is None:
        assert events[0]["status"] == "missing_usage"


def test_transcription_wav_duration_retains_position(instance, events):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(24000))
    position = audio.tell()
    with patch("requests.post", return_value=response(text="OK")):
        assert instance("speech2text").invoke(MODEL, {**BASE, MINUTE: "0.12"}, audio) == "OK"
    assert audio.tell() == position and events[0]["total_price"] == "0.0030000"


@pytest.mark.parametrize("wire", ["openai", "byteplus"])
def test_tts_multiple_requests_one_settlement(instance, events, wire):
    data = response()
    data.iter_content.return_value = [b"1", b"2"]
    data.iter_lines.return_value = [json.dumps({"data": base64.b64encode(b"12").decode()})]
    cfg = {**BASE, TTS: "100", "tts_api_format": wire, "word_limit": "2"}
    with patch("requests.post", return_value=data) as post:
        stream = instance("tts").invoke(MODEL, "tenant", cfg, "你好🙂A", "alloy")
        assert b"".join(stream) == b"1212"
    assert post.call_count == 2
    assert all(TTS not in str(call.kwargs["json"]) for call in post.call_args_list)
    assert len(events) == 1 and events[0]["total_price"] == "0.0004000"


def test_tts_cancel_error_empty_and_validation_do_not_settle(instance, events):
    model = instance("tts")
    cfg = {**BASE, TTS: 10}
    data = response()
    data.iter_content.return_value = [b"1", b"2"]
    with patch("requests.post", return_value=data):
        model.validate_credentials(MODEL, cfg)
        stream = model.invoke(MODEL, "tenant", cfg, "Hello", "alloy")
        assert next(stream) == b"1"
        stream.close()
        data.iter_content.return_value = []
        assert not list(model.invoke(MODEL, "tenant", cfg, "Hello", "alloy"))
        data.status_code = 400
        data.text = "bad request"
        with pytest.raises(InvokeError):
            list(model.invoke(MODEL, "tenant", cfg, "Hello", "alloy"))
    assert events == []
