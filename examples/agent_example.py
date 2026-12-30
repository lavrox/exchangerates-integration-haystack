"""An Agent that answers currency questions with exchangerates.dev.

Needs EXCHANGERATES_API_KEY and OPENAI_API_KEY (any Haystack chat generator that supports tools works).
"""

from datetime import datetime, timezone

from haystack.components.agents import Agent
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage

from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevToolset

agent = Agent(
    chat_generator=OpenAIChatGenerator(model="gpt-4o-mini"),
    tools=ExchangeratesDevToolset(),
    system_prompt=(
        "You answer currency questions. Use the tools for every rate; never guess a rate. "
        f"Today is {datetime.now(timezone.utc):%Y-%m-%d} (UTC); tools take dates as YYYY-MM-DD."
    ),
    raise_on_tool_invocation_failure=False,
)
result = agent.run(messages=[ChatMessage.from_user("How much is 250 EUR in JPY today, and what was it a week ago?")])
print(result["last_message"].text)
