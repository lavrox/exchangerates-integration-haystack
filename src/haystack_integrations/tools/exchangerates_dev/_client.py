"""Small HTTP client for the exchangerates.dev API (not part of the public interface)."""

from __future__ import annotations

import time
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import requests

BASE_URL = "https://api.exchangerates.dev"
# The API's default is 6 places, or 6 significant digits for a rate below 0.001. 12 places keeps more of a
# small rate, such as JPY to KWD (0.001920 by default, 0.001919679856 with 12).
DECIMAL_PLACES = 12
_MAX_429_RETRIES = 2
_BURST_WAIT_SECONDS = 60.0
_MAX_WAIT_SECONDS = 60.0


class ExchangeratesDevError(Exception):
    """A call to exchangerates.dev failed. The message holds the API's error code and message."""


def normalise_symbols(symbols: str | Iterable[str] | None) -> str | None:
    """Turn ``"eur, gbp"`` or ``["eur", "GBP"]`` into ``"EUR,GBP"``; ``None`` or empty stays ``None``."""
    if symbols is None:
        return None
    items = symbols.split(",") if isinstance(symbols, str) else list(symbols)
    codes = [str(s).strip().upper() for s in items if s is not None and str(s).strip()]
    return ",".join(codes) or None


def code(value: str) -> str:
    """A currency code as one URL path segment: upper case, trimmed, percent-encoded."""
    return seg(str(value).strip().upper())


def seg(value: object) -> str:
    """One URL path segment, so a value cannot add path or query parts. Empty, ``.`` and ``..`` are refused."""
    text = str(value).strip()
    if text in ("", ".", ".."):
        raise ExchangeratesDevError(f"{text!r} is not a valid currency code, date or amount.")
    return quote(text, safe="")


def amount_text(amount: float | int | str) -> str:
    """Write an amount for the URL without exponent notation: 1234567.5 stays ``1234567.5``."""
    try:
        raw = str(amount).strip()
        number = Decimal(raw)
        # A huge exponent such as 1e999999999 would make format() build a gigabyte string.
        if len(raw) > 40 or not number.is_finite() or number.adjusted() > 30:
            raise InvalidOperation
        text = format(number, "f")
    except InvalidOperation:
        raise ExchangeratesDevError(f"{amount!r} is not an amount of money.") from None
    return text.rstrip("0").rstrip(".") if "." in text else text


class ExchangeratesDevClient:
    """Sends the API key in the ``X-API-Key`` header, retries 429, 5xx and network errors."""

    def __init__(self, api_key: str, timeout: float = 30, max_retries: int = 5) -> None:
        api_key = (api_key or "").strip()
        if not api_key:
            raise ExchangeratesDevError("exchangerates.dev needs an API key. Create one at https://exchangerates.dev.")
        if not api_key.isascii() or not api_key.isprintable() or " " in api_key:
            raise ExchangeratesDevError(
                "The exchangerates.dev API key has spaces, line breaks or stray characters. "
                "Copy it again from your account."
            )
        self._timeout = timeout
        self._max_retries = max_retries
        self._session = requests.Session()
        self._session.headers["X-API-Key"] = api_key
        self._session.headers["Accept"] = "application/json"

    def get(self, path: str, params: dict[str, Any] | None = None, max_retries: int | None = None) -> dict[str, Any]:
        url = f"{BASE_URL}{path}"
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        retries = self._max_retries if max_retries is None else max_retries
        burst_retries = min(retries, _MAX_429_RETRIES)
        failures = 0
        rate_limited = 0
        while True:
            try:
                # Never follow a redirect: it would send the API key to another host.
                response = self._session.get(url, params=clean, timeout=self._timeout, allow_redirects=False)
            except (requests.exceptions.InvalidHeader, requests.exceptions.InvalidURL, UnicodeError):
                raise ExchangeratesDevError(
                    "exchangerates.dev request not sent: the API key or a request value has characters "
                    "that cannot be sent. Check the API key for spaces or stray characters."
                ) from None
            except requests.RequestException as exc:
                if failures >= retries:
                    raise ExchangeratesDevError(f"exchangerates.dev request failed: {type(exc).__name__}") from None
                self._wait(failures, None)
                failures += 1
                continue
            status = response.status_code
            if status == 429 and rate_limited < burst_retries and not self._daily_quota_spent(response):
                # The API sends no Retry-After for its burst limit, which is a one-minute window.
                self._wait(None, response.headers.get("Retry-After"))
                rate_limited += 1
                continue
            if status >= 500 and failures < retries:
                self._wait(failures, response.headers.get("Retry-After"))
                failures += 1
                continue
            return self._unwrap(response)

    @staticmethod
    def _daily_quota_spent(response: requests.Response) -> bool:
        """A spent daily quota also returns 429, but waiting a minute will not help."""
        try:
            message = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            return False
        return isinstance(message, str) and "daily" in message.lower()

    @staticmethod
    def _wait(attempt: int | None, retry_after: str | None) -> None:
        """Sleep ``Retry-After`` seconds if given, else 60 s (attempt None) or 1, 2, 4... s."""
        default = _BURST_WAIT_SECONDS if attempt is None else 2.0**attempt
        try:
            seconds = float(retry_after) if retry_after is not None else default
        except ValueError:
            seconds = default
        if seconds != seconds:  # "nan"
            seconds = default
        time.sleep(max(0.0, min(seconds, _MAX_WAIT_SECONDS)))

    @staticmethod
    def _unwrap(response: requests.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ExchangeratesDevError(
                f"exchangerates.dev returned HTTP {response.status_code} with a reply that is not JSON."
            )
        if response.ok and body.get("success") is True and isinstance(body.get("data"), dict):
            return body["data"]
        raw_error = body.get("error")
        error: dict[str, Any] = raw_error if isinstance(raw_error, dict) else {}
        raise ExchangeratesDevError(
            f"exchangerates.dev HTTP {response.status_code} {error.get('code', 'error')}: "
            f"{error.get('message', 'no message in the reply')}"
        )
