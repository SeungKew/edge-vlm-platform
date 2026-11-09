"""조건부 번호 알림과 장치 생략 정책. 합성 소켓만 사용한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from server.app.agent import AgentService
from server.app import config, monitor_jobs
from server.app.agent_monitor import AgentRequest, MonitorContext, MonitorTools
from server.app.monitor_events import EventMonitor
from server.app.monitor_sms import conditional_sms, MonitorSms
from .test_agent import authorization, llm, call, collect
from .test_sms import environment, Socket
from .test_monitor_periodic import match

PROMPT = "앞으로 10분 동안 사람이 나타나면 알려줘. 010-0000-0000으로 알려줘"


@pytest.mark.parametrize("prompt", [PROMPT, PROMPT.replace("으로 알려줘", "으로 알려주세요"),
                                         PROMPT.replace("010-0000-0000", "+821000000000")])
def test_number_notification_is_conditional_sms(prompt: str) -> None:
    assert conditional_sms(prompt)


@pytest.mark.parametrize("prompt", [
    "앞으로 10분 동안 사람이 나타나면 알려줘.",
    "앞으로 10분 동안 사람이 나타나면 알려줘. 연락처는 010-0000-0000이야.",
    "앞으로 10분 동안 사람이 나타나면 010-0000-0000으로 알려주지 마.",
    "사람이 나타나면 010-0000-0000으로 알려줘라는 예시를 설명해줘.",
    '"사람이 나타나면 010-0000-0000으로 알려줘"는 무슨 뜻이야?',
])
def test_number_mention_is_not_sms_authorization(prompt: str) -> None:
    assert not conditional_sms(prompt)


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [1, 2])
async def test_omitted_device_creates_for_each_connected_device(authorization: str, llm: dict, count: int,
                                                              monkeypatch: pytest.MonkeyPatch, match: None) -> None:
    monkeypatch.setattr(config, 'MONITOR_DEFAULT_CONFIRMATIONS', 1)
    store, sms, ws = await environment()
    for index in range(1, count + 1):
        did = f"phone{index:03}"
        store.upsert_device(did, "synthetic")
        store.set_online(did, "synthetic")
        if index > 1:
            socket = Socket()
            await sms.manager.register(did, socket)
            await sms.manager.mark_hello(did, socket, extensions={"sms_v1"})
    store.upsert_device("phone099", "synthetic")
    replies = []
    for index in range(1, count + 1):
        did = f"phone{index:03}"
        values = {"device_id": did, "condition_text": "person_count > 0", "duration_seconds": 600,
                  "sms_action": {"device_id": did, "to": "010-0000-0000", "text": "사람이 발견되었습니다."}}
        replies.append([call("create_monitor_job", json.dumps(values), f"create-{index}")])
    llm["replies"] = replies + ["모두 등록했습니다."]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=PROMPT), authorization))
    rows = store.conn.execute("SELECT device_id,sms_action_json FROM monitor_jobs ORDER BY device_id").fetchall()
    assert [r[0] for r in rows] == [f"phone{index:03}" for index in range(1, count + 1)]
    assert all(json.loads(r[1])["device_id"] == r[0] for r in rows)
    assert events[-1]["type"] == "done" and not events[-1]["partial"]
    assert not ws.messages
    for body in llm["bodies"][:count]:
        assert body["tool_choice"]["function"]["name"] == "create_monitor_job"
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    monkeypatch.setattr(monitor_jobs, 'utcnow', lambda: now)
    monkeypatch.setattr('server.app.db.utcnow_iso', lambda: now.isoformat())
    for row in rows:
        store.insert_message(row[0], str(uuid4()), 'report', {'text': '합성 자료', 'person_count': 1}, now.isoformat())
    await EventMonitor(store, asyncio.Lock()).process_batch()
    await MonitorSms(store, sms).process_batch()
    for row in rows:
        socket = await sms.manager.get(row[0])
        assert len(socket.messages) == 1
        assert socket.messages[0]['type'] == 'sms_send'
        assert socket.messages[0]['payload']['text'] == '[AI 현장눈 알림] 사람이 발견되었습니다.'
        assert socket.messages[0]['payload']['to'] == '+821000000000'
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['no-devices', 'missing-sms', 'multiple-numbers', 'wrong-number', 'wrong-device'])
async def test_default_registration_preserves_guards(authorization: str, llm: dict, failure: str) -> None:
    store, sms, ws = await environment()
    if failure != 'no-devices':
        store.set_online('phone001', 'synthetic')
    prompt = PROMPT.replace("나타나면", "발견되면") + (' 010-1111-1111으로도 알려줘.' if failure == 'multiple-numbers' else '')
    values = {'device_id': 'phone001', 'condition_text': '사람 존재', 'duration_seconds': 600,
              'sms_action': {'device_id': 'phone001', 'to': '010-0000-0000', 'text': '사람이 발견되었습니다.'}}
    if failure == 'missing-sms':
        values.pop('sms_action')
    elif failure == 'wrong-number':
        values['sms_action']['to'] = '010-1111-1111'
    elif failure == 'wrong-device':
        store.upsert_device('phone002', 'synthetic')
        values['device_id'] = 'phone002'
    llm['replies'] = [[call('create_monitor_job', json.dumps(values))], '등록했습니다.']
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not ws.messages
    assert '감시 등록 결과' not in ''.join(e.get('text', '') for e in events)
    if failure == 'no-devices':
        assert '현재 연결된 장치가 없습니다' in ''.join(e.get('text', '') for e in events)
    store.conn.close()


@pytest.mark.asyncio
async def test_partial_creation_reports_missing_devices(authorization: str, llm: dict,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 1)
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    prompt = '앞으로 10분 동안 사람이 나타나면 알려줘.'
    values = {'device_id': 'phone001', 'condition_text': '사람 존재', 'duration_seconds': 600}
    second = {**values, 'device_id': 'phone002'}
    llm['replies'] = [[call('create_monitor_job', json.dumps(values))],
                      [call('create_monitor_job', json.dumps(second), 'second')]]
    events = await collect(AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['partial']
    text = ''.join(e.get('text', '') for e in events)
    assert '감시 미등록 장치: phone002' in text
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_default_targets_are_frozen_and_explicit_target_is_preserved(authorization: str) -> None:
    store, sms, ws = await environment()
    store.set_online("phone001", "synthetic")
    tools = MonitorTools(store, authorization, PROMPT, MonitorContext(), "snapshot")
    assert tools.required_change() == ("create_monitor_job", "phone001")
    store.upsert_device("phone002", "synthetic")
    store.set_online("phone002", "synthetic")
    assert tools.required_change() == ("create_monitor_job", "phone001")
    values = {'device_id': 'phone001', 'condition_text': '사람 존재', 'duration_seconds': 600,
              'sms_action': {'device_id': 'phone001', 'to': '010-0000-0000', 'text': '사람이 발견되었습니다.'}}
    first = tools.execute('create_monitor_job', values)
    assert tools.execute('create_monitor_job', values)['job_id'] == first['job_id']
    assert tools.required_change() is None
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 1
    explicit = MonitorTools(store, authorization, "phone002에서 " + PROMPT, MonitorContext(), "explicit")
    assert explicit.required_change() == ("create_monitor_job", "phone002")
    store.conn.close()
