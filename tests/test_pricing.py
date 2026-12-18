"""Run in a clean extraction of the CLI-built artifact, against the real Dify SDK."""

import json
from decimal import Decimal as D
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import pytest
import requests
from dify_plugin import DifyPluginEnv
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.entities.model import ModelType
from dify_plugin.entities.model.message import UserPromptMessage
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError
from openai.resources.responses import Responses

from models.llm.llm import OpenAILargeLanguageModel
from models.pricing import INPUT, OUTPUT

BASE = "https://example.invalid/v1"
MODEL = "demo-model"
ALIAS = "endpoint-model"
PROMPT = [UserPromptMessage(content="price test")]


def credentials(a=None, b=None, **overrides):
    return {"mode": "chat", "endpoint_url": BASE, INPUT: a, OUTPUT: b, **overrides}


@pytest.fixture(scope="module")
def registration():
    return PluginRegistration(DifyPluginEnv())


@pytest.fixture
def llm(registration):
    return registration.models_mapping["openai_compatible_pricing"][2].get_instance(ModelType.LLM)


def test_registration(registration):
    assert set(registration.models_mapping) == {"openai_compatible_pricing"}
    config, _, factory = registration.models_mapping["openai_compatible_pricing"]
    assert {m.value for m in factory.models} >= {"llm", "rerank", "text-embedding", "speech2text", "tts"}
    assert factory.models[ModelType.LLM].__name__ == "PricedLargeLanguageModel"
    assert issubclass(factory.models[ModelType.LLM], OpenAILargeLanguageModel)
    forms = config.model_credential_schema.credential_form_schemas
    prices = [f for f in forms if f.variable in (INPUT, OUTPUT)]
    assert [f.variable for f in prices] == [INPUT, OUTPUT]
    assert all(not f.required for f in prices)


@pytest.mark.parametrize("a,b", [(None, None), ("", ""), ("  ", None)])
def test_blank_rates_do_not_invent_an_amount(llm, a, b):
    c = credentials(a, b)
    usage = llm._calc_response_usage(MODEL, c, 1000, 10)
    assert usage.total_price == usage.prompt_price_unit == 0
    assert (
        llm.get_model_schema(MODEL, c).pricing
        == OpenAILargeLanguageModel(model_schemas=[]).get_model_schema(MODEL, c).pricing
    )


@pytest.mark.parametrize(
    "a,b,pt,ct,expected",
    [
        ("3", "12", 2105, 375, "0.0108150"),
        ("2", "8", 1000, 500, "0.006"),
        ("0.8", "6.4", 1000, 100, "0.0014400"),
        ("1", "4", 2000, 200, "0.0028"),
        ("0.05", "0.05", 1, 1, "0.0000002"),
        ("0", "0", 10, 12, "0"),
        (0, "0.2", 9, 1, "0.0000002"),
        ("2.5", "0", 1000000000, 100000000, "2500"),
    ],
)
def test_manual_rates_and_sdk_rounding(llm, a, b, pt, ct, expected):
    config = credentials(a, b)
    original = config.copy()
    u = llm._calc_response_usage(ALIAS, config, pt, ct)
    assert config == original
    assert u.total_price == D(expected)
    assert u.prompt_price + u.completion_price == u.total_price
    assert u.total_tokens == pt + ct and u.currency == "RMB"
    assert u.prompt_price_unit == D("0.000001")


@pytest.mark.parametrize(
    "a,b",
    [
        ("1", ""),
        ("", "3"),
        (None, "0"),
        ("-1", "3"),
        ("NaN", "1"),
        ("1", "Infinity"),
        ("1", "2元"),
        ("1", "0x80"),
        (False, False),
        ("2e999", "3"),
        (" ", "1.0"),
    ],
)
def test_reject_before_network(llm, a, b):
    with (
        patch.object(OpenAILargeLanguageModel, "validate_credentials") as parent,
        pytest.raises(CredentialsValidateFailedError),
    ):
        llm.validate_credentials(ALIAS, credentials(a, b))
    parent.assert_not_called()


