"""E-05: authenticated, period-bounded local LLM analysis with real SDK transport."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime

import httpx
import pytest
from openai import AsyncOpenAI

from .conftest import DEVICE_ID, good_report


@pytest.fixture()
def llm(monkeypatch) -> dict:
    from server.app import analysis, config

    state = {"requests": [], "status": 200, "period": {
        "start": "2026-10-28T15:00:00+09:00", "end": "2026-10-28T18:00:00+09:00"},
        "answer": "15시에는 1명, 17시에는 3명으로 증가했습니다.", "finish": "stop"}
    monkeypatch.setattr(config, "LOCAL_LLM_API_KEY", "test-only-key")
    monkeypatch.setattr(analysis, "local_now", lambda tz: datetime(2026, 10, 29, 12, tzinfo=tz))

    def handle(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        if state.get("transport_error"):
            raise state["transport_error"]("private details", request=request)
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"error": {"message": "secret upstream details"}})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": state.get("model", config.LOCAL_LLM_MODEL)}]})
        body = json.loads(request.content)
        assert body["model"] == config.LOCAL_LLM_MODEL
        if not body.get("stream"):
            return httpx.Response(200, json={"id": "period", "object": "chat.completion", "created": 0,
                "model": body["model"], "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(state["period"])}}]})
        chunks = []
        for text, finish in [(state["answer"], None), ("", state["finish"])]:
            chunks.append("data: " + json.dumps({"id": "answer", "object": "chat.completion.chunk",
                "created": 0, "model": body["model"], "choices": [{"index": 0,
                "delta": {"content": text}, "finish_reason": finish}]}) + "\n\n")
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content="".join(chunks) + "data: [DONE]\n\n")

    def client() -> AsyncOpenAI:
        return AsyncOpenAI(api_key="test-only-key", base_url="http://llm.test/v1", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)))

    monkeypatch.setattr(analysis, "new_client", client)
    return state


def seed_at(setup: dict, when: str, text: str, type_: str = "report") -> None:
    db = setup["main"].db
    message_id = str(uuid.uuid4())
    assert db.insert_message(DEVICE_ID, message_id, type_, good_report(text), when)
    with db.conn:
        db.conn.execute("UPDATE messages SET received_at=? WHERE message_id=?", (when, message_id))


def events(response: httpx.Response) -> list[dict]:
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def ask(setup: dict, prompt: str = "어제 오후 3시부터 6시까지 무슨 변화가 있었어?") -> httpx.Response:
    return setup["client"].post("/api/v1/analysis", headers=setup["headers"],
        json={"prompt": prompt, "timezone": "Asia/Seoul"})


def test_analysis_auth_and_validation(setup, llm) -> None:
    c = setup["client"]
    assert c.post("/api/v1/analysis", json={"prompt": "어제"}).status_code == 401
    for body in ({"prompt": " "}, {"prompt": "x" * 2001}, {"prompt": "어제", "timezone": "bad/zone"}):
        assert c.post("/api/v1/analysis", headers=setup["headers"], json=body).status_code == 422
    assert not llm["requests"]


def test_analysis_period_boundaries_and_stream(setup, llm) -> None:
    seed_at(setup, "2026-10-28T05:59:59+00:00", "before")
    seed_at(setup, "2026-10-28T15:00:00+09:00", "15시 작업자 1명")
    seed_at(setup, "2026-10-28T08:00:00+00:00", "17시 작업자 3명", "event")
    seed_at(setup, "2026-10-28T09:00:00+00:00", "after")
    result = events(ask(setup))
    meta = next(event for event in result if event["type"] == "meta")
    assert meta["count"] == 2
    assert meta["start"] == llm["period"]["start"]
    assert "".join(event["text"] for event in result if event["type"] == "delta") == llm["answer"]
    assert result[-1]["type"] == "done"
    requests = llm["requests"]
    assert requests[0].url.path == "/v1/models"
    period_prompt = json.loads(requests[1].content)["messages"]
    assert "2026-10-29" in json.dumps(period_prompt)
    content = json.loads(requests[2].content)["messages"][-1]["content"]
    data = json.loads(content)
    assert [r["text"] for r in data["records"]] == ["15시 작업자 1명", "17시 작업자 3명"]


def test_analysis_reads_beyond_visible_fifty(setup, llm) -> None:
    for index in range(65):
        seed_at(setup, "2026-10-28T06:30:00+00:00", f"item-{index}")
    meta = next(event for event in events(ask(setup)) if event["type"] == "meta")
    assert meta["count"] == 65


def test_last_hour_summary_uses_reports_and_events_with_exclusive_end(setup: dict, llm: dict) -> None:
    # 기간 해석은 모의 응답이며 실제 DB 추출과 요약 입력을 검증한다.
    llm['period'] = {'start': '2026-10-29T11:00:00+09:00', 'end': '2026-10-29T12:00:00+09:00'}
    seed_at(setup, '2026-10-29T10:59:59+09:00', '범위 이전')
    seed_at(setup, '2026-10-29T11:00:00+09:00', '작업자 1명')
    seed_at(setup, '2026-10-29T11:45:00+09:00', '작업자 3명', 'event')
    seed_at(setup, '2026-10-29T12:00:00+09:00', '범위 이후')
    result = events(ask(setup, '1시간 동안 일어난 일을 요약해줘'))
    assert result[-1]['type'] == 'done'
    meta = next(event for event in result if event['type'] == 'meta')
    assert meta['count'] == 2
    assert (meta['start'], meta['end']) == (llm['period']['start'], llm['period']['end'])
    data = json.loads(json.loads(llm['requests'][-1].content)['messages'][-1]['content'])
    assert [record['text'] for record in data['records']] == ['작업자 1명', '작업자 3명']


def test_analysis_no_records_skips_answer_call(setup, llm) -> None:
    result = events(ask(setup))
    assert next(event for event in result if event["type"] == "meta")["count"] == 0
    assert any("없습니다" in event.get("text", "") for event in result)
    assert len(llm["requests"]) == 2
    assert result[-1]["type"] == "done"


@pytest.mark.parametrize("period", [None, {"start": "bad", "end": "bad"},
    {"start": "2026-10-28T15:00:00", "end": "2026-10-28T18:00:00"},
    {"start": "2026-10-28T18:00:00+09:00", "end": "2026-10-28T15:00:00+09:00"}])
def test_analysis_invalid_period(setup, llm, period) -> None:
    llm["period"] = period
    result = events(ask(setup))
    assert result[-1]["code"] == "INVALID_PERIOD"
    assert len(llm["requests"]) == 2


@pytest.mark.parametrize("status,code", [(401, "LLM_AUTH_FAILED"), (403, "LLM_AUTH_FAILED"),
    (429, "LLM_BUSY"), (503, "LLM_UNAVAILABLE")])
def test_analysis_upstream_errors_are_safe(setup, llm, status, code, caplog) -> None:
    llm["status"] = status
    response = ask(setup)
    assert events(response)[-1]["code"] == code
    assert "secret upstream details" not in response.text + caplog.text
    assert "test-only-key" not in response.text + caplog.text


def test_analysis_configuration_missing(setup, llm, monkeypatch) -> None:
    from server.app import config
    monkeypatch.setattr(config, "LOCAL_LLM_API_KEY", "")
    assert ask(setup).status_code == 503
    assert not llm["requests"]


@pytest.mark.parametrize("setting,value", [("MAX_REPORTS", 1), ("LOCAL_LLM_MAX_CONTEXT_BYTES", 10)])
def test_analysis_never_silently_truncates_records(setup, llm, monkeypatch, setting, value) -> None:
    from server.app import analysis, config
    monkeypatch.setattr(analysis if setting == "MAX_REPORTS" else config, setting, value)
    seed_at(setup, "2026-10-28T06:30:00+00:00", "first record")
    seed_at(setup, "2026-10-28T07:30:00+00:00", "second record")
    assert events(ask(setup))[-1]["code"] == "TOO_MUCH_DATA"
    assert len(llm["requests"]) == 2


def test_analysis_incomplete_answer_is_not_success(setup, llm) -> None:
    seed_at(setup, "2026-10-28T06:30:00+00:00", "report")
    llm["finish"] = "length"
    result = events(ask(setup))
    assert result[-1]["type"] == "error"
    assert result[-1]["code"] == "LLM_INCOMPLETE"


@pytest.mark.parametrize("failure,code", [(httpx.ReadTimeout, "LLM_TIMEOUT"),
                                          (httpx.ConnectError, "LLM_UNAVAILABLE")])
def test_analysis_transport_failures(setup, llm, failure, code) -> None:
    llm["transport_error"] = failure
    response = ask(setup)
    assert events(response)[-1]["code"] == code
    assert "private details" not in response.text


def test_analysis_required_model_missing(setup, llm) -> None:
    llm["model"] = "different-model"
    assert events(ask(setup))[-1]["code"] == "LLM_MODEL_MISSING"
    assert len(llm["requests"]) == 1


def test_analysis_switches_model_and_server_options(setup, llm, monkeypatch, tmp_path) -> None:
    from server.app import config
    from server.app.llm_config import load_llm_settings
    path = tmp_path / "other-llm.json"
    path.write_text(json.dumps({"llm": {"base_url": "http://another-server:9001/v1",
        "model": "another-local-model", "max_tokens": 1024, "period_max_tokens": 256,
        "json_mode": False, "extra_body": {}}}))
    settings = load_llm_settings(path)
    for field, value in {"LOCAL_LLM_MODEL": settings.model, "LOCAL_LLM_MAX_TOKENS": settings.max_tokens,
            "LOCAL_LLM_PERIOD_MAX_TOKENS": settings.period_max_tokens,
            "LOCAL_LLM_JSON_MODE": settings.json_mode, "LOCAL_LLM_EXTRA_BODY": settings.extra_body}.items():
        monkeypatch.setattr(config, field, value)
    llm["model"] = settings.model
    seed_at(setup, "2026-10-28T06:30:00+00:00", "report")
    assert events(ask(setup))[-1]["type"] == "done"
    period, answer = [json.loads(request.content) for request in llm["requests"][1:]]
    assert period["model"] == answer["model"] == "another-local-model"
    assert period["max_tokens"] == 256 and answer["max_tokens"] == 1024
    assert "response_format" not in period
    assert "chat_template_kwargs" not in period and "chat_template_kwargs" not in answer


def test_bad_llm_config_preserves_device_features(setup, llm, monkeypatch) -> None:
    from server.app import config
    monkeypatch.setattr(config, "LOCAL_LLM_CONFIG_ERROR", True)
    assert ask(setup).status_code == 503
    assert setup["client"].get("/health").status_code == 200
    assert setup["client"].get("/api/v1/devices", headers=setup["headers"]).status_code == 200
    assert not llm["requests"]


def test_llm_config_not_served_to_browser(setup) -> None:
    assert setup["client"].get("/config.json").status_code == 404
    assert setup["client"].get("/static/config.json").status_code == 404


@pytest.mark.asyncio
async def test_sdk_client_uses_configured_endpoint_and_key(monkeypatch) -> None:
    from server.app import analysis, config
    monkeypatch.setattr(config, "LOCAL_LLM_BASE_URL", "http://127.0.0.1:9020/v1")
    monkeypatch.setattr(config, "LOCAL_LLM_API_KEY", "test-only-key")
    monkeypatch.setattr(config, "LOCAL_LLM_TIMEOUT_SEC", 75)
    async with analysis.new_client() as client:
        assert str(client.base_url) == "http://127.0.0.1:9020/v1/"
        assert client.api_key == "test-only-key"
        assert client.timeout.read == 75


@pytest.mark.parametrize("url", ["", "http://[", "https://api.openai.com/v1"])
def test_analysis_never_falls_back_to_public_api(setup, llm, monkeypatch, url) -> None:
    from server.app import config
    monkeypatch.setattr(config, "LOCAL_LLM_BASE_URL", url)
    assert ask(setup).status_code == 503
    assert not llm["requests"]


@pytest.mark.asyncio
async def test_analysis_cancel_releases_slot(setup, llm) -> None:
    from server.app.analysis import AnalysisRequest, AnalysisService
    seed_at(setup, "2026-10-28T06:30:00+00:00", "report")
    service = AnalysisService()
    stream = service.events(setup["main"].db, AnalysisRequest(prompt="어제"))
    async for line in stream:
        if json.loads(line[6:])["type"] == "delta":
            assert service.lock.locked()
            break
    await stream.aclose()
    assert not service.lock.locked()
    result = [json.loads(line[6:]) async for line in service.events(
        setup["main"].db, AnalysisRequest(prompt="어제"))]
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_analysis_queue_has_deadline(setup, llm, monkeypatch) -> None:
    from server.app import config
    from server.app.analysis import AnalysisRequest, AnalysisService
    service = AnalysisService()
    monkeypatch.setattr(config, "LOCAL_LLM_TIMEOUT_SEC", 0.01)
    await service.lock.acquire()
    try:
        result = [json.loads(line[6:]) async for line in service.events(
            setup["main"].db, AnalysisRequest(prompt="어제"))]
        assert result[-1]["code"] == "LLM_TIMEOUT"
        assert not llm["requests"]
    finally:
        service.lock.release()


@pytest.mark.asyncio
async def test_analysis_concurrent_requests_wait_for_slot(setup, llm) -> None:
    from server.app.analysis import AnalysisRequest, AnalysisService
    service = AnalysisService()
    await service.lock.acquire()
    stream = service.events(setup["main"].db, AnalysisRequest(prompt="어제"))
    await anext(stream)
    waiting = json.loads((await anext(stream))[6:])
    assert "기다리고" in waiting["text"]
    assert not llm["requests"]
    task = asyncio.create_task(anext(stream))
    await asyncio.sleep(0)
    assert not task.done()
    service.lock.release()
    await task
    await stream.aclose()
    assert not service.lock.locked()


def test_today_analysis_uses_local_calendar_day(setup: dict, llm: dict) -> None:
    seed_at(setup, '2026-10-28T14:59:59+00:00', '어제 수신')
    seed_at(setup, '2026-10-28T15:00:00+00:00', '오늘 자정 수신')
    seed_at(setup, '2026-10-29T15:00:00+00:00', '내일 수신')
    result = events(ask(setup, '오늘 특이사항 50자 내로 요약해'))
    meta = next(item for item in result if item['type'] == 'meta')
    assert meta['start'] == '2026-10-29T00:00:00+09:00'
    assert meta['end'] == '2026-10-30T00:00:00+09:00'
    assert meta['count'] == 1
    answer_request = json.loads(llm['requests'][-1].content)
    records = json.loads(answer_request['messages'][-1]['content'])['records']
    assert [record['text'] for record in records] == ['오늘 자정 수신']
