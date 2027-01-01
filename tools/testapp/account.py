"""An account with made-up music's token in a new data folder: python tools/testapp/account.py <data folder>"""
import pathlib, secrets, sys
from sheeets.server import auth
from sheeets.server.config import Settings
from sheeets.server.store import Store
data = pathlib.Path(sys.argv[1]); data.mkdir(parents=True, exist_ok=True)
store = Store(Settings(data=data))
account = auth.create_account(store, "test", secrets.token_urlsafe(16))
(data / "token").write_text(auth.new_token(store, account, "test app"))
