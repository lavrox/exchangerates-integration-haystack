"""Haystack components for the exchangerates.dev currency rates API."""

from __future__ import annotations

from typing import Any

from haystack import component, default_from_dict, default_to_dict
from haystack.utils import Secret, deserialize_secrets_inplace

from ._client import DECIMAL_PLACES, ExchangeratesDevClient, amount_text, code, normalise_symbols, seg

DEFAULT_API_KEY = Secret.from_env_var("EXCHANGERATES_API_KEY")


class _Base:
    """Shared key handling and serialisation."""

    def __init__(self, api_key: Secret = DEFAULT_API_KEY, timeout: float = 30, max_retries: int = 5) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self._client: ExchangeratesDevClient | None = None

    def _get_client(self) -> ExchangeratesDevClient:
        if self._client is None:
            key = self.api_key.resolve_value()
            self._client = ExchangeratesDevClient(key or "", self.timeout, self.max_retries)
        return self._client

    def to_dict(self) -> dict[str, Any]:
        return default_to_dict(self, api_key=self.api_key.to_dict(), timeout=self.timeout, max_retries=self.max_retries)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Any:
        deserialize_secrets_inplace(data["init_parameters"], keys=["api_key"])
        return default_from_dict(cls, data)


@component
class ExchangeratesDevRates(_Base):
    """Get the exchange rates of one base currency from exchangerates.dev.

    Without ``date`` the latest rates are returned; with ``date`` the rates of that day. The API reads the
    key from the ``EXCHANGERATES_API_KEY`` environment variable unless ``api_key`` is given.

    ### Usage example

    ```python
    from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevRates

    rates = ExchangeratesDevRates()
    print(rates.run(base_currency="USD", symbols=["EUR", "GBP"])["rates"])
    ```
    """

    @component.output_types(base=str, as_of=str, rates=dict, fallback_dates=dict)
    def run(
        self,
        base_currency: str,
        symbols: list[str] | None = None,
        date: str | None = None,
    ) -> dict[str, Any]:
        """Get exchange rates: how many units of each currency one unit of the base currency buys.

        :param base_currency: Three-letter code of the base currency, for example "USD".
        :param symbols: Codes of the currencies to return, for example ["EUR", "GBP"]. Leave out for all active ones.
        :param date: A past day as YYYY-MM-DD for that day's rates. Leave out for the latest rates.
        :returns: ``base``, ``as_of`` (a timestamp at 00:00 UTC), ``rates`` (code to rate) and ``fallback_dates``
            (currencies whose rate is from an earlier day than ``as_of``, with that day).
        """
        client = self._get_client()
        base = code(base_currency)
        params = {"symbols": normalise_symbols(symbols), "decimal_places": DECIMAL_PLACES}
        if date:
            data = client.get(f"/v1/rates/historical/{base}/{seg(date)}", params)
        else:
            data = client.get(f"/v1/rates/latest/{base}", params)
        return {
            "base": data.get("base", base),
            "as_of": data.get("as_of", ""),
            "rates": data.get("rates", {}),
            "fallback_dates": data.get("fallback_dates", {}),
        }


@component
class ExchangeratesDevConverter(_Base):
    """Convert an amount between two currencies with exchangerates.dev."""

    @component.output_types(result=float, rate=float, as_of=str, fallback_dates=dict)
    def run(
        self,
        amount: float,
        from_currency: str,
        to_currency: str,
        date: str | None = None,
    ) -> dict[str, Any]:
        """Convert an amount of money from one currency to another.

        :param amount: The amount to convert, for example 100.
        :param from_currency: Three-letter code of the currency the amount is in, for example "USD".
        :param to_currency: Three-letter code of the currency to convert to, for example "EUR".
        :param date: A past day as YYYY-MM-DD to convert at that day's rate. Leave out for the latest rate.
        :returns: ``result`` (the converted amount), ``rate`` used, ``as_of`` (a timestamp at 00:00 UTC), and
            ``fallback_dates``. When a currency has no rate on ``as_of`` (a weekend, for example), its entry
            (``from`` or ``to``) holds the earlier day the rate is really from.
        """
        data = self._get_client().get(
            f"/v1/convert/{code(from_currency)}/{code(to_currency)}/{seg(amount_text(amount))}",
            {"date": str(date).strip() if date else None, "decimal_places": DECIMAL_PLACES},
        )
        return {
            "result": data["result"],
            "rate": data["rate"],
            "as_of": data.get("as_of", ""),
            "fallback_dates": data.get("fallback_dates", {}),
        }


@component
class ExchangeratesDevTimeSeries(_Base):
    """Get daily rates between two dates from exchangerates.dev."""

    @component.output_types(base=str, rates=dict)
    def run(
        self,
        base_currency: str,
        symbols: list[str],
        from_date: str,
        to_date: str,
    ) -> dict[str, Any]:
        """Get the daily exchange rates of a base currency between two dates (at most 366 days, 1 to 10 currencies).

        :param base_currency: Three-letter code of the base currency, for example "USD".
        :param symbols: 1 to 10 codes of the currencies to return, for example ["EUR", "GBP"].
        :param from_date: First day as YYYY-MM-DD.
        :param to_date: Last day as YYYY-MM-DD.
        :returns: ``base`` and ``rates``, a mapping of day to currency code to rate. Days without a rate,
            such as weekends, are left out.
        """
        codes = normalise_symbols(symbols)
        if not codes or len(codes.split(",")) > 10:
            raise ValueError("symbols must hold 1 to 10 currency codes for a time series.")
        data = self._get_client().get(
            f"/v1/rates/timeseries/{code(base_currency)}",
            {
                "start_date": str(from_date).strip(),
                "end_date": str(to_date).strip(),
                "symbols": codes,
                "decimal_places": DECIMAL_PLACES,
            },
        )
        return {"base": data.get("base", code(base_currency)), "rates": data.get("rates", {})}
