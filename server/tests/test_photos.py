"""E-23 photo_v1 request/transport/privacy regression tests; synthetic photos only."""
from __future__ import annotations

import uuid
import asyncio
import hashlib
import io
import sqlite3
from pathlib import Path
from contextlib import ExitStack, contextmanager
from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timedelta, timezone

import pytest
import httpx
from httpx import Response
from PIL import Image
from starlette.testclient import WebSocketTestSession

from server.app import protocol
from server.app.photos import PhotoError, validate_jpeg

from .conftest import DEVICE_TOKEN, env, hello_msg


def create(setup: dict, key: str | None = None) -> Response:
    return setup["client"].post('/api/v1/devices/phone001/photos', json={},
        headers={**setup['headers'], 'Idempotency-Key': key or str(uuid.uuid4())})


def test_offline_auth_and_invalid_photo_request(setup: dict) -> None:
    client = setup['client']
    assert client.post('/api/v1/devices/phone001/photos', json={}).status_code == 401
    assert create(setup).status_code == 409
    assert client.post('/api/v1/devices/phone001/photos', json={}, headers=setup['headers']).status_code == 422


def test_negotiated_request_refusal_then_new_request(setup: dict) -> None:
    client = setup['client']
    hello = hello_msg()
    hello['payload']['capabilities'].append('photo_v1')
    with client.websocket_connect('/ws/v1/devices/phone001', headers={'Authorization': 'Bearer ' + DEVICE_TOKEN}) as ws:
        ws.send_json(hello)
        assert ws.receive_json()['payload']['enabled_extensions'] == ['photo_v1']
        assert client.get('/api/v1/devices', headers=setup['headers']).json()['devices'][0]['photo_supported'] is True
        key = str(uuid.uuid4())
        first = create(setup, key)
        assert first.status_code == 202
        command = ws.receive_json()
        assert command['type'] == 'photo_capture'
        assert 'share_revision' not in command['payload']
        assert create(setup, key).json()['request_id'] == first.json()['request_id']
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_SHARING_DISABLED', 'error_message': 'permission off'}))
        # A report round-trip synchronizes WS processing without a photo-result ACK.
        ws.send_json(env(type_='report', payload={'text': 'synthetic', 'analysis_kind': 'periodic',
            'capture_timestamp': command['timestamp'], 'inference_ms': 0}))
        assert ws.receive_json()['type'] == 'ack'
        row = client.get('/api/v1/photos/' + command['request_id'], headers=setup['headers']).json()
        assert row['status'] == 'failed' and row['error_code'] == 'PHOTO_SHARING_DISABLED'
        second = create(setup)
        assert second.status_code == 202
        assert ws.receive_json()['request_id'] != command['request_id']


@contextmanager
def connected(setup: dict, supported: bool = True) -> Iterator[WebSocketTestSession]:
    hello = hello_msg()
    if supported:
        hello['payload']['capabilities'].append('photo_v1')
    with setup['client'].websocket_connect('/ws/v1/devices/phone001',
            headers={'Authorization': 'Bearer ' + DEVICE_TOKEN}) as ws:
        ws.send_json(hello)
        ws.receive_json()
        yield ws


def jpeg(width: int = 32, height: int = 24, **options: object) -> bytes:
    output = io.BytesIO()
    Image.new('RGB', (width, height), 'navy').save(output, format='JPEG', **options)
    return output.getvalue()


def upload(setup: dict, command: dict, data: bytes | None = None, **headers: str) -> Response:
    data = jpeg() if data is None else data
    return setup['client'].put(command['payload']['upload_path'], content=data, headers={
        'Authorization': 'Bearer ' + DEVICE_TOKEN, 'Content-Type': 'image/jpeg',
        'X-Photo-Capture-Timestamp': command['timestamp'], 'X-Photo-SHA256': hashlib.sha256(data).hexdigest(), **headers})


def sync(ws: WebSocketTestSession) -> None:
    ws.send_json(env(type_='report', payload={'text': 'synthetic', 'analysis_kind': 'periodic',
        'capture_timestamp': datetime.now(timezone.utc).isoformat(), 'inference_ms': 0}))
    assert ws.receive_json()['type'] == 'ack'


