"""E-07: readable device credentials retain hashing and existing CLI behavior."""
from __future__ import annotations

import re

from server.app import provision
from server.app.db import Database, hash_token


def test_provision_generates_readable_token_and_stores_only_hash(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "devices.db"
    monkeypatch.setattr("sys.argv", ["provision", "--device-id", "phone002", "--db", str(path)])
    provision.main()
    lines = capsys.readouterr().out.splitlines()
    token_lines = [line for line in lines if line.startswith("token=")]
    assert len(token_lines) == 1
    token = token_lines[0].split("=", 1)[1].split()[0]
    assert re.fullmatch(r"(?:[a-z]+-){4}\d{4}-\d{4}-\d{4}", token)
    assert len(set(provision.TOKEN_WORDS)) >= 128
    assert all(word in provision.TOKEN_WORDS for word in token.split("-")[:4])
    db = Database(str(path))
    try:
        assert db.verify_device_token("phone002", token)
        assert not db.verify_device_token("phone002", "wrong-token")
        assert db.get_device("phone002")["token_hash"] == hash_token(token)
        assert token.encode() not in path.read_bytes()
    finally:
        db.conn.close()


def test_custom_token_and_other_devices_are_preserved(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "devices.db"
    db = Database(str(path))
    try:
        db.upsert_device("phone001", "existing-test-token")
        monkeypatch.setattr("sys.argv", ["provision", "--device-id", "phone002", "--db", str(path),
                                         "--token", "custom-test-token"])
        provision.main()
        capsys.readouterr()
        assert db.verify_device_token("phone002", "custom-test-token")
        assert db.verify_device_token("phone001", "existing-test-token")
    finally:
        db.conn.close()
