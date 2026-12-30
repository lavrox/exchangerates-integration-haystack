import pytest
import requests
from haystack import Pipeline
from haystack.utils import Secret

from haystack_integrations.tools.exchangerates_dev import (
    ExchangeratesDevConverter,
    ExchangeratesDevRates,
    ExchangeratesDevTimeSeries,
)
from haystack_integrations.tools.exchangerates_dev._client import ExchangeratesDevError, amount_text, normalise_symbols
from tests.conftest import KEY

API = "https://api.exchangerates.dev"


def ok(data):
    return {"json": {"success": True, "data": data}}


def err(status, code, message):
    return {"status_code": status, "json": {"success": False, "error": {"code": code, "message": message}}}


def test_rates_latest_sends_key_in_header(requests_mock):
    m = requests_mock.get(
        f"{API}/v1/rates/latest/USD", **ok({"base": "USD", "as_of": "2026-12-22T00:00:00Z", "rates": {"EUR": 0.9}})
    )
    out = ExchangeratesDevRates().run(base_currency="usd", symbols=["eur", "gbp"])
    assert out == {"base": "USD", "as_of": "2026-12-22T00:00:00Z", "rates": {"EUR": 0.9}, "fallback_dates": {}}
    assert m.last_request.headers["X-API-Key"] == KEY
    assert KEY not in m.last_request.url
    assert m.last_request.qs == {"symbols": ["eur,gbp"], "decimal_places": ["12"]}


def test_rates_historical_keeps_fallback_dates(requests_mock):
    requests_mock.get(
        f"{API}/v1/rates/historical/USD/2026-12-20",
        **ok(
            {
                "base": "USD",
                "as_of": "2026-12-20T00:00:00Z",
                "rates": {"EUR": 0.93},
                "fallback_dates": {"EUR": "2026-12-18"},
            }
        ),
    )
    out = ExchangeratesDevRates().run(base_currency="USD", symbols=["EUR"], date="2026-12-20")
    assert out["fallback_dates"] == {"EUR": "2026-12-18"}


def test_rates_without_symbols_sends_none(requests_mock):
    m = requests_mock.get(f"{API}/v1/rates/latest/USD", **ok({"rates": {}}))
    ExchangeratesDevRates().run(base_currency="USD")
    assert m.last_request.qs == {"decimal_places": ["12"]}


def test_low_value_base_keeps_its_digits(requests_mock):
    # Without decimal_places the API rounds this rate to 0.000001, almost double the real one.
    requests_mock.get(f"{API}/v1/rates/latest/IRR", **ok({"rates": {"USD": 0.000001}}))
    requests_mock.get(f"{API}/v1/rates/latest/IRR?decimal_places=12", **ok({"rates": {"USD": 0.000000512292}}))
    out = ExchangeratesDevRates().run(base_currency="IRR", symbols=["USD"])
    assert out["rates"] == {"USD": 0.000000512292}


def test_converter(requests_mock):
    m = requests_mock.get(
        f"{API}/v1/convert/USD/EUR/100",
        **ok({"from": "USD", "to": "EUR", "amount": 100, "rate": 0.9355, "result": 93.55, "as_of": "d"}),
    )
    out = ExchangeratesDevConverter().run(amount=100, from_currency="usd", to_currency="eur")
    assert out == {"result": 93.55, "rate": 0.9355, "as_of": "d", "fallback_dates": {}}
    assert m.last_request.qs == {"decimal_places": ["12"]}


def test_converter_with_date_and_large_fractional_amount(requests_mock):
    m = requests_mock.get(f"{API}/v1/convert/USD/EUR/1234567.5", **ok({"rate": 1, "result": 1, "as_of": "d"}))
    ExchangeratesDevConverter().run(amount=1234567.5, from_currency="USD", to_currency="EUR", date="2026-12-18")
    assert m.last_request.qs == {"date": ["2026-12-18"], "decimal_places": ["12"]}


