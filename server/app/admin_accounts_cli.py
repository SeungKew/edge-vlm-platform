"""추가 관리자 생성/비밀번호 재설정. 원문 비밀번호는 숨김 입력만 사용한다."""
from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sqlite3

from . import config
from .admin_accounts import create_account, reset_password
from .db import Database


def main() -> None:
    parser = argparse.ArgumentParser(description='동일 권한의 추가 관리자 계정 관리')
    parser.add_argument('action', choices=['create', 'reset-password'])
    parser.add_argument('--username', required=True, help='추가 관리자 계정명')
    parser.add_argument('--db', default=config.DB_PATH, help='서버와 같은 SQLite 경로')
    args = parser.parse_args()
    # 입력을 숨길 수 없는 파이프/비대화식 입력은 거부한다.
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('비밀번호: ')
            confirmation = getpass.getpass('비밀번호 확인: ')
    except (EOFError, getpass.GetPassWarning):
        parser.exit(1, '숨김 입력 가능한 터미널에서 실행하세요.\n')
    if not secrets.compare_digest(password.encode(), confirmation.encode()):
        parser.exit(1, '비밀번호 확인이 일치하지 않습니다.\n')
    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    store = Database(args.db)
    try:
        operation = create_account if args.action == 'create' else reset_password
        operation(store, args.username, password)
    except ValueError as exc:
        parser.exit(1, str(exc) + '\n')
    except sqlite3.Error:
        parser.exit(1, '계정 저장에 실패했습니다. DB 경로와 접근 권한을 확인하세요.\n')
    finally:
        store.conn.close()
    print('관리자 계정을 생성했습니다.' if args.action == 'create' else '비밀번호를 재설정했습니다. 기존 로그인 토큰은 서버 재시작까지 유효합니다.')


if __name__ == '__main__':
    main()
