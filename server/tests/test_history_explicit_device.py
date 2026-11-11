"""과거 조회에서 검증된 원문 장치는 모델의 누락/오선택보다 우선한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from server.app import agent, analysis
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from .test_agent import authorization, llm, store, collect
from .test_agent_history_summary import seed


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['지난 4시간 동안 1번 현장에서 어떤 변화가 있었어?',
    '1번 현장에서 지난 4시간 동안 어떤 변화가 있었어?', '지난 4시간 동안 폰1의 변화가 있었어?',
    '지난 4시간 동안 어떤 변화가 있었어? 현장 1번에서'])
@pytest.mark.parametrize('first_online', [True, False])
@pytest.mark.parametrize('model_target', [{'device_specified': False},
    {'device_specified': True}, {'device_specified': True, 'device_id': 'phone002'}])
async def test_user_target_survives_model_omission(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, prompt: str, first_online: bool, model_target: dict) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 12, tzinfo=tz))
    if not first_online:
        store.set_offline('phone001')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    seed(store, '2026-11-11T07:59:59+09:00', '범위 이전')
    seed(store, '2026-11-11T08:00:00+09:00', '대상 현장 관찰')
    seed(store, '2026-11-11T11:30:00+09:00', '대상 현장 이벤트', 'event')
    seed(store, '2026-11-11T12:00:00+09:00', '범위 이후')
    llm['replies'] = ['조회할 장치를 지정해 주세요.', '실제로 조회한 1번 현장의 변화입니다.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-11-11T08:00:00+09:00',
        'end_at': '2026-11-11T12:00:00+09:00', 'device_specified': model_target['device_specified']},
        'device_id': model_target.get('device_id')}]
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required')
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 2 and all(s['device_id'] == 'phone001' and s['count'] == 1 for s in histories)
    assert all(s['start_at'] == '2026-11-11T08:00:00+09:00' and s['end_at'] == '2026-11-11T12:00:00+09:00' for s in histories)
    data = json.dumps(llm['bodies'][-1], ensure_ascii=False)
    assert '대상 현장 관찰' in data and '대상 현장 이벤트' in data and '범위 이전' not in data and '범위 이후' not in data
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()


@pytest.mark.asyncio
@pytest.mark.parametrize('target', ['1번 현장과 2번 현장', '폰9', 'phone999'])
async def test_unresolved_user_target_requires_clarification(authorization: str, llm: dict,
        store: Database, monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 12, tzinfo=tz))
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    llm['replies'] = ['조회할 장치를 지정해 주세요.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-11-11T08:00:00+09:00',
        'end_at': '2026-11-11T12:00:00+09:00', 'device_specified': True}, 'device_id': 'phone001'}]
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt=f'지난 4시간 동안 {target}에서 어떤 변화가 있었어?'), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not any(s['tool'].endswith('_history') for s in events[-1]['sources'])
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()
