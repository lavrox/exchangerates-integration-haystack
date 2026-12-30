---
layout: integration
name: exchangerates.dev
description: Currency exchange rates, conversion and rate history for Haystack pipelines and Agents, from the exchangerates.dev API.
authors:
    - name: Lavrox
      socials:
        github: lavrox
pypi: https://pypi.org/project/exchangerates-dev-haystack/
repo: https://github.com/lavrox/exchangerates-integration-haystack
type: Tool Integration
report_issue: https://github.com/lavrox/exchangerates-integration-haystack/issues
logo: /logos/exchangerates-dev.png
version: Haystack 2.0
toc: true
---

### **Table of Contents**

- [Overview](#overview)
- [Installation](#installation)
- [Usage](#usage)
- [License](#license)

## Overview

`exchangerates-dev-haystack` connects [exchangerates.dev](https://exchangerates.dev), a currency exchange rates API, to Haystack. It has three components and one toolset:

- **`ExchangeratesDevRates`**: the latest rates of a base currency, or its rates on a past day.
- **`ExchangeratesDevConverter`**: convert an amount between two currencies, at the latest rate or a past day's.
- **`ExchangeratesDevTimeSeries`**: daily rates between two dates (at most 366 days and 10 currencies a call).
- **`ExchangeratesDevToolset`**: the three above as tools for a Haystack `Agent`, so a model looks a rate up instead of guessing it.

The package is maintained by Lavrox, which runs exchangerates.dev. You need an exchangerates.dev API key; a free one is available at [exchangerates.dev](https://exchangerates.dev).

## Installation

```bash
pip install exchangerates-dev-haystack
```

Set your key in the environment:

```bash
export EXCHANGERATES_API_KEY="<your key>"
```

## Usage

### Components

```python
from haystack import Pipeline

from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevConverter, ExchangeratesDevRates

pipeline = Pipeline()
pipeline.add_component("rates", ExchangeratesDevRates())
pipeline.add_component("convert", ExchangeratesDevConverter())

result = pipeline.run(
    {
        "rates": {"base_currency": "USD", "symbols": ["EUR", "GBP"]},
        "convert": {"amount": 250, "from_currency": "EUR", "to_currency": "JPY"},
    }
)
print("USD rates:", result["rates"]["rates"], "as of", result["rates"]["as_of"])
print("250 EUR =", result["convert"]["result"], "JPY at", result["convert"]["rate"])
```

### Agent

```python
from haystack.components.agents import Agent
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage

from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevToolset

agent = Agent(
    chat_generator=OpenAIChatGenerator(model="gpt-4o-mini"),
    tools=ExchangeratesDevToolset(),
    system_prompt="You answer currency questions. Use the tools for every rate; never guess a rate.",
    raise_on_tool_invocation_failure=False,
)
result = agent.run(messages=[ChatMessage.from_user("How much is 250 EUR in JPY today?")])
print(result["last_message"].text)
```

This example needs `OPENAI_API_KEY` as well as `EXCHANGERATES_API_KEY`. Any chat generator that supports tools works in its place.

### License

`exchangerates-dev-haystack` is distributed under the terms of the [MIT](https://github.com/lavrox/exchangerates-integration-haystack/blob/main/LICENSE) license.
