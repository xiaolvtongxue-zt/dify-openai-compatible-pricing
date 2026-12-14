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
from dify_plugin.errors.model import CredentialsValidateFailedError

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


@pytest.mark.parametrize("event", ["response.completed", "response.incomplete"])
@pytest.mark.parametrize("pair", [(2105, 375), (0, 0)])
def test_responses_actual_terminal_usage(llm, event, pair):
    events = [
        Obj(type="response.output_text.delta", delta="OK"),
        Obj(type=event, response=Obj(usage=Obj(input_tokens=pair[0], output_tokens=pair[1], cost=100))),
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