def test_upload_download_duplicate_conflict_and_result_no_ack(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    client, main = setup['client'], setup['main']
    with connected(setup) as ws:
        row = create(setup).json()
        command = ws.receive_json()
        rid = row['request_id']
        status_path = '/api/v1/photos/' + rid
        assert client.get(status_path + '/content', headers=setup['headers']).status_code == 409
        ws.send_json(env(type_='ack', request_id=rid,
            payload={'ack_message_id': command['message_id'], 'status': 'accepted'}))
        sync(ws)
        assert client.get(status_path, headers=setup['headers']).json()['status'] == 'accepted'
        first = upload(setup, command)
        assert first.status_code == 201, first.text
        assert upload(setup, command).json()['duplicate'] is True
        with main.get_db().conn:
            main.get_db().conn.execute('UPDATE photo_requests SET expires_at=? WHERE request_id=?',
                ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), rid))
        assert upload(setup, command).status_code == 200
        assert upload(setup, command, jpeg(33)).status_code == 409
        complete = client.get(status_path, headers=setup['headers']).json()
        assert complete['status'] == 'completed' and complete['width'] == 32
        content = client.get(complete['content_path'], headers=setup['headers'])
        assert content.content == jpeg()
        assert content.headers['cache-control'] == 'no-store'
        assert content.headers['content-type'] == 'image/jpeg'
        assert content.headers['x-content-type-options'] == 'nosniff'
        ws.send_json(env(type_='photo_result', request_id=rid, payload={'status': 'success',
            'capture_timestamp': command['timestamp'], 'sha256': first.json()['sha256'], 'byte_length': len(jpeg())}))
        sync(ws)
        # Completed photo remains immutable even if a late OFF/error result follows.
        ws.send_json(env(type_='photo_result', request_id=rid, payload={
            'status': 'error', 'error_code': 'PHOTO_SHARING_DISABLED', 'error_message': 'off after completion'}))
        sync(ws)
        assert client.get(complete['content_path'], headers=setup['headers']).status_code == 200
        assert client.get(status_path).status_code == 401
        assert client.get(complete['content_path'], headers={'Authorization': 'Bearer ' + DEVICE_TOKEN}).status_code == 403
        assert upload(setup, command, Authorization='Bearer ' + setup['headers']['Authorization'][7:]).status_code == 401
        def other_owner(self: object, authorization: str | None) -> str:
            return 'other-admin'
        with monkeypatch.context() as patch:
            patch.setattr(main.MonitorService, 'owner', other_owner)
            assert client.get(status_path, headers=setup['headers']).status_code == 404
            assert client.get(complete['content_path'], headers=setup['headers']).status_code == 404
        assert len(list(main.photo_service.directory(main.get_db()).glob('*.jpg'))) == 1
        assert client.delete('/api/v1/messages', headers=setup['headers']).status_code == 200
        assert client.get(status_path, headers=setup['headers']).json()['status'] == 'completed'
    assert client.get(status_path + '/content', headers=setup['headers']).status_code == 410
    assert not list(main.photo_service.directory(main.get_db()).glob('*.jpg'))


@pytest.mark.parametrize('options,code,reason', [
    ({'Content-Type': 'image/png'}, 415, 'PHOTO_CONTENT_TYPE_INVALID'),
    ({'Content-Length': '2097153'}, 413, 'PHOTO_TOO_LARGE'),
    ({'X-Photo-SHA256': '0' * 64}, 422, 'PHOTO_HASH_MISMATCH'),
    ({'X-Photo-SHA256': 'invalid'}, 422, 'PHOTO_HASH_INVALID'),
    ({'X-Photo-Capture-Timestamp': '2026-10-31'}, 422, 'PHOTO_CAPTURE_TIME_INVALID'),
    ({'Content-Length': 'bad'}, 422, 'PHOTO_LENGTH_INVALID'),
    ({'Authorization': 'Bearer wrong'}, 401, 'UNAUTHORIZED'),
    ({'Content-Length': '0'}, 422, 'PHOTO_EMPTY_IMAGE'),
])
def test_upload_header_rejections(setup: dict, options: dict, code: int, reason: str) -> None:
    with connected(setup) as ws:
        assert create(setup).status_code == 202
        command = ws.receive_json()
        response = upload(setup, command, **options)
        assert response.status_code == code
        assert response.json()['error_code'] == reason
        assert not list(setup['main'].photo_service.directory(setup['main'].get_db()).iterdir())


@pytest.mark.parametrize('data,status', [(b'not a jpeg', 415), (jpeg()[:-2], 422), (jpeg() + jpeg(), 422), (jpeg(1281), 422),
    (jpeg(exif=b'Exif\x00\x00private'), 422), (jpeg()[:2] + b'\xff\xfe\x00\x09private' + jpeg()[2:], 422)],
    ids=['format', 'damaged', 'trailing', 'resolution', 'exif', 'comment'])
