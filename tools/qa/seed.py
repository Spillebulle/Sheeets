"""A data folder with an account, a device token and a worker token, made by the code on PYTHONPATH.

    PYTHONPATH=<tree>/src python tools/qa/seed.py <data> <token-file> <worker-token-file>
"""
import sys
from pathlib import Path

from sheeets.server import auth
from sheeets.server.config import Settings
from sheeets.server.store import Store

data, token, worker = map(Path, sys.argv[1:4])
data.mkdir(parents=True, exist_ok=True)
store = Store(Settings(data=data))
account = auth.create_account(store, "qa", "made-up-password")
token.write_text(auth.new_token(store, account, "qa"))
worker.write_text(auth.new_token(store, account, "reader", kind="worker"))
print("seeded", data)
