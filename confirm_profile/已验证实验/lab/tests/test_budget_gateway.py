import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from blackbox_lab.gateway import GatewayError, TokenDance
from blackbox_lab.ledger import BudgetExceeded, Ledger


def test_atomic_reservations_and_uncertain_persistence(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = Ledger(path)
    def reserve():
        try:
            return ledger.reserve("pilot", "r", "target", "m", 6, run_limit=10)
        except BudgetExceeded:
            return None
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: reserve(), range(2)))
    ids = [x for x in results if x]
    assert len(ids) == 1
    ledger.uncertain(ids[0], "timeout")
    assert Ledger(path).snapshot()["reserved_micro"] == 6
    with pytest.raises(BudgetExceeded):
        reserve_id = ledger.reserve("pilot", "r", "target", "m", 5, run_limit=10)


def test_settlement_releases_only_unused_reservation(tmp_path):
    ledger = Ledger(tmp_path / "b.sqlite")
    i = ledger.reserve("pilot", "r", "target", "m", 100)
    ledger.settle(i, 20, {"id": "bill1"}, {"prompt_tokens": 5, "completion_tokens": 2})
    assert ledger.snapshot() == {"calls": 1, "settled_micro": 20, "reserved_micro": 0,
                                 "unsettled_calls": 0, "input_tokens": 5, "output_tokens": 2}
    j = ledger.reserve("pilot", "r", "target", "m", 100)
    with pytest.raises(RuntimeError, match="already assigned"):
        ledger.settle(j, 20, {"id": "bill1"})


def test_overrun_halts_future_calls(tmp_path):
    ledger = Ledger(tmp_path / "b.sqlite")
    i = ledger.reserve("pilot", "r", "target", "m", 10)
    with pytest.raises(BudgetExceeded):
        ledger.settle(i, 11, {"id": "bill"})
    assert ledger.snapshot()["settled_micro"] == 11
    with pytest.raises(BudgetExceeded):
        ledger.reserve("pilot", "r", "target", "m", 1)


def mocked_gateway(tmp_path, monkeypatch, provider="DeepSeek", timeout=False):
    monkeypatch.setenv("TOKENDANCE_API_KEY", "test-not-a-real-key")
    monkeypatch.setenv("TOKENDANCE_KEY_ID", "test-key-id")
    monkeypatch.setattr("blackbox_lab.gateway.time.sleep", lambda _: None)
    ledger = Ledger(tmp_path / "b.sqlite")
    g = TokenDance(ledger, "calibration", "test", tmp_path)
    state = {"posts": 0, "request": None}
    def transport(request):
        if request.method == "GET":
            if request.url.path.endswith('/user/balance'):
                return httpx.Response(200, json={"balance": {"balance": 100000000}})
            items = [] if state["posts"] == 0 else [{
                "id": "bill-1", "key_id": "test-key-id", "provider_name": provider,
                "endpoint_id": "endpoint-a", "pricing_version": 1, "trace_id": "trace-a",
                "model_id": "opaque-model-id", "cost": 1000,
            }]
            return httpx.Response(200, json={"items": items})
        state["posts"] += 1
        state["request"] = json.loads(request.content)
        if timeout:
            raise httpx.ReadTimeout("test timeout")
        return httpx.Response(200, json={"id": "reply-1", "model": "deepseek-flash",
              "usage": {"prompt_tokens": 10, "completion_tokens": 1},
              "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "OK"}}]})
    g.client.close()
    g.client = httpx.Client(transport=httpx.MockTransport(transport))
    return g, ledger, state


def test_route_is_pinned_and_billed(tmp_path, monkeypatch):
    g, ledger, state = mocked_gateway(tmp_path, monkeypatch)
    result = g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert result["message"]["content"] == "OK"
    assert state["request"]["provider"] == {"only": ["deepseek"], "order": ["deepseek"], "allow_fallbacks": False}
    assert "models" not in state["request"]
    assert state["request"]["thinking"] == {"type": "disabled"}
    assert ledger.snapshot()["settled_micro"] == 1000


def test_wrong_provider_is_paid_but_invalidates_campaign(tmp_path, monkeypatch):
    g, ledger, state = mocked_gateway(tmp_path, monkeypatch, provider="Unexpected")
    with pytest.raises(GatewayError, match="Provider"):
        g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert ledger.snapshot()["settled_micro"] == 1000
    with pytest.raises(GatewayError, match="invalidated"):
        g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert state["posts"] == 1


def test_timeout_keeps_reservation_and_prevents_retry(tmp_path, monkeypatch):
    g, ledger, state = mocked_gateway(tmp_path, monkeypatch, timeout=True)
    with pytest.raises(GatewayError):
        g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert ledger.snapshot()["unsettled_calls"] == 1
    with pytest.raises(GatewayError, match="Unsettled"):
        g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert state["posts"] == 1


def test_low_account_balance_stops_before_spending(tmp_path, monkeypatch):
    g, ledger, state = mocked_gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(g, "available_balance", lambda: 0)
    with pytest.raises(GatewayError, match="balance"):
        g.complete("deepseek-v4.1-flash-1017", [{"role": "user", "content": "OK"}], "test")
    assert ledger.snapshot()["calls"] == state["posts"] == 0


def test_response_snapshot_change_is_not_silent(tmp_path, monkeypatch):
    g, _, _ = mocked_gateway(tmp_path, monkeypatch)
    bill = {"provider_name": "DeepSeek", "endpoint_id": "a", "pricing_version": 1,
            "trace_id": "t", "model_id": "m"}
    g._identity("deepseek-v4.1-flash-1017", bill, {"model": "deepseek-flash"})
    with pytest.raises(GatewayError, match="changed"):
        g._identity("deepseek-v4.1-flash-1017", bill, {"model": "deepseek-v4.1-flash"})
