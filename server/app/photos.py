"""E-23: request-bound raw JPEG uploads; permission remains local to the phone."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from . import auth, protocol
from .connections import ConnectionManager
from .db import Database, _lock
from .monitor_jobs import MonitorService

MAX_BYTES = 2 * 1024 * 1024
MAX_EDGE = 1280
MAX_ACTIVE = 4
MAX_STORED = 64
UPLOAD_READ_TIMEOUT = 15
ACTIVE = ('pending', 'accepted')
NO_STORE = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
MESSAGES = {
    'PHOTO_SHARING_DISABLED': '현장 사진 공유가 허용되지 않았습니다.',
    'PHOTO_NOT_SUPPORTED': '이 장치는 현장 사진 공유 기능을 지원하지 않습니다.',
    'DEVICE_OFFLINE': '장치가 오프라인이거나 연결이 변경됐습니다.',
    'DEVICE_BUSY': '장치가 카메라를 사용 중입니다. 잠시 후 다시 시도하세요.',
    'CAMERA_UNAVAILABLE': '장치 카메라를 사용할 수 없습니다.',
    'PHOTO_RATE_LIMITED': '사진 요청 또는 임시 저장 한도에 도달했습니다. 잠시 후 다시 시도하세요.',
    'PHOTO_ACK_TIMEOUT': '장치가 사진 요청에 응답하지 않았습니다.',
    'PHOTO_TIMEOUT': '사진 요청 시간이 초과됐습니다.',
    'PHOTO_EXPIRED': '사진 요청이 만료됐습니다.',
    'PHOTO_REQUEST_CLOSED': '이미 종료된 사진 요청입니다.',
    'PHOTO_TOO_LARGE': '사진은 최대 2MiB까지 전송할 수 있습니다.',
    'PHOTO_FORMAT_UNSUPPORTED': '전송된 사진 파일이 JPEG 형식이 아닙니다.',
    'PHOTO_CONTENT_TYPE_INVALID': '사진 업로드의 Content-Type은 image/jpeg여야 합니다.',
    'PHOTO_INVALID_IMAGE': 'JPEG 사진 파일이 손상되어 읽을 수 없습니다.',
    'PHOTO_RESOLUTION_EXCEEDED': '사진의 긴 변이 최대 1280px를 초과했습니다.',
    'PHOTO_METADATA_FORBIDDEN': '사진에 허용되지 않은 메타데이터가 포함되어 있습니다.',
    'PHOTO_TRAILING_DATA': 'JPEG 사진의 끝에 추가 데이터가 포함되어 있습니다.',
    'PHOTO_EMPTY_IMAGE': '전송된 사진 파일이 비어 있습니다.',
    'PHOTO_LENGTH_REQUIRED': '사진 업로드에 Content-Length 헤더가 없습니다.',
    'PHOTO_LENGTH_INVALID': '사진 업로드의 Content-Length 헤더가 올바르지 않습니다.',
    'PHOTO_LENGTH_MISMATCH': '전송된 사진 크기가 Content-Length와 일치하지 않습니다.',
    'PHOTO_CAPTURE_TIME_INVALID': '사진 촬영 시각 헤더는 타임존을 포함한 날짜·시간이어야 합니다.',
    'PHOTO_HASH_INVALID': '사진 SHA256 헤더는 소문자 16진수 64자리여야 합니다.',
    'PHOTO_UPLOAD_TIMEOUT': '사진 업로드 본문을 받는 시간이 초과됐습니다.',
    'PHOTO_HASH_MISMATCH': '사진 검증값이 일치하지 않습니다.',
    'PHOTO_UPLOAD_CONFLICT': '동일 요청에 다른 사진을 업로드할 수 없습니다.',
    'PHOTO_UPLOAD_FAILED': '스마트폰이 사진 업로드 실패를 보고했지만 상세 원인은 전달하지 않았습니다.',
    'PHOTO_CONTENT_GONE': '사진이 만료되었거나 삭제됐습니다. 새 사진을 요청하세요.',
    'PHOTO_NOT_READY': '사진이 아직 준비되지 않았습니다.',
    'SERVER_RESTARTED': '서버가 재시작됐습니다. 새 사진을 요청하세요.',
    'UNAUTHORIZED': '사진 업로드 장치 인증에 실패했습니다.',
    'INVALID_PAYLOAD': '사진 요청 형식이 올바르지 않습니다.',
}
UPLOAD_REJECTIONS = {
    'PHOTO_TOO_LARGE', 'PHOTO_FORMAT_UNSUPPORTED', 'PHOTO_CONTENT_TYPE_INVALID', 'PHOTO_INVALID_IMAGE', 'PHOTO_HASH_MISMATCH',
    'PHOTO_RESOLUTION_EXCEEDED', 'PHOTO_METADATA_FORBIDDEN', 'PHOTO_TRAILING_DATA', 'PHOTO_EMPTY_IMAGE',
    'PHOTO_LENGTH_REQUIRED', 'PHOTO_LENGTH_INVALID', 'PHOTO_LENGTH_MISMATCH',
    'PHOTO_CAPTURE_TIME_INVALID', 'PHOTO_HASH_INVALID', 'PHOTO_UPLOAD_TIMEOUT',
}


def now() -> datetime:
    return datetime.now(timezone.utc)


class PhotoError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code
        self.message = MESSAGES.get(code, '사진 요청을 처리할 수 없습니다.')
        super().__init__(code)


def validate_jpeg(data: bytes) -> tuple[int, int]:
    """Parse all segments, reject metadata/trailing images, then actually decode JPEG."""
    try:
        if not data.startswith(b'\xff\xd8'):
            raise PhotoError(415, 'PHOTO_FORMAT_UNSUPPORTED')
        pos, scan, ended = 2, False, False
        while pos < len(data):
            if scan:
                pos = data.index(b'\xff', pos)
            elif data[pos] != 255:
                raise ValueError('bad marker')
            while pos < len(data) and data[pos] == 255:
                pos += 1
            marker = data[pos]
            pos += 1
            if scan and (marker == 0 or 0xD0 <= marker <= 0xD7):
                continue
            scan = False
            if marker == 0xD9:
                if pos != len(data):
                    raise PhotoError(422, 'PHOTO_TRAILING_DATA')
                ended = True
                break
            if marker in (0, 0xD8) or 0xD0 <= marker <= 0xD7:
                raise ValueError('unexpected marker')
            size = int.from_bytes(data[pos:pos + 2], 'big')
            if size < 2 or pos + size > len(data):
                raise ValueError('truncated segment')
            if marker == 0xFE or 0xE0 <= marker <= 0xEF:
                if not (marker == 0xE0 and data[pos + 2:pos + 7] == b'JFIF\x00'):
                    raise PhotoError(422, 'PHOTO_METADATA_FORBIDDEN')
                if size < 16 or size != 16 + 3 * data[pos + 14] * data[pos + 15]:
                    raise ValueError('bad jfif')
                if data[pos + 14] or data[pos + 15]:
                    raise PhotoError(422, 'PHOTO_METADATA_FORBIDDEN')
            pos += size
            scan = marker == 0xDA
        if not ended:
            raise ValueError('missing end')
        with Image.open(io.BytesIO(data), formats=['JPEG']) as image:
            width, height = image.size
            if width > MAX_EDGE or height > MAX_EDGE:
                raise PhotoError(422, 'PHOTO_RESOLUTION_EXCEEDED')
            image.load()
            return width, height
    except Image.DecompressionBombError as exc:
        raise PhotoError(422, 'PHOTO_RESOLUTION_EXCEEDED') from exc
    except (ValueError, OSError, IndexError) as exc:
        raise PhotoError(422, 'PHOTO_INVALID_IMAGE') from exc


class PhotoService:
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self.lock = asyncio.Lock()
        self.connections: dict[str, WebSocket] = {}
        self.uploads: set[str] = set()
        self.deletions: set[Path] = set()

    def directory(self, store: Database) -> Path:
        return Path(store.path).absolute().with_name(Path(store.path).name + '.photos')

    def path(self, store: Database, rid: str) -> Path:
        return self.directory(store) / (str(uuid.UUID(rid)) + '.jpg')

    async def startup(self, store: Database) -> None:
        def prepare() -> None:
            directory = self.directory(store)
            if directory.is_symlink():
                raise RuntimeError('Invalid photo storage directory')
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.chmod(0o700)
            for path in directory.iterdir():
                if re.fullmatch(r'[0-9a-f-]{36}\.(jpg|part)', path.name):
                    path.unlink(missing_ok=True)
        await run_in_threadpool(prepare)
        with _lock, store.conn:
            store.conn.execute("UPDATE photo_requests SET status='failed',error_code='SERVER_RESTARTED',completed_at=?"
                               " WHERE status IN ('pending','accepted')", (now().isoformat(),))
            store.conn.execute('UPDATE photo_requests SET available=0')
        self.connections.clear()
        self.uploads.clear()

    def row(self, store: Database, rid: str) -> dict:
        with _lock:
            row = store.conn.execute('SELECT * FROM photo_requests WHERE request_id=?', (rid,)).fetchone()
        if row is None:
            raise PhotoError(404, 'INVALID_PAYLOAD')
        return dict(row)

    def public(self, row: dict) -> dict:
        fields = ('request_id', 'device_id', 'status', 'error_code', 'created_at', 'expires_at',
                  'completed_at', 'capture_timestamp', 'content_expires_at', 'byte_length', 'width', 'height')
        result = {key: row[key] for key in fields}
        result.update(content_type='image/jpeg' if row['status'] == 'completed' else None,
                      availability='available' if row['available'] else 'pending' if row['status'] in ACTIVE else 'unavailable',
                      content_path=f"/api/v1/photos/{row['request_id']}/content" if row['available'] else None)
        if row['error_code']:
            result['message'] = MESSAGES.get(row['error_code'], '사진 요청에 실패했습니다.')
        return result

    def finish_error(self, store: Database, rid: str, code: str, status: str = 'failed') -> None:
        with _lock, store.conn:
            if code == 'PHOTO_UPLOAD_FAILED':
                previous = store.conn.execute('SELECT upload_error_code FROM photo_requests WHERE request_id=?', (rid,)).fetchone()
                if previous is not None and previous['upload_error_code'] in UPLOAD_REJECTIONS:
                    code = previous['upload_error_code']
            store.conn.execute('UPDATE photo_requests SET status=?,error_code=?,completed_at=?'
                               " WHERE request_id=? AND status IN ('pending','accepted')",
                               (status, code, now().isoformat(), rid))

    async def sweep(self, store: Database) -> None:
        async with self.lock:
            stamp = now()
            with _lock:
                rows = [dict(r) for r in store.conn.execute('SELECT * FROM photo_requests')]
            for row in rows:
                rid = row['request_id']
                if row['status'] in ACTIVE:
                    ack_due = datetime.fromisoformat(row['created_at']) + timedelta(seconds=5)
                    if datetime.fromisoformat(row['expires_at']) <= stamp:
                        self.finish_error(store, rid, 'PHOTO_TIMEOUT', 'timed_out')
                    elif row['status'] == 'pending' and ack_due <= stamp:
                        self.finish_error(store, rid, 'PHOTO_ACK_TIMEOUT', 'timed_out')
                if row['available'] and datetime.fromisoformat(row['content_expires_at']) <= stamp:
                    self.invalidate(store, row)
                if datetime.fromisoformat(row['created_at']) + timedelta(hours=24) <= stamp:
                    self.invalidate(store, row)
                    with _lock, store.conn:
                        store.conn.execute('DELETE FROM photo_requests WHERE request_id=?', (rid,))
                    self.connections.pop(rid, None)
            await self.clean_files()

    def invalidate(self, store: Database, row: dict) -> None:
        with _lock, store.conn:
            store.conn.execute('UPDATE photo_requests SET available=0 WHERE request_id=?', (row['request_id'],))
        self.deletions.add(self.path(store, row['request_id']))

    async def clean_files(self) -> None:
        for path in tuple(self.deletions):
            try:
                await run_in_threadpool(path.unlink, missing_ok=True)
            except OSError:
                continue  # Keep for the next sweep; availability already blocks access.
            self.deletions.discard(path)

    async def disconnect(self, store: Database, device_id: str) -> None:
        async with self.lock:
            with _lock:
                rows = [dict(r) for r in store.conn.execute('SELECT * FROM photo_requests WHERE device_id=?', (device_id,))]
            for row in rows:
                self.finish_error(store, row['request_id'], 'DEVICE_OFFLINE')
                self.invalidate(store, row)
                self.connections.pop(row['request_id'], None)
            await self.clean_files()

    async def submit(self, store: Database, device_id: str, key: str, owner: str) -> dict:
        if not protocol.sms_uuid(key) or not protocol.DEVICE_ID_RE.fullmatch(device_id):
            raise PhotoError(422, 'INVALID_PAYLOAD')
        await self.sweep(store)
        async with self.lock:
            with _lock:
                old = store.conn.execute('SELECT * FROM photo_requests WHERE owner_id=? AND device_id=? AND request_key=?',
                                         (owner, device_id, key)).fetchone()
            if old is not None:
                return self.public(dict(old))
            if self.deletions:
                raise PhotoError(503, 'INTERNAL_ERROR')  # Do not grow storage while deletion is failing.
            if store.get_device(device_id) is None:
                raise PhotoError(404, 'DEVICE_OFFLINE')
            ws = await self.manager.get(device_id)
            if ws is None:
                raise PhotoError(409, 'DEVICE_OFFLINE')
            if not await self.manager.supports(device_id, ws, 'photo_v1'):
                raise PhotoError(409, 'PHOTO_NOT_SUPPORTED')
            with _lock:
                active = store.conn.execute("SELECT device_id FROM photo_requests WHERE status IN ('pending','accepted')").fetchall()
                stored = store.conn.execute('SELECT COUNT(*) FROM photo_requests WHERE available=1').fetchone()[0]
            if len(active) >= MAX_ACTIVE or any(r['device_id'] == device_id for r in active) or stored + len(active) >= MAX_STORED:
                raise PhotoError(429, 'PHOTO_RATE_LIMITED')
            stamp, rid, command_id = now(), str(uuid.uuid4()), str(uuid.uuid4())
            expires = (stamp + timedelta(seconds=60)).isoformat()
            command = {'protocol_version': '1.0', 'type': 'photo_capture', 'message_id': command_id,
                       'device_id': device_id, 'timestamp': stamp.isoformat(), 'request_id': rid,
                       'payload': {'capture_mode': 'fresh_frame', 'timeout_sec': 60, 'expires_at': expires,
                           'content_type': 'image/jpeg', 'max_bytes': MAX_BYTES, 'max_long_edge': MAX_EDGE,
                           'upload_path': f'/api/v1/devices/{device_id}/photos/{rid}/content'}}
            with _lock, store.conn:
                store.conn.execute('INSERT INTO photo_requests(request_id,owner_id,request_key,device_id,command_message_id,'
                                   "created_at,expires_at,status) VALUES(?,?,?,?,?,?,?,'pending')",
                                   (rid, owner, key, device_id, command_id, stamp.isoformat(), expires))
            self.connections[rid] = ws
        try:
            async with asyncio.timeout(5):
                if not await self.manager.supports(device_id, ws, 'photo_v1'):
                    raise OSError('connection replaced')
                await ws.send_text(json.dumps(command))
        except asyncio.CancelledError:
            self.finish_error(store, rid, 'DEVICE_OFFLINE')
            raise
        except Exception:
            self.finish_error(store, rid, 'DEVICE_OFFLINE')
        return self.public(self.row(store, rid))

    async def get(self, store: Database, rid: str, owner: str) -> dict:
        await self.sweep(store)
        row = self.row(store, rid)
        if row['owner_id'] != owner:
            raise PhotoError(404, 'INVALID_PAYLOAD')
        return row

    async def record(self, store: Database, ws: WebSocket, message: dict) -> None:
        await self.sweep(store)
        async with self.lock:
            rid = message['request_id']
            row = self.row(store, rid)
            if self.connections.get(rid) is not ws or row['device_id'] != message['device_id']:
                raise PhotoError(422, 'INVALID_PAYLOAD')
            payload = message['payload']
            if message['type'] == 'ack':
                if row['command_message_id'] == payload['ack_message_id']:
                    with _lock, store.conn:
                        store.conn.execute("UPDATE photo_requests SET status='accepted' WHERE request_id=? AND status='pending'", (rid,))
            elif payload['status'] == 'error':
                self.finish_error(store, rid, payload['error_code'])
            elif row['status'] == 'completed':
                if any(payload[k] != row[k] for k in ('sha256', 'byte_length', 'capture_timestamp')):
                    raise PhotoError(422, 'INVALID_PAYLOAD')
            else:
                raise PhotoError(422, 'INVALID_PAYLOAD')  # WS success cannot create a photo.

    async def check_upload(self, store: Database, device_id: str, rid: str) -> dict:
        row = self.row(store, rid)
        if row['device_id'] != device_id:
            raise PhotoError(403, 'INVALID_PAYLOAD')
        ws = self.connections.get(rid)
        if ws is None or not await self.manager.supports(device_id, ws, 'photo_v1'):
            raise PhotoError(409, 'DEVICE_OFFLINE')
        if row['status'] == 'completed':
            if not row['available'] or datetime.fromisoformat(row['content_expires_at']) <= now():
                raise PhotoError(410, 'PHOTO_CONTENT_GONE')
        elif datetime.fromisoformat(row['expires_at']) <= now():
            raise PhotoError(410, 'PHOTO_EXPIRED')
        elif row['status'] not in ACTIVE:
            raise PhotoError(409, 'PHOTO_REQUEST_CLOSED')
        return row

    async def upload(self, store: Database, device_id: str, rid: str, request: Request) -> JSONResponse:
        credential = request.headers.get('authorization', '')
        if not credential.startswith('Bearer ') or not store.verify_device_token(device_id, credential[7:]):
            raise PhotoError(401, 'UNAUTHORIZED')
        await self.sweep(store)
        async with self.lock:
            row = await self.check_upload(store, device_id, rid)
            if rid in self.uploads or len(self.uploads) >= MAX_ACTIVE:
                raise PhotoError(429, 'PHOTO_RATE_LIMITED')
            self.uploads.add(rid)
        try:
            headers = request.headers
            if headers.get('content-type') != 'image/jpeg':
                raise PhotoError(415, 'PHOTO_CONTENT_TYPE_INVALID')
            length = headers.get('content-length')
            if length is None:
                raise PhotoError(411, 'PHOTO_LENGTH_REQUIRED')
            if not re.fullmatch(r'[0-9]{1,10}', length):
                raise PhotoError(422, 'PHOTO_LENGTH_INVALID')
            size = int(length)
            if size > MAX_BYTES:
                raise PhotoError(413, 'PHOTO_TOO_LARGE')
            if size < 1:
                raise PhotoError(422, 'PHOTO_EMPTY_IMAGE')
            capture = headers.get('x-photo-capture-timestamp', '')
            digest = headers.get('x-photo-sha256', '')
            if not protocol._has_tz(capture):
                raise PhotoError(422, 'PHOTO_CAPTURE_TIME_INVALID')
            if not re.fullmatch('[0-9a-f]{64}', digest):
                raise PhotoError(422, 'PHOTO_HASH_INVALID')
            deadline = datetime.fromisoformat(row['content_expires_at'] if row['status'] == 'completed' else row['expires_at'])
            timeout = min(UPLOAD_READ_TIMEOUT, max(0, (deadline - now()).total_seconds()))
            try:
                async with asyncio.timeout(timeout):
                    data = bytearray()
                    async for chunk in request.stream():
                        if len(data) + len(chunk) > MAX_BYTES:
                            raise PhotoError(413, 'PHOTO_TOO_LARGE')
                        if len(data) + len(chunk) > size:
                            raise PhotoError(422, 'PHOTO_LENGTH_MISMATCH')
                        data.extend(chunk)
                    if len(data) != size:
                        raise PhotoError(422, 'PHOTO_LENGTH_MISMATCH')
                    if hashlib.sha256(data).hexdigest() != digest:
                        raise PhotoError(422, 'PHOTO_HASH_MISMATCH')
                    width, height = await run_in_threadpool(validate_jpeg, bytes(data))
                async with self.lock:
                    row = await self.check_upload(store, device_id, rid)
                    duplicate = row['status'] == 'completed'
                    if duplicate:
                        if (row['sha256'], row['byte_length'], row['capture_timestamp']) != (digest, size, capture):
                            raise PhotoError(409, 'PHOTO_UPLOAD_CONFLICT')
                    else:
                        path = self.path(store, rid)
                        partial = path.with_suffix('.part')
                        def save() -> None:
                            with partial.open('xb') as file:
                                os.chmod(partial, 0o600)
                                file.write(data)
                                file.flush()
                                os.fsync(file.fileno())
                            os.replace(partial, path)
                        try:
                            await run_in_threadpool(save)
                            await self.check_upload(store, device_id, rid)
                            stamp = now()
                            with _lock, store.conn:
                                store.conn.execute("UPDATE photo_requests SET status='completed',completed_at=?,capture_timestamp=?,"
                                    'content_expires_at=?,sha256=?,byte_length=?,width=?,height=?,available=1,upload_error_code=NULL WHERE request_id=?',
                                    (stamp.isoformat(), capture, (stamp + timedelta(minutes=5)).isoformat(), digest, size, width, height, rid))
                        except BaseException:
                            self.deletions.update((path, partial))
                            await self.clean_files()
                            raise
                    saved = self.row(store, rid)
                    return JSONResponse(status_code=200 if duplicate else 201, headers=NO_STORE, content={
                        'request_id': rid, 'status': 'completed', 'duplicate': duplicate, 'sha256': digest,
                        'byte_length': size, 'received_at': saved['completed_at'], 'content_expires_at': saved['content_expires_at']})
            except TimeoutError as exc:
                if deadline <= now():
                    raise PhotoError(410, 'PHOTO_EXPIRED') from exc
                raise PhotoError(408, 'PHOTO_UPLOAD_TIMEOUT') from exc
        except PhotoError as exc:
            # The token and request/connection were checked before entering this block.
            # Keep only a known server diagnosis, never arbitrary device error text.
            if exc.code in UPLOAD_REJECTIONS:
                with _lock, store.conn:
                    store.conn.execute('UPDATE photo_requests SET upload_error_code=?'
                                       " WHERE request_id=? AND status IN ('pending','accepted')", (exc.code, rid))
            raise
        finally:
            self.uploads.discard(rid)

    async def content(self, store: Database, rid: str, owner: str) -> Response:
        row = await self.get(store, rid, owner)
        if row['status'] in ACTIVE:
            raise PhotoError(409, 'PHOTO_NOT_READY')
        if not row['available']:
            raise PhotoError(410, 'PHOTO_CONTENT_GONE')
        try:
            data = await run_in_threadpool(self.path(store, rid).read_bytes)
        except FileNotFoundError as exc:
            self.invalidate(store, row)
            raise PhotoError(410, 'PHOTO_CONTENT_GONE') from exc
        # Re-check after disk I/O: disconnect/TTL cannot publish a stale read.
        row = await self.get(store, rid, owner)
        ws = self.connections.get(rid)
        if not row['available'] or ws is None or not await self.manager.supports(row['device_id'], ws, 'photo_v1'):
            raise PhotoError(410, 'PHOTO_CONTENT_GONE')
        return Response(data, media_type='image/jpeg', headers=NO_STORE)


def build_photo_router(get_db: Callable[[], Database], service: PhotoService) -> APIRouter:
    router = APIRouter()

    @router.post('/api/v1/devices/{device_id}/photos', dependencies=[Depends(auth.require_admin)])
    async def create(device_id: str, body: dict, authorization: str | None = Header(default=None),
                     idempotency_key: str | None = Header(default=None)) -> JSONResponse:
        if body or idempotency_key is None:
            raise PhotoError(422, 'INVALID_PAYLOAD')
        store = get_db()
        row = await service.submit(store, device_id, idempotency_key, MonitorService(store).owner(authorization))
        return JSONResponse(row, status_code=202, headers=NO_STORE)

    @router.get('/api/v1/photos/{rid}', dependencies=[Depends(auth.require_admin)])
    async def status(rid: str, authorization: str | None = Header(default=None)) -> JSONResponse:
        store = get_db()
        row = await service.get(store, rid, MonitorService(store).owner(authorization))
        return JSONResponse(service.public(row), headers=NO_STORE)

    @router.get('/api/v1/photos/{rid}/content', dependencies=[Depends(auth.require_admin)])
    async def content(rid: str, authorization: str | None = Header(default=None)) -> Response:
        store = get_db()
        return await service.content(store, rid, MonitorService(store).owner(authorization))

    @router.put('/api/v1/devices/{device_id}/photos/{rid}/content')
    async def upload(device_id: str, rid: str, request: Request) -> JSONResponse:
        return await service.upload(get_db(), device_id, rid, request)

    return router