@pytest.mark.parametrize("values", [(" ", ""), ("0", "0"), (" 3 ", "12")])
def test_delegate_valid_credentials(llm, values):
    config = credentials(*values)
    with patch.object(OpenAILargeLanguageModel, "validate_credentials") as parent:
        llm.validate_credentials(ALIAS, config)
    parent.assert_called_once_with(ALIAS, config)


def test_model_configuration_isolation(llm):
    first = credentials("2.5", "10", endpoint_model_name=ALIAS)
    second = credentials("4", "20", endpoint_model_name=ALIAS)
    for config, expected in [(first, "0.0035"), (second, "0.006"), (first, "0.0035")]:
        bill = llm._calc_response_usage(MODEL, config, 1000, 100)
        assert bill.total_price == D(expected)


def test_preserves_all_official_schema_features(llm):
    c = credentials(
        "3",
        "12",
        agent_thought_support="supported",
        vision_support="support",
        api_type="responses",
        function_calling_type="tool_call",
        structured_output_support="native",
    )
    original = OpenAILargeLanguageModel(model_schemas=[]).get_model_schema(MODEL, c)
    priced = llm.get_model_schema(MODEL, c)
    assert original.model_dump(exclude={"pricing"}) == priced.model_dump(exclude={"pricing"})
    assert original.pricing.input == 0 and priced.pricing.input == 3


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("external_price", [True, False])
def test_sdk_chat_request_and_single_settlement(llm, stream, external_price):
    usage = {"prompt_tokens": 2105, "completion_tokens": 375, "total_tokens": 2480}
    if external_price:
        usage.update(cost=123, total_price="999.9999", input_cost=456, output_cost=789)
    response = Mock(status_code=200, encoding="utf-8")
    response.json.return_value = {
        "id": "demo",
        "model": MODEL,
        "usage": usage,
        "choices": [{"message": {"role": "assistant", "content": "OK"}}],
    }
    events = [
        {"choices": [{"delta": {"role": "assistant", "content": "OK"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": usage},
    ]
    response.iter_lines.return_value = ["data: " + json.dumps(event) for event in events] + ["data: [DONE]"]
    with patch.object(requests, "post", return_value=response) as post:
        chunks = list(
            llm.invoke(
                "alias-in-dify", credentials("3", "12", endpoint_model_name=ALIAS), PROMPT, {}, stream=stream
            )
        )
    post.assert_called_once()
    body = json.loads(post.call_args.kwargs["data"])
    assert body["model"] == ALIAS and body["stream"] == stream
    if stream:
        assert body["stream_options"]["include_usage"]
    assert {INPUT, OUTPUT, "input_price", "output_price", "unit", "currency"}.isdisjoint(body)
    results = [c.delta.usage for c in chunks if c.delta.usage]
    assert len(results) == 1 and results[0].total_price == D("0.0108150")
    assert (results[0].prompt_tokens, results[0].completion_tokens) == (2105, 375)


def chat_chunks(llm, deltas, support="supported", *, thinking=True):
    def lines():
        for delta in deltas:
            yield "data: " + json.dumps({"choices": [{"delta": delta}]})
        yield 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}'
        yield 'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1,"total_tokens":11}}'
        yield "data: [DONE]"

    response = Mock(status_code=200, encoding="utf-8")
    response.iter_lines.return_value = lines()
    settings = credentials("3", "12", agent_thought_support=support, function_calling_type="tool_call")
    with patch.object(requests, "post", return_value=response):
        yield from llm.invoke(MODEL, settings, PROMPT, {"enable_thinking": thinking}, stream=True)


@pytest.mark.parametrize("support", ["supported", "only_thinking_supported"])
@pytest.mark.parametrize("text", [
    "42", '{"answer":"42"}', "Text </think> inside", "This means </think>\n",
    "</think> is a tag", "a\n</think> trailing", "Working\n```xml\n</think>\n```\n42",
    "~~~~\n~~~\n</think>\n~~~~", "~~~\n</think>", '["</think>"]', "",
])
def test_plain_thinking_stream_preserves_exact_text_and_usage(llm, support, text):
    chunks = list(chat_chunks(llm, ({"content": char} for char in text), support))
    assert "".join(c.delta.message.content for c in chunks) == text
    assert [c.delta.finish_reason for c in chunks if c.delta.finish_reason] == ["stop"]
    assert [c.delta.usage.total_price for c in chunks if c.delta.usage] == [D("0.000042")]


@pytest.mark.parametrize("text, expected", [
    ("reason\n</think>\n42", "<think>\nreason\n</think>\n42"),
    ("reason\r\n  </think>  \r\n42", "<think>\nreason\r\n  </think>  \r\n42"),
    ("reason\n</think>", "<think>\nreason\n</think>"),
    ("</think>\n42", "<think>\n</think>\n42"),
    ("<think>\nreason\n</think>\n42", "<think>\nreason\n</think>\n42"),
    ("```\n<think>\n</think>\n```\n</think>\n42", "<think>\n```\n<think>\n</think>\n```\n</think>\n42"),
])
def test_real_thinking_tags_across_chunk_boundaries(llm, text, expected):
    for pieces in ([text], list(text)):
        chunks = list(chat_chunks(llm, ({"content": piece} for piece in pieces)))
        assert "".join(c.delta.message.content for c in chunks) == expected
        assert sum(c.delta.usage is not None for c in chunks) == 1


@pytest.mark.parametrize("key", ["reasoning", "reasoning_content", "content"])
def test_explicit_thinking_streams_before_answer_is_ready(llm, key):
    ready = False

    def deltas():
        yield {key: "<think>\nwhy" if key == "content" else "why"}
        assert ready, "Explicit reasoning should not wait for the final answer."
        yield {"content": "\n</think>42" if key == "content" else "42"}

    stream = chat_chunks(llm, deltas())
    assert next(stream).delta.message.content == "<think>\nwhy"
    ready = True
    assert "".join(c.delta.message.content for c in stream) == "\n</think>42"


def test_thinking_stream_preserves_tool_only_reply(llm):
    tool = {"id": "tool_1", "index": 0, "type": "function", "function": {"name": "calc", "arguments": "{}"}}
    chunks = list(chat_chunks(llm, [{"tool_calls": [tool]}]))
    assert not any(c.delta.message.content for c in chunks)
    assert [t.id for c in chunks for t in c.delta.message.tool_calls] == ["tool_1"]
    assert sum(c.delta.usage is not None for c in chunks) == 1


@pytest.mark.parametrize("terminal", ["failed", "incomplete", "cancelled", "error", "absent", "conflict"])
def test_responses_unsuccessful_stream_never_finishes_or_bills(llm, terminal):
    events = [Obj(type="response.output_text.delta", delta="partial")]
    if terminal != "absent":
        kind = "response." + terminal if terminal != "error" else "error"
        status = terminal
        if terminal == "conflict":
            kind, status = "response.completed", "incomplete"
        events.append(Obj(type=kind, response=Obj(status=status, usage=Obj(input_tokens=12, output_tokens=5))))
    emitted = []
    with patch.object(Responses, "create", return_value=iter(events)), pytest.raises(InvokeError):
        emitted.extend(llm.invoke(MODEL, credentials("3", "12", api_type="responses"), PROMPT, {}, stream=True))
    assert "".join(c.delta.message.content for c in emitted) == "partial"
    assert all(c.delta.usage is None and c.delta.finish_reason is None for c in emitted)


@pytest.mark.parametrize("status", ["incomplete", "failed", "cancelled", "in_progress", "queued", "completed"])
def test_responses_sync_rejects_partial_output_and_errors(llm, status):
    response = Obj(
        status=status, output=[Obj(type="output_text", text="unusable")],
        error=Obj(message="private-service-message") if status in ("failed", "completed") else None,
        incomplete_details=Obj(reason="max_output_tokens") if status == "incomplete" else None,
        usage=Obj(input_tokens=100, output_tokens=20),
    )
    with patch.object(Responses, "create", return_value=response), pytest.raises(InvokeError) as exc:
        list(llm.invoke(MODEL, credentials("3", "12", api_type="responses"), PROMPT, {}, stream=False))
    assert "private-service-message" not in str(exc.value)
    if status == "incomplete":
        assert "max_output_tokens" in str(exc.value)


@pytest.mark.parametrize("status", ["failed", "completed", "incomplete", "absent"])
def test_tool_calls_wait_for_responses_completion(llm, status):
    terminal_seen = False
    closed = False

    def events():
        nonlocal terminal_seen, closed
        try:
            for i in range(2):
                item = Obj(type="function_call", name="search", arguments='{"q":"test"}', call_id=f"id-{i}")
                yield Obj(type="response.output_item.done", item=item)
            if status != "absent":
                terminal_seen = True
                yield Obj(type=f"response.{status}", response=Obj(status=status, usage=Obj(input_tokens=100, output_tokens=20)))
        finally:
            closed = True

    seen = []
    stream = events()
    with patch.object(Responses, "create", return_value=stream):
        chunks = llm.invoke(MODEL, credentials("3", "12", api_type="responses"), PROMPT, {}, stream=True)
        if status != "completed":
            with pytest.raises(InvokeError):
                seen.extend(chunks)
            assert not seen
        else:
            first = next(chunks)
            assert terminal_seen
            seen = [first, *chunks]
            assert [t.id for c in seen for t in c.delta.message.tool_calls] == ["id-0", "id-1"]
            assert [c.delta.usage.total_price for c in seen if c.delta.usage] == [D("0.00054")]
    assert closed


@pytest.mark.parametrize("pair", [(2105, 375), (0, 0)])
def test_responses_actual_terminal_usage(llm, pair):
    events = [
        Obj(type="response.output_text.delta", delta="OK"),
        Obj(type="response.completed", response=Obj(usage=Obj(input_tokens=pair[0], output_tokens=pair[1], cost=100))),
    ]
    chunks = list(llm._handle_responses_stream_response(MODEL, credentials("3", "12"), events, PROMPT))
    assert "".join(c.delta.message.content for c in chunks) == "OK"
    bills = [c.delta.usage for c in chunks if c.delta.usage]
    assert len(bills) == 1
    u = bills[0]
    assert (u.prompt_tokens, u.completion_tokens) == pair
    assert u.total_price == D(3 * pair[0] + 12 * pair[1]) / 1000000


def test_responses_no_partial_override(llm):
    events = [
        Obj(type="response.output_text.delta", delta="OK"),
        Obj(type="response.completed", response=Obj(usage=Obj(input_tokens=555))),
    ]
    parent = OpenAILargeLanguageModel(model_schemas=[])
    original = list(parent._handle_responses_stream_response(MODEL, credentials(), events, PROMPT))[-1]
    priced = list(llm._handle_responses_stream_response(MODEL, credentials("3", "12"), events, PROMPT))[-1]
    assert priced.delta.usage.prompt_tokens == original.delta.usage.prompt_tokens
    assert priced.delta.usage.completion_tokens == original.delta.usage.completion_tokens


def test_responses_sync(llm):
    response = Obj(output=[], usage=Obj(input_tokens=2105, output_tokens=375, total_price=99))
    result = llm._handle_responses_response(MODEL, credentials("3", "12"), response, PROMPT)
    assert result.usage.total_price == D("0.010815")
