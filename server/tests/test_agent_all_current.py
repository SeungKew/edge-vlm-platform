"""장치 미지정 현장 설명은 연결 전체에 fresh_frame을 요청한다."""
from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import pytest

from server.app import agent, config
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, collect
from .test_agent_multistep import RespondingSocket
from .test_visual_queries import environment, Socket
from server.app.db import Database, utcnow_iso


async def run(service: agent.AgentService, store: Database, authorization: str, llm: dict,
              prompt: str = '현장 상황을 설명해줘', cid: object = None) -> list[dict]:
    llm['replies'] = ['두 현장의 관찰 결과입니다.']
    return await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['현장 상황을 설명해줘', '현장 상황 설명해줘.', '현재 현장 상황을 설명해 주세요', '현재 뭐가 보여?'])
async def test_all_online_receive_fresh_query_before_summary(authorization: str, llm: dict, prompt: str) -> None:
    store, queries, _ = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    store.upsert_device('phone003', 'synthetic')
    gate = asyncio.Event()
    sockets = []

    class Together(RespondingSocket):
        async def send_text(self, raw: str) -> None:
            # Both requests must start before either frame is returned.
            await Socket.send_text(self, raw)
            if sum(len(s.messages) for s in sockets) == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), 1)
            rid = self.messages[-1]['request_id']
            assert store.finish_query(rid, 'completed', self.text, None)
            queries.record_result(self.device, rid, {'status': 'success', 'answer': self.text,
                'capture_timestamp': self.capture, 'inference_ms': 10}, utcnow_iso())

    for did, text in [('phone001', '합성 작업자 1명'), ('phone002', '합성 통로 장애물')]:
        socket = Together(store, queries, did, text)
        sockets.append(socket)
        await queries.manager.register(did, socket)
        await queries.manager.mark_hello(did, socket)
    events = await run(agent.AgentService(asyncio.Lock(), queries), store, authorization, llm, prompt)
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    assert all(len(s.messages) == 1 and s.messages[0]['payload']['capture_mode'] == 'fresh_frame' for s in sockets)
    visual = [s for s in events[-1]['sources'] if s['tool'] == 'request_visual_analysis']
    assert {s['device_id'] for s in visual} == {'phone001', 'phone002'}
    assert len(llm['bodies']) == 1 and llm['bodies'][0]['tool_choice'] == 'none'
    inputs = json.dumps(llm['bodies'][0], ensure_ascii=False)
    answer = ''.join(e.get('text', '') for e in events if e['type'] == 'delta')
    for text in ['합성 작업자 1명', '합성 통로 장애물']:
        assert text in inputs and text in answer
    store.conn.close()


@pytest.mark.asyncio
async def test_no_online_devices_does_not_invent_live_results(authorization: str, llm: dict) -> None:
    store, queries, socket = await environment()
    events = await run(agent.AgentService(asyncio.Lock(), queries), store, authorization, llm)
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    assert '연결' in ''.join(e.get('text', '') for e in events)
    assert not socket.messages and not llm['bodies']
    store.conn.close()


@pytest.mark.asyncio
async def test_repeat_uses_current_online_snapshot(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    store.set_online('phone001', 'synthetic')
    socket = RespondingSocket(store, queries, 'phone001', '첫 현장')
    await queries.manager.register('phone001', socket)
    await queries.manager.mark_hello('phone001', socket)
    service, cid = agent.AgentService(asyncio.Lock(), queries), uuid4()
    await run(service, store, authorization, llm, cid=cid)
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    other = RespondingSocket(store, queries, 'phone002', '다른 현장')
    await queries.manager.register('phone002', other)
    await queries.manager.mark_hello('phone002', other)
    events = await run(service, store, authorization, llm, '다시 해봐', cid)
    assert events[-1]['type'] == 'done'
    assert len(socket.messages) == 2 and len(other.messages) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_visual_limit_does_not_silently_omit_second_device(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    store, queries, socket = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    monkeypatch.setattr(config, 'AGENT_MAX_VISUAL_CALLS', 1)
    events = await run(agent.AgentService(asyncio.Lock(), queries), store, authorization, llm)
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_LIMIT'
    assert not socket.messages
    store.conn.close()


@pytest.mark.parametrize('prompt', ['폰1 현장 상황을 설명해줘', '현장 2번 현재 확인해줘', '어제 현장 상황을 설명해줘',
    '현장 상황을 설명하지 마', '"현장 상황을 설명해줘"는 무슨 뜻이야?', '현장 상황을 설명해줘 그리고 문자를 보내줘', '정문 상황을 설명해줘'])
def test_default_scope_does_not_expand_other_instructions(prompt: str) -> None:
    assert agent.default_visual_targets(prompt, []) is None


@pytest.mark.asyncio
async def test_camera_failure_keeps_other_device_observation(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')

    class Unavailable(Socket):
        async def send_text(self, raw: str) -> None:
            await super().send_text(raw)
            rid = self.messages[-1]['request_id']
            assert store.finish_query(rid, 'failed', None, 'CAMERA_UNAVAILABLE')
            queries.record_result('phone002', rid, {'status': 'error', 'error_code': 'CAMERA_UNAVAILABLE',
                'error_message': '합성 카메라 오류'}, utcnow_iso())

    for did, socket in [('phone001', RespondingSocket(store, queries, 'phone001', '합성 작업자')), ('phone002', Unavailable())]:
        await queries.manager.register(did, socket)
        await queries.manager.mark_hello(did, socket)
    events = await run(agent.AgentService(asyncio.Lock(), queries), store, authorization, llm)
    text = ''.join(e.get('text', '') for e in events)
    assert events[-1]['type'] == 'done' and events[-1]['partial']
    assert '합성 작업자' in text and 'phone002' in text and 'CAMERA_UNAVAILABLE' in text
    assert len(store.conn.execute('SELECT * FROM queries').fetchall()) == 2
    store.conn.close()


@pytest.mark.asyncio
async def test_overall_timeout_keeps_completed_result_and_cancels_pending(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    store, queries, _ = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    for did, socket in [('phone001', RespondingSocket(store, queries, 'phone001', '확보한 합성 관찰')), ('phone002', Socket())]:
        await queries.manager.register(did, socket)
        await queries.manager.mark_hello(did, socket)
    monkeypatch.setattr(config, 'AGENT_TIMEOUT_SEC', 0.1)
    events = await run(agent.AgentService(asyncio.Lock(), queries), store, authorization, llm)
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_TIMEOUT' and events[-1]['partial']
    assert '확보한 합성 관찰' in ''.join(e.get('text', '') for e in events)
    assert not queries.pending
    assert not store.conn.execute("SELECT 1 FROM queries WHERE status NOT IN ('completed','failed','timed_out')").fetchone()
    store.conn.close()