def test_image_validation_rejects_bad_private_or_large_images(setup: dict, data: bytes, status: int) -> None:
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        assert upload(setup, command, data).status_code == status
        assert upload(setup, command).status_code == 201


def test_unsupported_concurrency_and_offline_result(setup: dict) -> None:
    with connected(setup, False):
        response = create(setup)
        assert response.status_code == 409 and response.json()['error_code'] == 'PHOTO_NOT_SUPPORTED'
    with connected(setup) as ws:
        rid = create(setup).json()['request_id']
        command = ws.receive_json()
        assert create(setup).status_code == 429
        ws.send_json(env(type_='photo_result', request_id=rid, payload={
            'status': 'success', 'capture_timestamp': command['timestamp'], 'byte_length': len(jpeg()),
            'sha256': hashlib.sha256(jpeg()).hexdigest()}))
        assert ws.receive_json()['type'] == 'error'  # Cannot complete using WS alone.
    row = setup['client'].get('/api/v1/photos/' + rid, headers=setup['headers']).json()
    assert row['status'] == 'failed' and row['error_code'] == 'DEVICE_OFFLINE'


def test_deadlines_ttl_and_restart_recovery(setup: dict) -> None:
    main, client = setup['main'], setup['client']
    store = main.get_db()
    past = (datetime.now(timezone.utc) - timedelta(seconds=61)).isoformat()
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        with store.conn:
            store.conn.execute('UPDATE photo_requests SET created_at=?', (past,))
        row = client.get('/api/v1/photos/' + command['request_id'], headers=setup['headers']).json()
        assert row['error_code'] == 'PHOTO_ACK_TIMEOUT'
        assert upload(setup, command).status_code == 409
        create(setup)
        command = ws.receive_json()
        with store.conn:
            store.conn.execute("UPDATE photo_requests SET status='accepted',expires_at=? WHERE request_id=?", (past, command['request_id']))
        assert upload(setup, command).status_code == 410
        assert client.get('/api/v1/photos/' + command['request_id'], headers=setup['headers']).json()['error_code'] == 'PHOTO_TIMEOUT'
        create(setup)
        command = ws.receive_json()
        assert upload(setup, command).status_code == 201
        with store.conn:
            store.conn.execute('UPDATE photo_requests SET content_expires_at=? WHERE request_id=?', (past, command['request_id']))
        assert client.get('/api/v1/photos/' + command['request_id'] + '/content', headers=setup['headers']).status_code == 410
        assert not main.photo_service.path(store, command['request_id']).exists()
        create(setup)
        command = ws.receive_json()
        # Startup recovery uses the existing DB, not a new schema-only test.
        orphan = main.photo_service.directory(store) / (str(uuid.uuid4()) + '.part')
        orphan.write_bytes(b'synthetic partial')
        client.portal.call(main.photo_service.startup, store)
        assert main.photo_service.row(store, command['request_id'])['error_code'] == 'SERVER_RESTARTED'
        assert not orphan.exists()


