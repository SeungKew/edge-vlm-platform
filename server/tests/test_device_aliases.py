"""번호 별칭을 실제 등록 장치에만 연결한다."""
from __future__ import annotations

import asyncio
import json

import pytest

from server.app import agent
from server.app.agent_monitor import AgentRequest, MonitorTools, MonitorContext, devices_in_prompt
from server.app.agent_sms import SmsTools
from server.app.agent_tools import ToolError
from .test_agent import authorization, llm, call, collect
from .test_agent_current_target import inventory
from .test_sms import environment
from .test_agent_multistep import RespondingSocket
from .test_visual_queries import environment as visual_environment

ALIASES = ['1번 현장', '1 번 현장', '현장 1번', '현장1번', '현장 1', '폰1', '폰 1',
           '폰 1번', '1번 폰', '스마트폰1', '장치 1번', '기기1']


@pytest.mark.parametrize('alias', ALIASES)
def test_alias_resolves_same_registered_device(alias: str) -> None:
    prompt = f'{alias}의 현재 상황을 확인해줘'
    assert agent.required_visual_target(prompt, inventory()) == 'phone001'
    assert devices_in_prompt(prompt, inventory()) == {'phone001'}


@pytest.mark.parametrize('alias', ['현장 2번', '폰2', '폰 2', '장치2번'])
def test_offline_alias_does_not_select_online(alias: str) -> None:
    assert agent.required_visual_target(f'{alias} 현재 확인해줘', inventory()) == 'phone002'


@pytest.mark.parametrize('alias', ['현장 12번', '폰12', '12번 폰'])
def test_multidigit_does_not_match_prefix(alias: str) -> None:
    assert not devices_in_prompt(alias, inventory())
    rows = inventory() + [{'device_id': 'phone012', 'name': '', 'connection_state': 'online'}]
    assert devices_in_prompt(alias, rows) == {'phone012'}


@pytest.mark.parametrize('alias', ['현장 1번', '폰1', '폰 1'])
@pytest.mark.asyncio
async def test_alias_runs_fresh_visual_on_correct_device(authorization: str, llm: dict, alias: str) -> None:
    store, queries, _ = await visual_environment()
    socket = RespondingSocket(store, queries, 'phone001', '합성 새 관찰')
    await queries.manager.register('phone001', socket)
    await queries.manager.mark_hello('phone001', socket)
    llm['replies'] = [[call('request_visual_analysis', json.dumps({'device_id': 'phone001', 'prompt': '현재 현장 확인'}))], '확인했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock(), queries).events(store,
        AgentRequest(prompt=f'{alias} 현재 확인해줘'), authorization))
    assert events[-1]['type'] == 'done'
    assert llm['bodies'][0]['tool_choice']['function']['name'] == 'request_visual_analysis'
    assert len(socket.messages) == 1 and socket.messages[0]['device_id'] == 'phone001'
    store.conn.close()


@pytest.mark.parametrize('alias', ALIASES)
@pytest.mark.asyncio
async def test_alias_direct_monitor_preserves_target(authorization: str, llm: dict, alias: str) -> None:
    store, sms, _ = await environment()
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt=f'{alias}에서 사람이 나타나면 알려줘'), authorization))
    assert events[-1]['type'] == 'done'
    assert [r[0] for r in store.conn.execute('SELECT device_id FROM monitor_jobs')] == ['phone001']
    store.conn.close()


@pytest.mark.parametrize('alias', ['현장 1번', '폰1'])
def test_alias_collision_does_not_choose_one(alias: str) -> None:
    rows = inventory() + [{'device_id': 'phone1', 'name': '', 'connection_state': 'online'}]
    assert agent.required_visual_target(f'{alias} 현재 확인해줘', rows) is None
    assert devices_in_prompt(alias, rows) == {'phone001', 'phone1'}


@pytest.mark.asyncio
async def test_unknown_alias_does_not_default_monitor_or_sms(authorization: str) -> None:
    store, sms, _ = await environment()
    store.set_online('phone001', 'synthetic')
    with pytest.raises(ToolError):
        MonitorTools(store, authorization, '폰9에서 사람이 나타나면 알려줘', MonitorContext(), 'alias').execute(
            'create_monitor_job', {'device_id': 'phone001', 'condition_text': '사람 존재'})
    with pytest.raises(ToolError):
        await SmsTools(store, sms, authorization, '폰9로 010-0000-0000에 "합성" 문자를 보내줘', 'alias').resolve_device()
    store.conn.close()


@pytest.mark.parametrize('alias', ALIASES)
def test_alias_history_summary_scope(alias: str) -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    scope = agent._history_summary_scope(f'{alias}에서 최근 1시간 동안 일어난 일을 요약해줘',
        inventory(), datetime(2026, 11, 10, 9, tzinfo=ZoneInfo('Asia/Seoul')))
    assert scope is not None and scope[1] == ('phone001',)


@pytest.mark.asyncio
@pytest.mark.parametrize('alias', ['현장 1번', '폰1', '폰 1'])
async def test_sms_alias_does_not_select_first_sorted_phone(authorization: str, alias: str) -> None:
    from .test_sms import Socket
    store, sms, _ = await environment()
    store.upsert_device('phone002', 'synthetic', name='A')
    store.set_online('phone002', 'synthetic')
    socket = Socket()
    await sms.manager.register('phone002', socket)
    await sms.manager.mark_hello('phone002', socket, extensions={'sms_v1'})
    tools = SmsTools(store, sms, authorization, f'{alias}로 010-0000-0000에 "합성 알림" 문자를 보내줘', 'alias')
    assert await tools.resolve_device() == 'phone001'
    store.conn.close()


@pytest.mark.asyncio
async def test_quoted_alias_is_message_data_not_device_target(authorization: str) -> None:
    store, sms, _ = await environment()
    tools = SmsTools(store, sms, authorization, '010-0000-0000에 "폰9 점검" 문자를 보내줘', 'quote')
    assert await tools.resolve_device() == 'phone001'
    store.conn.close()
