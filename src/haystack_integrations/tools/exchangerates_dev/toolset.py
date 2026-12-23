"""A Haystack toolset that lets an Agent look up and convert currency rates with exchangerates.dev."""

from __future__ import annotations

from typing import Any

from haystack import default_from_dict, default_to_dict
from haystack.tools import ComponentTool, Tool, Toolset
from haystack.utils import Secret, deserialize_secrets_inplace

from .components import (
    DEFAULT_API_KEY,
    ExchangeratesDevConverter,
    ExchangeratesDevRates,
    ExchangeratesDevTimeSeries,
)


class ExchangeratesDevToolset(Toolset):
    """Three tools for an Agent: ``get_exchange_rates``, ``convert_currency`` and ``get_rate_history``.

    ### Usage example

    ```python
    from haystack.components.agents import Agent
    from haystack.components.generators.chat import OpenAIChatGenerator
    from haystack.dataclasses import ChatMessage
    from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevToolset

    agent = Agent(chat_generator=OpenAIChatGenerator(), tools=ExchangeratesDevToolset())
    result = agent.run(messages=[ChatMessage.from_user("How much is 250 EUR in JPY today?")])
    print(result["last_message"].text)
    ```
    """

    def __init__(self, api_key: Secret = DEFAULT_API_KEY, timeout: float = 30, max_retries: int = 5) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": max_retries}
        tools: list[Tool] = [
            ComponentTool(
                component=ExchangeratesDevRates(**kwargs),
                name="get_exchange_rates",
                description=(
                    "Get the latest exchange rates of a base currency, or its rates on a past day. "
                    "Returns how many units of each currency one unit of the base currency buys."
                ),
            ),
            ComponentTool(
                component=ExchangeratesDevConverter(**kwargs),
                name="convert_currency",
                description=(
                    "Convert an amount of money from one currency to another at the latest rate, "
                    "or at the rate of a past day."
                ),
            ),
            ComponentTool(
                component=ExchangeratesDevTimeSeries(**kwargs),
                name="get_rate_history",
                description=(
                    "Get the daily exchange rates of a base currency between two dates "
                    "(at most 366 days, 1 to 10 currencies)."
                ),
            ),
        ]
        super().__init__(tools=tools)

    def to_dict(self) -> dict[str, Any]:
        return default_to_dict(self, api_key=self.api_key.to_dict(), timeout=self.timeout, max_retries=self.max_retries)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExchangeratesDevToolset:
        deserialize_secrets_inplace(data["init_parameters"], keys=["api_key"])
        return default_from_dict(cls, data)