def test_db_failure_rolls_back_and_cleans_file(setup: dict) -> None:
    main, client = setup['main'], setup['client']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        store = main.get_db()
        store.conn.execute("CREATE TRIGGER photo_fail BEFORE UPDATE OF available ON photo_requests WHEN NEW.available=1 BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        store.conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            upload(setup, command)
        assert not list(main.photo_service.directory(store).iterdir())
        assert main.photo_service.row(store, command['request_id'])['status'] == 'pending'
        store.conn.execute('DROP TRIGGER photo_fail')
        store.conn.commit()
        assert upload(setup, command).status_code == 201


@pytest.mark.parametrize('patch', [
    {'status': []}, {'status': 'unknown'}, {'status': 'error', 'error_code': []},
    {'byte_length': True}, {'sha256': 'BAD'}, {'capture_timestamp': '2026-10-31'},
])
def test_wire_photo_validation(patch: dict) -> None:
    payload = {'status': 'success', 'sha256': 'a' * 64, 'byte_length': 1, 'capture_timestamp': '2026-10-31T00:00:00Z'}
    payload.update(patch)
    assert protocol.validate_payload('photo_result', payload) == 'INVALID_PAYLOAD'
    message = env(type_='photo_result', request_id=None, payload=payload)
    assert protocol.validate_envelope(message, 'phone001') == 'INVALID_PAYLOAD'


def test_progressive_jpeg_decodes_without_metadata() -> None:
    assert validate_jpeg(jpeg(progressive=True)) == (32, 24)


@pytest.mark.parametrize('data,code', [
    (jpeg(1281), 'PHOTO_RESOLUTION_EXCEEDED'),
    (jpeg(exif=b'Exif\x00\x00private'), 'PHOTO_METADATA_FORBIDDEN'),
    (jpeg() + jpeg(), 'PHOTO_TRAILING_DATA'),
    (jpeg()[:-2], 'PHOTO_INVALID_IMAGE'),
    (b'not jpeg', 'PHOTO_FORMAT_UNSUPPORTED'),
], ids=['resolution', 'metadata', 'trailing', 'damaged', 'format'])
def test_distinct_jpeg_rejection_reasons(data: bytes, code: str) -> None:
    with pytest.raises(PhotoError) as caught:
        validate_jpeg(data)
    assert caught.value.code == code


def test_server_rejection_survives_generic_android_failure(setup: dict) -> None:
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        response = upload(setup, command, jpeg(1281))
        assert response.json()['error_code'] == 'PHOTO_RESOLUTION_EXCEEDED'
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_UPLOAD_FAILED', 'error_message': 'HTTP upload failed'}))
        sync(ws)
        row = setup['client'].get('/api/v1/photos/' + command['request_id'], headers=setup['headers']).json()
        assert row['status'] == 'failed' and row['error_code'] == 'PHOTO_RESOLUTION_EXCEEDED'
        assert '1280px' in row['message'] and '메타데이터' not in row['message']


def test_request_bound_upload_and_old_connection_rejected(setup: dict) -> None:
    main, client = setup['main'], setup['client']
    store = main.get_db()
    store.upsert_device('phone002', 'second-token')
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        path = command['payload']['upload_path'].replace('phone001', 'phone002')
        assert client.put(path, content=jpeg(), headers={'Authorization': 'Bearer second-token'}).status_code == 403
        wrong = {**command, 'payload': {**command['payload'], 'upload_path': command['payload']['upload_path'].replace(command['request_id'], str(uuid.uuid4()))}}
        assert upload(setup, wrong).status_code == 404
        assert upload(setup, command).status_code == 201
    with connected(setup):
        assert upload(setup, command).status_code == 409
        assert not list(main.photo_service.directory(store).iterdir())


def test_storage_limit_file_write_failure_and_retention_cleanup(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import photos
    main = setup['main']
    store = main.get_db()
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        with monkeypatch.context() as patch:
            def fail_replace(src: object, dst: object) -> None:
                raise OSError('synthetic disk failure')
            patch.setattr(photos.os, 'replace', fail_replace)
            with pytest.raises(OSError):
                upload(setup, command)
        assert not list(main.photo_service.directory(store).iterdir())
        assert upload(setup, command).status_code == 201
        with monkeypatch.context() as patch:
            patch.setattr(photos, 'MAX_STORED', 1)
            assert create(setup).status_code == 429
        rid = command['request_id']
        old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        with store.conn:
            store.conn.execute('UPDATE photo_requests SET created_at=? WHERE request_id=?', (old, rid))
        setup['client'].portal.call(main.photo_service.sweep, store)
        assert setup['client'].get('/api/v1/photos/' + rid, headers=setup['headers']).status_code == 404
        assert not main.photo_service.path(store, rid).exists()


def test_unknown_length_oversized_and_overstated_body(setup: dict) -> None:
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        headers = {'Authorization': 'Bearer ' + DEVICE_TOKEN, 'Content-Type': 'image/jpeg',
            'X-Photo-Capture-Timestamp': command['timestamp'], 'X-Photo-SHA256': hashlib.sha256(jpeg()).hexdigest()}
        assert setup['client'].put(command['payload']['upload_path'], content=iter([jpeg()]), headers=headers).status_code == 411
        assert upload(setup, command, **{'Content-Length': '9999'}).status_code == 422
        mismatch = upload(setup, command, **{'Content-Length': '10'})
        assert mismatch.status_code == 422 and mismatch.json()['error_code'] == 'PHOTO_LENGTH_MISMATCH'
        assert upload(setup, command, b'x' * (2097152 + 1)).status_code == 413


def test_off_during_slow_upload_never_publishes(setup: dict) -> None:
    main = setup['main']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        ready, resume = asyncio.Event(), asyncio.Event()
        async def send() -> Response:
            async def chunks() -> AsyncIterator[bytes]:
                yield jpeg()[:10]
                ready.set()
                await resume.wait()
                yield jpeg()[10:]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url='http://test') as client:
                return await client.put(command['payload']['upload_path'], content=chunks(), headers={
                    'Authorization': 'Bearer ' + DEVICE_TOKEN, 'Content-Type': 'image/jpeg',
                    'Content-Length': str(len(jpeg())), 'X-Photo-Capture-Timestamp': command['timestamp'],
                    'X-Photo-SHA256': hashlib.sha256(jpeg()).hexdigest()})
        future = setup['client'].portal.start_task_soon(send)
        setup['client'].portal.call(ready.wait)
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_SHARING_DISABLED', 'error_message': 'off during upload'}))
        sync(ws)
        setup['client'].portal.call(resume.set)
        assert future.result(timeout=5).status_code == 409
        assert not list(main.photo_service.directory(main.get_db()).iterdir())


def test_global_active_limit_across_devices(setup: dict) -> None:
    client, store = setup['client'], setup['main'].get_db()
    with ExitStack() as stack:
        for i in range(1, 6):
            device_id = f'limit{i}'
            store.upsert_device(device_id, 'synthetic-limit-token')
            ws = stack.enter_context(client.websocket_connect('/ws/v1/devices/' + device_id,
                headers={'Authorization': 'Bearer synthetic-limit-token'}))
            hello = hello_msg()
            hello['device_id'] = device_id
            hello['payload']['capabilities'].append('photo_v1')
            ws.send_json(hello)
            ws.receive_json()
            result = client.post(f'/api/v1/devices/{device_id}/photos', json={},
                headers={**setup['headers'], 'Idempotency-Key': str(uuid.uuid4())})
            assert result.status_code == (202 if i <= 4 else 429)
            if i <= 4:
                assert ws.receive_json()['type'] == 'photo_capture'


def test_slow_upload_deadline(setup: dict) -> None:
    main = setup['main']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        with main.get_db().conn:
            main.get_db().conn.execute("UPDATE photo_requests SET status='accepted',expires_at=? WHERE request_id=?",
                ((datetime.now(timezone.utc) + timedelta(seconds=.2)).isoformat(), command['request_id']))
        async def send() -> Response:
            async def chunks() -> AsyncIterator[bytes]:
                yield jpeg()[:10]
                await asyncio.sleep(1)
                yield jpeg()[10:]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url='http://test') as client:
                return await client.put(command['payload']['upload_path'], content=chunks(), headers={
                    'Authorization': 'Bearer ' + DEVICE_TOKEN, 'Content-Type': 'image/jpeg',
                    'Content-Length': str(len(jpeg())), 'X-Photo-Capture-Timestamp': command['timestamp'],
                    'X-Photo-SHA256': hashlib.sha256(jpeg()).hexdigest()})
        assert setup['client'].portal.call(send).status_code == 410
        assert not list(main.photo_service.directory(main.get_db()).iterdir())


