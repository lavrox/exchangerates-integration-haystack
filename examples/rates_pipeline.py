"""Fetch the latest rates and convert an amount in a Haystack Pipeline. Needs only EXCHANGERATES_API_KEY."""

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
