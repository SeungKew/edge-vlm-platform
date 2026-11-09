"""감시 기간을 생략하면 기본24시간, 명시 값은 우선한다."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from server.app import config
from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest, MonitorContext, MonitorTools
from server.app.db import Database
from server.app.monitor_jobs import MonitorCreate, MonitorService, utcnow
from server.app.runtime_settings import MonitorDefaults
from .test_agent import authorization, llm, call, collect
from .test_sms import environment
from pydantic import ValidationError


def test_policy_defaults_and_missing_api_period_are_24_hours() -> None:
    assert MonitorDefaults().duration_seconds == 86400
    request = MonitorCreate(device_id='phone001', condition_text='통로에 장애물', mode='event_driven')
    assert request.duration_seconds == 86400


@pytest.mark.asyncio
@pytest.mark.parametrize('model_period', [None, 3600])
async def test_agent_uses_default_instead_of_invented_model_period(authorization: str, llm: dict, model_period: int | None) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    values = {'device_id': 'phone001', 'condition_text': '작업 통로에 장애물이 존재함'}
    if model_period is not None:
        values['duration_seconds'] = model_period
    llm['replies'] = [[call('create_monitor_job', json.dumps(values))], '등록했습니다.']
    events = await collect(AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='작업 통로에 장애물이 쌓이면 알려줘'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required')
    row = store.conn.execute('SELECT * FROM monitor_jobs').fetchone()
    assert row and (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
    assert '기본 24시간' in ''.join(e.get('text', '') for e in events)
    assert not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_missing_person_period_and_repeat_do_not_need_model(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    service, cid = AgentService(asyncio.Lock()), uuid4()
    llm['status'] = 503
    for prompt in ['사람이 나타나면 알려줘', '다시 해줘']:
        events = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
        assert events[-1]['type'] == 'done'
    rows = store.conn.execute('SELECT starts_at,expires_at FROM monitor_jobs').fetchall()
    assert len(rows) == 2 and all((datetime.fromisoformat(r[1]) - datetime.fromisoformat(r[0])).total_seconds() == 86400 for r in rows)
    assert not llm['bodies']
    store.conn.close()


@pytest.mark.parametrize('period', ['duration', 'expiry'])
def test_explicit_api_period_wins(period: str) -> None:
    end = utcnow() + timedelta(hours=1)
    args = {'duration_seconds': 3600} if period == 'duration' else {'expires_at': end.isoformat()}
    request = MonitorCreate(device_id='phone001', condition_text='장애물', mode='event_driven', **args)
    assert request.duration_seconds == (3600 if period == 'duration' else None)
    assert request.expires_at == (None if period == 'duration' else end)


def test_interval_only_keeps_interval_and_uses_default(authorization: str) -> None:
    store = Database(':memory:')
    store.upsert_device('phone001', 'synthetic')
    tools = MonitorTools(store, authorization, 'phone001에서 1분마다 작업 통로에 장애물이 생기면 알려줘', MonitorContext(), 'interval')
    row = tools.execute('create_monitor_job', {'device_id': 'phone001', 'condition_text': '통로에 장애물',
                                             'mode': 'periodic_query', 'interval_seconds': 60})
    assert row['interval_seconds'] == 60
    assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
    store.conn.close()


@pytest.mark.parametrize('value', [0, -1, True, '86400', 1.5])
def test_default_duration_policy_requires_positive_integer(value: object) -> None:
    with pytest.raises(ValidationError):
        MonitorDefaults(duration_seconds=value)


def test_environment_can_override_default_without_system_changes() -> None:
    result = subprocess.run([sys.executable, '-c',
        'from server.app.config import MONITOR_DEFAULT_DURATION_SEC; print(MONITOR_DEFAULT_DURATION_SEC)'],
        env={**os.environ, 'EDGE_VLM_MONITOR_DEFAULT_DURATION_SEC': '7200'}, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == '7200'


def test_new_default_does_not_change_existing_jobs(authorization: str, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Database(':memory:')
    store.upsert_device('phone001', 'synthetic')
    jobs = MonitorService(store)
    first, _ = jobs.create(MonitorCreate(device_id='phone001', condition_text='장애물', mode='event_driven'), 'first', authorization)
    monkeypatch.setattr(config, 'MONITOR_DEFAULT_DURATION_SEC', 1800)
    second, _ = jobs.create(MonitorCreate(device_id='phone001', condition_text='장애물', mode='event_driven'), 'second', authorization)
    assert jobs.get(first['job_id'], authorization)['expires_at'] == first['expires_at']
    assert (datetime.fromisoformat(second['expires_at']) - datetime.fromisoformat(second['starts_at'])).total_seconds() == 1800
    retried, created = jobs.create(MonitorCreate(device_id='phone001', condition_text='장애물', mode='event_driven'), 'first', authorization)
    assert not created and retried['expires_at'] == first['expires_at']
    store.conn.close()


def test_agent_default_retry_keeps_original_window(authorization: str, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Database(':memory:')
    store.upsert_device('phone001', 'synthetic')
    store.set_online('phone001', 'synthetic')
    tools = MonitorTools(store, authorization, '작업 통로에 장애물이 생기면 알려줘', MonitorContext(), 'same-turn')
    first = tools.execute('create_monitor_job', {'device_id': 'phone001', 'condition_text': '통로에 장애물'})
    monkeypatch.setattr(config, 'MONITOR_DEFAULT_DURATION_SEC', 1800)
    second = MonitorTools(store, authorization, tools.prompt, MonitorContext(), 'same-turn').execute(
        'create_monitor_job', {'device_id': 'phone001', 'condition_text': '통로에 장애물'})
    assert second['job_id'] == first['job_id'] and second['expires_at'] == first['expires_at']
    store.conn.close()


def test_default_respects_server_maximum(authorization: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    store = Database(':memory:')
    store.upsert_device('phone001', 'synthetic')
    monkeypatch.setattr(config, 'MONITOR_MAX_DURATION_SEC', 3600)
    with pytest.raises(HTTPException) as exc:
        MonitorService(store).create(MonitorCreate(device_id='phone001', condition_text='장애물', mode='event_driven'), 'too-long', authorization)
    assert exc.value.status_code == 422
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    store.conn.close()


@pytest.mark.asyncio
async def test_omitted_model_period_does_not_replace_explicit_user_period(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    values = {'device_id': 'phone001', 'condition_text': '통로에 장애물'}
    llm['replies'] = [[call('create_monitor_job', json.dumps(values))], '등록했습니다.']
    events = await collect(AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='phone001에서 앞으로 1시간 동안 통로에 장애물이 쌓이면 알려줘'), authorization))
    assert events[-1]['type'] == 'done'
    row = store.conn.execute('SELECT starts_at,expires_at FROM monitor_jobs').fetchone()
    assert (datetime.fromisoformat(row[1]) - datetime.fromisoformat(row[0])).total_seconds() == 3600
    store.conn.close()


@pytest.mark.asyncio
async def test_json_recovery_fills_missing_period_on_server(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['replies'] = ['등록했습니다.', json.dumps({'device_id': 'phone001', 'condition_text': '통로에 장애물'})]
    events = await collect(AgentService(asyncio.Lock()).events(store, AgentRequest(prompt='통로에 장애물이 쌓이면 알려줘'), authorization))
    assert events[-1]['type'] == 'done'
    row = store.conn.execute('SELECT starts_at,expires_at FROM monitor_jobs').fetchone()
    assert (datetime.fromisoformat(row[1]) - datetime.fromisoformat(row[0])).total_seconds() == 86400
    store.conn.close()