def test_failed_deletion_blocks_new_storage_but_never_serves_expired_photo(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path
    main = setup['main']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        assert upload(setup, command).status_code == 201
        with main.get_db().conn:
            main.get_db().conn.execute('UPDATE photo_requests SET content_expires_at=?',
                ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
        with monkeypatch.context() as patch:
            def fail_unlink(self: Path, missing_ok: bool = False) -> None:
                raise OSError('synthetic delete failure')
            patch.setattr(Path, 'unlink', fail_unlink)
            path = '/api/v1/photos/' + command['request_id'] + '/content'
            assert setup['client'].get(path, headers=setup['headers']).status_code == 410
            assert create(setup).status_code == 503
        assert create(setup).status_code == 202
        assert ws.receive_json()['type'] == 'photo_capture'
        assert not main.photo_service.path(main.get_db(), command['request_id']).exists()


def test_success_clears_rejection_and_untrusted_upload_cannot_replace_it(setup: dict) -> None:
    main = setup['main']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        assert upload(setup, command, jpeg(exif=b'Exif\x00\x00private')).json()['error_code'] == 'PHOTO_METADATA_FORBIDDEN'
        assert upload(setup, command, Authorization='Bearer wrong').status_code == 401
        assert main.photo_service.row(main.get_db(), command['request_id'])['upload_error_code'] == 'PHOTO_METADATA_FORBIDDEN'
        assert main.photo_service.row(main.get_db(), command['request_id'])['status'] == 'pending'
        assert upload(setup, command).status_code == 201
        assert main.photo_service.row(main.get_db(), command['request_id'])['upload_error_code'] is None
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_UPLOAD_FAILED', 'error_message': 'late failure'}))
        sync(ws)
        assert main.photo_service.row(main.get_db(), command['request_id'])['status'] == 'completed'


def test_new_device_error_and_reopened_database_keep_specific_cause(setup: dict) -> None:
    from server.app.db import Database
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_METADATA_FORBIDDEN', 'error_message': 'private device text'}))
        sync(ws)
        reopened = Database(setup['db_path'])
        try:
            result = setup['main'].photo_service.public(setup['main'].photo_service.row(reopened, command['request_id']))
            assert result['error_code'] == 'PHOTO_METADATA_FORBIDDEN'
            assert result['message'] == '사진에 허용되지 않은 메타데이터가 포함되어 있습니다.'
            assert 'private device text' not in str(result)
        finally:
            reopened.conn.close()


def test_photo_diagnostic_column_migrates_existing_database(tmp_path: Path) -> None:
    from server.app.db import Database
    path = str(tmp_path / 'migration.db')
    store = Database(path)
    store.upsert_device('migration', 'synthetic')
    rid = str(uuid.uuid4())
    stamp = datetime.now(timezone.utc).isoformat()
    with store.conn:
        store.conn.execute('INSERT INTO photo_requests(request_id,owner_id,request_key,device_id,command_message_id,'
            "created_at,expires_at,status,error_code) VALUES(?,?,?,?,?,?,?,'failed','PHOTO_UPLOAD_FAILED')",
            (rid, 'admin:test', str(uuid.uuid4()), 'migration', str(uuid.uuid4()), stamp, stamp))
        store.conn.execute('ALTER TABLE photo_requests DROP COLUMN upload_error_code')
    store.conn.close()
    reopened = Database(path)
    try:
        assert 'upload_error_code' in {row['name'] for row in reopened.conn.execute('PRAGMA table_info(photo_requests)')}
        assert reopened.get_device('migration') is not None
        previous = reopened.conn.execute('SELECT error_code,upload_error_code FROM photo_requests WHERE request_id=?', (rid,)).fetchone()
        assert previous['error_code'] == 'PHOTO_UPLOAD_FAILED' and previous['upload_error_code'] is None
    finally:
        reopened.conn.close()


def test_body_timeout_has_distinct_error_from_request_expiry(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import photos
    monkeypatch.setattr(photos, 'UPLOAD_READ_TIMEOUT', .02)
    main = setup['main']
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        async def send() -> Response:
            async def chunks() -> AsyncIterator[bytes]:
                yield jpeg()[:10]
                await asyncio.sleep(1)
                yield jpeg()[10:]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url='http://test') as client:
                return await client.put(command['payload']['upload_path'], content=chunks(), headers={
                    'Authorization': 'Bearer ' + DEVICE_TOKEN, 'Content-Type': 'image/jpeg',
                    'Content-Length': str(len(jpeg())), 'X-Photo-Capture-Timestamp': command['timestamp'],
                    'X-Photo-SHA256': hashlib.sha256(jpeg()).hexdigest()})
        response = setup['client'].portal.call(send)
        assert response.status_code == 408 and response.json()['error_code'] == 'PHOTO_UPLOAD_TIMEOUT'
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_UPLOAD_FAILED', 'error_message': 'upload failed'}))
        sync(ws)
        assert main.photo_service.row(main.get_db(), command['request_id'])['error_code'] == 'PHOTO_UPLOAD_TIMEOUT'


def test_generic_device_failure_without_server_evidence_never_guesses_cause(setup: dict) -> None:
    with connected(setup) as ws:
        create(setup)
        command = ws.receive_json()
        ws.send_json(env(type_='photo_result', request_id=command['request_id'], payload={
            'status': 'error', 'error_code': 'PHOTO_UPLOAD_FAILED', 'error_message': 'untrusted device guess'}))
        sync(ws)
        row = setup['client'].get('/api/v1/photos/' + command['request_id'], headers=setup['headers']).json()
        assert row['error_code'] == 'PHOTO_UPLOAD_FAILED'
        assert '상세 원인은 전달하지 않았습니다' in row['message']
        assert all(word not in row['message'] for word in ('크기', '해상도', '메타데이터', 'untrusted'))
