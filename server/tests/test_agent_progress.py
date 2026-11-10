"""진행 상태는 실제 실행 단계와 장치 응답을 따른다."""
from __future__ import annotations

import asyncio
import json

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, call, collect
from .test_agent_multistep import RespondingSocket
from .test_visual_queries import environment, Socket


@pytest.mark.asyncio
async def test_device_progress_arrives_before_other_device_finishes(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    for did in ['phone001', 'phone002']:
        store.upsert_device(did, 'synthetic')
        store.set_online(did, 'synthetic')
    release, pending = asyncio.Event(), asyncio.Event()

    class Slow(RespondingSocket):
        async def send_text(self, raw: str) -> None:
            pending.set()
            await release.wait()
            await super().send_text(raw)

    for did, socket in [('phone001', RespondingSocket(store, queries, 'phone001', '첫 관찰')),
                        ('phone002', Slow(store, queries, 'phone002', '둘째 관찰'))]:
        await queries.manager.register(did, socket)
        await queries.manager.mark_hello(did, socket)
    llm['replies'] = ['종합 설명']
    events = []
    first_progress = asyncio.Event()

    async def consume() -> None:
        async for raw in AgentService(asyncio.Lock(), queries).events(store, AgentRequest(prompt='현장 상황을 설명해줘'), authorization):
            event = json.loads(raw[6:])
            events.append(event)
            if event['type'] == 'status' and event.get('completed_devices') == 1:
                first_progress.set()

    task = asyncio.create_task(consume())
    try:
        await asyncio.wait_for(pending.wait(), 1)
        await asyncio.wait_for(first_progress.wait(), 1)
        assert not task.done() and not llm['bodies']
        update = next(e for e in events if e.get('completed_devices') == 1)
        assert update['total_devices'] == 2 and update['device_id'] == 'phone001'
        assert update['step'] == 3 and update['total'] == 6
        release.set()
        await task
        statuses = [e for e in events if e['type'] == 'status']
        assert any(e.get('completed_devices') == 2 for e in statuses)
        assert [e['step'] for e in statuses][-3:] == [4, 5, 6]
        assert all(1 <= e['step'] <= e['total'] == 6 for e in statuses)
    finally:
        release.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        store.conn.close()


@pytest.mark.asyncio
async def test_native_progress_reports_model_round_and_device(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    socket = RespondingSocket(store, queries, 'phone001', '합성 관찰')
    await queries.manager.register('phone001', socket)
    await queries.manager.mark_hello('phone001', socket)
    llm['replies'] = [[call('request_visual_analysis', json.dumps({'device_id': 'phone001', 'prompt': '현장 확인'}))], '결과 설명']
    events = await collect(AgentService(asyncio.Lock(), queries).events(store,
        AgentRequest(prompt='폰1 현재 확인해줘'), authorization))
    statuses = [e for e in events if e['type'] == 'status']
    assert any(e.get('iteration') == 1 and e.get('max_iterations', 0) >= 1 for e in statuses)
    assert next(e for e in statuses if e.get('iteration') == 1)['step'] == 2
    assert next(e for e in statuses if e.get('iteration') == 2)['step'] == 4
    assert any(e.get('device_id') == 'phone001' and e.get('device_status') == 'completed' for e in statuses)
    assert statuses[-1]['step'] == 6
    store.conn.close()


@pytest.mark.asyncio
async def test_inventory_only_does_not_advance_to_evidence_interpretation(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    socket = RespondingSocket(store, queries, 'phone001', '합성 관찰')
    await queries.manager.register('phone001', socket)
    await queries.manager.mark_hello('phone001', socket)
    llm['replies'] = [[call()], [call('request_visual_analysis', json.dumps({'device_id': 'phone001', 'prompt': '현장 확인'}), 'live')], '결과 설명']
    events = await collect(AgentService(asyncio.Lock(), queries).events(store,
        AgentRequest(prompt='두 현장 현재 비교해줘'), authorization))
    rounds = [e for e in events if e['type'] == 'status' and e.get('iteration')]
    assert [e['step'] for e in rounds] == [2, 2, 4]
    assert [e['iteration'] for e in rounds] == [1, 2, 3]
    store.conn.close()
