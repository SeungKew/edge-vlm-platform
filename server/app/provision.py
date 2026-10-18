"""Provision a device token (prints plaintext once; only the hash is stored)."""
from __future__ import annotations

import argparse
import os
import secrets
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from server.app import config
from server.app.db import Database


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--token", default=None, help="Use given token instead of generating")
    ap.add_argument("--db", default=config.DB_PATH)
    args = ap.parse_args()
    token = args.token or secrets.token_urlsafe(32)
    os.makedirs(os.path.dirname(os.path.abspath(args.db)) or ".", exist_ok=True)
    Database(args.db).upsert_device(args.device_id, token, args.name)
    print(f"device_id={args.device_id}")
    print(f"token={token}  # store securely; server keeps only the hash")


if __name__ == "__main__":
    main()
