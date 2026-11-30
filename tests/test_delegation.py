import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine

import core.delegation as delegation


def test_default_provider_routing_uses_one_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")

    assert delegation.choose(None, "general") == ["openai"]
    assert delegation.choose(None, "research") == ["anthropic"]
    assert delegation.choose(None, "coding") == ["openai"]
    assert delegation.choose(None, "analysis") == ["gemini"]


def test_parallel_provider_selection_is_explicit(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")

    assert delegation.choose(["gemini", "anthropic"], "research") == ["gemini", "anthropic"]
    assert delegation.choose("openai", "general") == ["openai"]


def test_provider_selection_rejects_unconfigured_and_invalid(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with pytest.raises(HTTPException) as missing:
        delegation.choose(None, "general")
    assert missing.value.status_code == 503

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    with pytest.raises(HTTPException) as invalid:
        delegation.choose(["openai", "openai"], "general")
    assert invalid.value.status_code == 400


def test_source_links_are_deduplicated():
    result = delegation._append_sources(
        "Answer",
        [("Docs", "https://example.com/a"), ("Same URL", "https://example.com/a")],
    )
    assert result.count("https://example.com/a") == 1
    assert "### Sources" in result


def test_task_schema_initializes_and_worker_shuts_down(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        monkeypatch.setattr(delegation, "TASK_ENGINE", engine)
        monkeypatch.setattr(delegation, "_task_ready", False)
        monkeypatch.setattr(delegation, "_task_worker", None)

        await delegation.init_delegation()
        assert delegation.delegation_db_status() == "connected"
        async with engine.connect() as connection:
            tables = (await connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )).scalars().all()
        assert "kiemaen_delegated_tasks" in tables
        assert "kiemaen_task_events" in tables
        await delegation.shutdown_delegation()

    asyncio.run(run())


def test_queue_runs_provider_result_and_records_user_attestation(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        monkeypatch.setattr(delegation, "TASK_ENGINE", engine)
        monkeypatch.setattr(delegation, "_task_ready", False)
        monkeypatch.setattr(delegation, "_task_worker", None)
        monkeypatch.setattr(delegation, "_worker_stop", asyncio.Event())
        monkeypatch.setattr(delegation, "_worker_wake", asyncio.Event())
        monkeypatch.setenv("OPENAI_API_KEY", "test-openai")

        async def fake_provider(provider, prompt, kind):
            assert provider == "openai"
            assert "acceptance" in prompt
            return "Mocked deliverable; not a real external action.", "test-model"

        monkeypatch.setattr(delegation, "provider_call", fake_provider)
        await delegation.init_delegation()
        queued = await delegation.submit_task("account-a", "acceptance test task", "general", "openai")

        task = None
        for _ in range(80):
            await asyncio.sleep(0.025)
            task = await delegation.get_owned_task("account-a", queued["task_id"])
            if task and task["status"] == "awaiting_verification":
                break

        assert task is not None
        assert task["status"] == "awaiting_verification"
        assert task["result"]
        assert await delegation.get_owned_task("account-b", queued["task_id"]) is None

        verified, error = await delegation.verify_owned_task(
            "account-a", queued["task_id"], "Reviewed the mocked provider result and its limitations."
        )
        assert error is None
        assert verified["status"] == "verified_by_user"
        assert any(event["event"] == "user_attested" for event in verified["events"])
        await delegation.shutdown_delegation()

    asyncio.run(run())
