import json

import pytest
from haystack.components.agents import Agent
from haystack.core.component import component
from haystack.dataclasses import ChatMessage, ToolCall
from haystack.tools import Toolset

from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevToolset
from tests.conftest import KEY

API = "https://api.exchangerates.dev"


def test_three_tools_with_described_parameters():
    tools = {t.name: t for t in ExchangeratesDevToolset()}
    assert set(tools) == {"get_exchange_rates", "convert_currency", "get_rate_history"}
    for tool in tools.values():
        assert tool.description
        for name, spec in tool.parameters["properties"].items():
            assert spec.get("description"), f"{tool.name}.{name} has no description"
    assert tools["convert_currency"].parameters["required"] == ["amount", "from_currency", "to_currency"]
    assert tools["get_exchange_rates"].parameters["required"] == ["base_currency"]
    assert set(tools["get_rate_history"].parameters["required"]) == {"base_currency", "symbols", "from_date", "to_date"}


def test_toolset_round_trip_keeps_secret_out():
    data = ExchangeratesDevToolset(timeout=7).to_dict()
    assert KEY not in json.dumps(data)
    again = ExchangeratesDevToolset.from_dict(data)
    assert isinstance(again, Toolset) and len(again) == 3 and again.timeout == 7


@component
class ScriptedChat:
    """A chat generator that asks for one tool call, then answers from the tool's result."""

    def __init__(self, call: ToolCall) -> None:
        self.call = call

    @component.output_types(replies=list[ChatMessage])
    def run(self, messages: list[ChatMessage], tools=None, **kwargs):
        if not any(m.tool_call_results for m in messages):
            return {"replies": [ChatMessage.from_assistant(tool_calls=[self.call])]}
        result = next(m.tool_call_results[0] for m in messages if m.tool_call_results)
        return {"replies": [ChatMessage.from_assistant(f"The tool said: {result.result}")]}


def test_agent_calls_the_convert_tool(requests_mock):
    m = requests_mock.get(
        f"{API}/v1/convert/EUR/JPY/250",
        json={"success": True, "data": {"result": 41000.5, "rate": 164.002, "as_of": "2026-12-22T00:00:00Z"}},
    )
    call = ToolCall(
        tool_name="convert_currency", arguments={"amount": 250, "from_currency": "EUR", "to_currency": "JPY"}
    )
    agent = Agent(chat_generator=ScriptedChat(call), tools=ExchangeratesDevToolset())
    result = agent.run(messages=[ChatMessage.from_user("How much is 250 EUR in JPY?")])
    assert "41000.5" in result["last_message"].text
    assert m.last_request.headers["X-API-Key"] == KEY


def test_agent_gets_the_api_error_as_the_tool_result(requests_mock):
    requests_mock.get(
        f"{API}/v1/rates/latest/ZZZ",
        status_code=400,
        json={"success": False, "error": {"code": "invalid_asset", "message": "ZZZ is not supported."}},
    )
    call = ToolCall(tool_name="get_exchange_rates", arguments={"base_currency": "ZZZ"})
    agent = Agent(
        chat_generator=ScriptedChat(call), tools=ExchangeratesDevToolset(), raise_on_tool_invocation_failure=False
    )
    result = agent.run(messages=[ChatMessage.from_user("Rates for ZZZ?")])
    assert "invalid_asset" in result["last_message"].text and KEY not in result["last_message"].text


def test_toolset_survives_a_round_trip_inside_a_tool_invoker():
    # An Agent or ToolInvoker reads a single toolset back from {"type", "data"}; the key must not be written.
    tools_module = pytest.importorskip("haystack.components.tools")
    invoker = tools_module.ToolInvoker(tools=ExchangeratesDevToolset(timeout=9))
    data = invoker.to_dict()
    assert KEY not in json.dumps(data)
    again = tools_module.ToolInvoker.from_dict(data)
    assert {t.name for t in again.tools} == {"get_exchange_rates", "convert_currency", "get_rate_history"}


def test_toolset_survives_an_agent_round_trip(monkeypatch):
    # The form shown in the README: tools=ExchangeratesDevToolset(), saved and loaded with a real chat generator.
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-openai-key")
    try:
        from haystack.components.generators.chat import OpenAIChatGenerator
    except ImportError:  # haystack-ai 2.20 needs httpx, which it does not declare
        pytest.skip("OpenAIChatGenerator cannot be imported here")
    agent = Agent(chat_generator=OpenAIChatGenerator(), tools=ExchangeratesDevToolset())
    data = agent.to_dict()
    assert KEY not in json.dumps(data)
    again = Agent.from_dict(data)
    assert len(list(again.tools)) == 3