@pytest.mark.parametrize(
    "value,text",
    [
        (100, "100"),
        (100.0, "100"),
        (12.5, "12.5"),
        (1234567.5, "1234567.5"),
        (1e21, "1000000000000000000000"),
        (0.0000001, "0.0000001"),
        ("42", "42"),
    ],
)
def test_amount_text(value, text):
    assert amount_text(value) == text


def test_amount_text_rejects_text():
    with pytest.raises(ExchangeratesDevError, match="not an amount"):
        amount_text("lots")


def test_timeseries(requests_mock):
    m = requests_mock.get(
        f"{API}/v1/rates/timeseries/USD", **ok({"base": "USD", "rates": {"2026-12-17": {"EUR": 0.93}}})
    )
    out = ExchangeratesDevTimeSeries().run(
        base_currency="USD", symbols=["eur"], from_date="2026-12-17", to_date="2026-12-18"
    )
    assert out["rates"] == {"2026-12-17": {"EUR": 0.93}}
    assert m.last_request.qs == {
        "start_date": ["2026-12-17"],
        "end_date": ["2026-12-18"],
        "symbols": ["eur"],
        "decimal_places": ["12"],
    }


@pytest.mark.parametrize("symbols", [[], [""], [f"C{i:02d}" for i in range(11)]])
def test_timeseries_checks_symbol_count_before_calling(requests_mock, symbols):
    with pytest.raises(ValueError, match="1 to 10"):
        ExchangeratesDevTimeSeries().run(base_currency="USD", symbols=symbols, from_date="a", to_date="b")
    assert requests_mock.call_count == 0


def test_api_error_has_code_and_message_not_key(requests_mock):
    requests_mock.get(
        f"{API}/v1/rates/latest/USD", **err(400, "invalid_asset", "The requested currency asset ZZZ is not supported.")
    )
    with pytest.raises(ExchangeratesDevError) as e:
        ExchangeratesDevRates().run(base_currency="USD", symbols=["ZZZ"])
    assert "HTTP 400 invalid_asset" in str(e.value) and KEY not in str(e.value)
    assert requests_mock.call_count == 1


