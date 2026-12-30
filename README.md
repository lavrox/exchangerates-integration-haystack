# exchangerates-dev-haystack

[Haystack](https://haystack.deepset.ai) components and an Agent toolset for [exchangerates.dev](https://exchangerates.dev), a currency exchange rates API. Use them in a Pipeline to fetch or convert rates, or give a Haystack Agent three tools so it looks rates up instead of guessing them.

This is a third-party package from Lavrox, which runs exchangerates.dev. It is not part of Haystack and is not maintained by deepset.

## Install

```bash
pip install exchangerates-dev-haystack
```

Needs `haystack-ai` 2.20 or later and Python 3.10 or later. The tests run on haystack-ai 2.20.0 and 3.6.0. On haystack-ai 2.20 with a current `openai` package, importing `OpenAIChatGenerator` can fail on a missing `httpx` (a Haystack packaging gap, not this package): `pip install httpx` fixes it.

## Set up

Create a free API key at [exchangerates.dev](https://exchangerates.dev) and put it in the environment:

```bash
export EXCHANGERATES_API_KEY="<your key>"
```

Every component reads `EXCHANGERATES_API_KEY` by default. To use another variable or a secret store, pass `api_key=Secret.from_env_var("MY_VARIABLE")` (any Haystack `Secret`). The key is sent in the `X-API-Key` header, never in a URL, and it is left out of serialised pipelines.

## Components

| Component | Inputs | Outputs |
|---|---|---|
| `ExchangeratesDevRates` | `base_currency`, `symbols` (optional list), `date` (optional `YYYY-MM-DD`) | `base`, `as_of`, `rates`, `fallback_dates` |
| `ExchangeratesDevConverter` | `amount`, `from_currency`, `to_currency`, `date` (optional) | `result`, `rate`, `as_of`, `fallback_dates` |
| `ExchangeratesDevTimeSeries` | `base_currency`, `symbols` (1 to 10), `from_date`, `to_date` (at most 366 days) | `base`, `rates` (day, then currency, then rate) |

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
print(result["rates"]["rates"], result["convert"]["result"])
```

## Give an Agent the tools

`ExchangeratesDevToolset` holds three tools: `get_exchange_rates`, `convert_currency` and `get_rate_history`. Each one has a described schema, so a model can fill in the arguments. Tools that take a past date need it as `YYYY-MM-DD`, so tell the model today's date in the system prompt if your questions use words like "last week" (`examples/agent_example.py` does).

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

`raise_on_tool_invocation_failure=False` hands an API error (for example an unknown currency code) back to the model as the tool result, so it can correct itself. Without it, the error stops the run.

## Things to know

- **Weekends and holidays.** A past `date` comes back as `as_of` (a timestamp at 00:00 UTC) even when the market was closed; currencies whose rate is from an earlier day are listed in `fallback_dates` (in a conversion, under `from` and `to`). In a time series, days without a rate are left out.
- **Requests.** Every successful call counts as one request against your plan, however much data it returns. Errors never count. See the pricing page on [exchangerates.dev](https://exchangerates.dev) for what each plan allows.
- **Errors and retries.** A failed call raises `ExchangeratesDevError` (import it from `haystack_integrations.tools.exchangerates_dev`) with the API's error code and message, for example `exchangerates.dev HTTP 400 invalid_asset: ...`. HTTP 5xx and network errors are retried up to 5 times (`max_retries`), waiting 1, 2, 4... seconds. A 429 is retried at most twice, waiting for `Retry-After` if the reply has one and otherwise 60 seconds, because the burst limit is a one-minute window; a 429 that says the daily quota is spent is not retried. No wait is longer than 60 seconds. Other 4xx errors are not retried. Redirects are not followed. A missing `EXCHANGERATES_API_KEY` and a time series with 0 or more than 10 currencies raise `ValueError`.
- **Floats.** Rates are JSON numbers with up to 12 decimal places, so rates from a low-value base currency such as VND keep their digits.
- The API's full reference is at [exchangerates.dev/docs](https://exchangerates.dev/docs/).

## Development

```bash
pip install -e ".[test,dev]"
pytest
ruff check . && ruff format --check . && mypy src
```

The tests mock the API and need no key.

## Licence

MIT. See [LICENSE](https://github.com/lavrox/exchangerates-integration-haystack/blob/main/LICENSE).
