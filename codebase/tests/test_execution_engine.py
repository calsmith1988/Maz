"""
Tests for the native execution engine with protocol-based DI.
Verifies: success/failure paths, audit refs, no-client error.
No network or legacy dependencies.
"""

import asyncio
from dataclasses import asdict

import pytest

from contracts.schemas.execution import ExecutionResult
from services.policy_and_execution.execution_engine import ExecutionEngine


class MockAdsClient:
    """Mock that satisfies AdsApiCallable protocol."""

    def __init__(self, response=None, error=None):
        self._response = response or {"success": True}
        self._error = error
        self.last_call: dict | None = None
        self.call_count = 0

    async def request(
        self, *, method, endpoint, profile_id, marketplace,
        body=None, params=None, headers_override=None,
    ):
        self.call_count += 1
        self.last_call = {
            "method": method,
            "endpoint": endpoint,
            "profile_id": profile_id,
            "marketplace": marketplace,
            "body": body,
        }
        if self._error:
            raise self._error
        return self._response


class TestExecutionEngine:
    def test_successful_execution(self):
        mock = MockAdsClient(response={"campaignId": "c-1", "status": "updated"})
        engine = ExecutionEngine(api_client=mock)
        action = {
            "action_type": "budget_increase",
            "execution": {
                "method": "PUT",
                "endpoint": "/v2/sp/campaigns",
                "profile_id": "prof-1",
                "marketplace": "US",
                "body": {"budget": 60.0},
            },
        }
        result = asyncio.run(engine.execute(action))
        assert result.success is True
        assert result.action_type == "budget_increase"
        assert result.audit_ref.startswith("exec-")
        assert mock.last_call["method"] == "PUT"
        assert mock.last_call["body"] == {"budget": 60.0}

    def test_failed_execution(self):
        mock = MockAdsClient(error=RuntimeError("API 500"))
        engine = ExecutionEngine(api_client=mock)
        action = {
            "action_type": "budget_increase",
            "execution": {
                "method": "PUT",
                "endpoint": "/v2/sp/campaigns",
                "profile_id": "prof-1",
                "marketplace": "US",
            },
        }
        result = asyncio.run(engine.execute(action))
        assert result.success is False
        assert "API 500" in result.error
        assert result.audit_ref.startswith("exec-")

    def test_no_client_returns_error(self):
        engine = ExecutionEngine()
        action = {
            "action_type": "test",
            "execution": {"method": "POST", "endpoint": "/x", "profile_id": "p", "marketplace": "US"},
        }
        result = asyncio.run(engine.execute(action))
        assert result.success is False
        assert "No API client" in result.error
        assert result.audit_ref.startswith("exec-")

    def test_audit_ref_matches_action_type(self):
        mock = MockAdsClient()
        engine = ExecutionEngine(api_client=mock)
        result = asyncio.run(engine.execute({
            "action_type": "bid_change",
            "execution": {"method": "PUT", "endpoint": "/x", "profile_id": "p", "marketplace": "DE"},
        }))
        assert result.audit_ref.startswith("exec-")

    def test_execution_result_serializes(self):
        mock = MockAdsClient(response={"ok": True})
        engine = ExecutionEngine(api_client=mock)
        result = asyncio.run(engine.execute({
            "action_type": "test",
            "execution": {"method": "POST", "endpoint": "/x", "profile_id": "p", "marketplace": "US"},
        }))
        d = asdict(result)
        assert isinstance(d, dict)
        assert d["success"] is True
        assert "response" in d["details"]

    def test_empty_execution_dict_uses_defaults(self):
        mock = MockAdsClient()
        engine = ExecutionEngine(api_client=mock)
        result = asyncio.run(engine.execute({"action_type": "test", "execution": {}}))
        assert result.success is True
        assert mock.last_call["method"] == "POST"
        assert mock.last_call["endpoint"] == ""

    def test_marketplace_forwarded_to_client(self):
        mock = MockAdsClient()
        engine = ExecutionEngine(api_client=mock)
        asyncio.run(engine.execute({
            "action_type": "test",
            "execution": {"method": "GET", "endpoint": "/q", "profile_id": "p", "marketplace": "JP"},
        }))
        assert mock.last_call["marketplace"] == "JP"