def test_retries_429_and_5xx_then_succeeds(requests_mock, monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    requests_mock.get(
        f"{API}/v1/rates/latest/USD",
        [
            {"status_code": 429, "headers": {"Retry-After": "3"}, "json": {}},
            {"status_code": 503, "text": "x"},
            {"status_code": 200, "json": {"success": True, "data": {"rates": {"EUR": 1}}}},
        ],
    )
    assert ExchangeratesDevRates().run(base_currency="USD")["rates"] == {"EUR": 1}
    assert waits == [3.0, 1.0]


def test_gives_up_and_caps_wait(requests_mock, monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    requests_mock.get(
        f"{API}/v1/rates/latest/USD",
        status_code=429,
        headers={"Retry-After": "99999"},
        json={"success": False, "error": {"code": "rate_limit_exceeded", "message": "slow"}},
    )
    with pytest.raises(ExchangeratesDevError, match="429 rate_limit_exceeded"):
        ExchangeratesDevRates(max_retries=2).run(base_currency="USD")
    assert requests_mock.call_count == 3 and waits == [60.0, 60.0]


def test_network_error_hides_key_and_url(requests_mock):
    requests_mock.get(f"{API}/v1/rates/latest/USD", exc=requests.ConnectionError(f"boom {KEY}"))
    with pytest.raises(ExchangeratesDevError) as e:
        ExchangeratesDevRates(max_retries=1).run(base_currency="USD")
    assert KEY not in str(e.value) and "ConnectionError" in str(e.value)


def test_non_json_reply(requests_mock):
    requests_mock.get(f"{API}/v1/rates/latest/USD", text="<html>")
    with pytest.raises(ExchangeratesDevError, match="not JSON"):
        ExchangeratesDevRates().run(base_currency="USD")


def test_missing_key_message(monkeypatch):
    monkeypatch.delenv("EXCHANGERATES_API_KEY")
    with pytest.raises(ValueError, match="EXCHANGERATES_API_KEY"):
        ExchangeratesDevRates().run(base_currency="USD")


def test_explicit_secret_wins(requests_mock, monkeypatch):
    monkeypatch.setenv("MY_FX_KEY", "other-key")
    m = requests_mock.get(f"{API}/v1/rates/latest/USD", **ok({"rates": {}}))
    ExchangeratesDevRates(api_key=Secret.from_env_var("MY_FX_KEY")).run(base_currency="USD")
    assert m.last_request.headers["X-API-Key"] == "other-key"


def test_serialisation_round_trip_keeps_secret_out(requests_mock):
    comp = ExchangeratesDevRates(timeout=5, max_retries=1)
    data = comp.to_dict()
    assert KEY not in str(data)
    assert data["init_parameters"]["api_key"] == {
        "type": "env_var",
        "env_vars": ["EXCHANGERATES_API_KEY"],
        "strict": True,
    }
    again = ExchangeratesDevRates.from_dict(data)
    assert (again.timeout, again.max_retries) == (5, 1)


def test_works_in_a_pipeline(requests_mock):
    requests_mock.get(f"{API}/v1/convert/USD/EUR/10", **ok({"rate": 0.9, "result": 9.0, "as_of": "d"}))
    p = Pipeline()
    p.add_component("convert", ExchangeratesDevConverter())
    out = p.run({"convert": {"amount": 10, "from_currency": "USD", "to_currency": "EUR"}})
    assert out["convert"]["result"] == 9.0
    restored = Pipeline.loads(p.dumps())
    assert (
        restored.run({"convert": {"amount": 10, "from_currency": "USD", "to_currency": "EUR"}})["convert"]["result"]
        == 9.0
    )


def test_normalise_symbols():
    assert normalise_symbols("eur, gbp") == "EUR,GBP"
    assert normalise_symbols([" eur", "GBP "]) == "EUR,GBP"
    assert normalise_symbols([]) is None and normalise_symbols(None) is None


def test_429_without_retry_after_waits_a_minute_and_retries_at_most_twice(requests_mock, monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    body = {
        "success": False,
        "error": {
            "code": "rate_limit_exceeded",
            "message": "Burst rate limit exceeded. Slow down and retry in a minute.",
        },
    }
    requests_mock.get(f"{API}/v1/rates/latest/USD", status_code=429, json=body)
    with pytest.raises(ExchangeratesDevError, match="429 rate_limit_exceeded"):
        ExchangeratesDevRates(max_retries=5).run(base_currency="USD")
    assert requests_mock.call_count == 3 and waits == [60.0, 60.0]


def test_spent_daily_quota_is_not_retried(requests_mock, monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    body = {
        "success": False,
        "error": {
            "code": "rate_limit_exceeded",
            "message": "Daily request quota exceeded. Try again tomorrow or upgrade your plan.",
        },
    }
    requests_mock.get(f"{API}/v1/rates/latest/USD", status_code=429, json=body)
    with pytest.raises(ExchangeratesDevError, match="Daily request quota"):
        ExchangeratesDevRates().run(base_currency="USD")
    assert requests_mock.call_count == 1 and waits == []


@pytest.mark.parametrize("status", [500, 501, 502, 503, 504, 520, 522, 524])
def test_every_5xx_is_retried(requests_mock, status):
    requests_mock.get(
        f"{API}/v1/rates/latest/USD",
        [{"status_code": status, "text": "x"}, {"status_code": 200, "json": {"success": True, "data": {"rates": {}}}}],
    )
    ExchangeratesDevRates().run(base_currency="USD")
    assert requests_mock.call_count == 2


def test_redirects_are_not_followed_so_the_key_stays_on_our_host(requests_mock):
    requests_mock.get(
        f"{API}/v1/rates/latest/USD", status_code=302, headers={"Location": "https://evil.example/x"}, text=""
    )
    other = requests_mock.get("https://evil.example/x", json={"success": True, "data": {}})
    with pytest.raises(ExchangeratesDevError, match="302"):
        ExchangeratesDevRates().run(base_currency="USD")
    assert other.call_count == 0


def test_path_values_are_encoded(requests_mock):
    import re

    m = requests_mock.get(re.compile(r"https://api\.exchangerates\.dev/v1/convert/.*"), **ok({"result": 1, "rate": 1}))
    ExchangeratesDevConverter().run(amount=5, from_currency="U/SD?x=1", to_currency="EUR")
    assert m.last_request.qs == {"decimal_places": ["12"]}
    assert m.last_request.path.count("/") == 5  # nothing smuggled into the path


def test_non_numeric_amount_is_refused_before_calling(requests_mock):
    with pytest.raises(ExchangeratesDevError, match="not an amount"):
        ExchangeratesDevConverter().run(amount="1,000/7?x=1", from_currency="USD", to_currency="EUR")
    assert requests_mock.call_count == 0


def test_key_whitespace_is_trimmed(monkeypatch, requests_mock):
    monkeypatch.setenv("EXCHANGERATES_API_KEY", f" {KEY}\n")
    m = requests_mock.get(f"{API}/v1/rates/latest/USD", **ok({"rates": {}}))
    ExchangeratesDevRates().run(base_currency="USD")
    assert m.last_request.headers["X-API-Key"] == KEY


def test_unsendable_key_fails_at_once_without_leaking_it(monkeypatch):
    monkeypatch.setenv("EXCHANGERATES_API_KEY", "key\u201cwith-curly-quote")
    with pytest.raises(ExchangeratesDevError, match="stray characters") as e:
        ExchangeratesDevRates().run(base_currency="USD")
    assert "with-curly" not in str(e.value)


def test_converter_passes_fallback_dates_on(requests_mock):
    requests_mock.get(
        f"{API}/v1/convert/USD/EUR/10",
        **ok({"rate": 0.93, "result": 9.3, "as_of": "2026-12-20T00:00:00Z", "fallback_dates": {"to": "2026-12-18"}}),
    )
    out = ExchangeratesDevConverter().run(amount=10, from_currency="USD", to_currency="EUR", date="2026-12-20")
    assert out["fallback_dates"] == {"to": "2026-12-18"}


def test_error_class_is_exported():
    from haystack_integrations.tools.exchangerates_dev import ExchangeratesDevError as Exported

    assert Exported is ExchangeratesDevError


def test_none_in_symbols_is_skipped():
    assert normalise_symbols(["EUR", None, " gbp "]) == "EUR,GBP"


@pytest.mark.parametrize("value", ["", " ", ".", ".."])
def test_empty_and_dot_segments_are_refused(requests_mock, value):
    with pytest.raises(ExchangeratesDevError, match="not a valid"):
        ExchangeratesDevConverter().run(amount=5, from_currency=value, to_currency="EUR")
    assert requests_mock.call_count == 0


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", float("nan"), float("inf"), "1e999999999", "9" * 41, 1e31])
def test_non_finite_or_absurd_amounts_are_refused(value):
    with pytest.raises(ExchangeratesDevError, match="not an amount"):
        amount_text(value)


def test_retry_after_nan_falls_back_to_the_default_wait(requests_mock, monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    requests_mock.get(
        f"{API}/v1/rates/latest/USD",
        [
            {"status_code": 429, "headers": {"Retry-After": "nan"}, "json": {}},
            {"status_code": 200, "json": {"success": True, "data": {"rates": {}}}},
        ],
    )
    ExchangeratesDevRates().run(base_currency="USD")
    assert waits == [60.0]


def test_key_with_a_line_break_inside_never_enters_an_exception_chain(monkeypatch):
    monkeypatch.setenv("EXCHANGERATES_API_KEY", "abc\ndef-secret-part")
    with pytest.raises(ExchangeratesDevError) as e:
        ExchangeratesDevRates().run(base_currency="USD")
    chain = repr(e.value) + repr(e.value.__context__) + repr(e.value.__cause__)
    assert "secret-part" not in chain
