"""The throwaway server of the tablet run: made-up pieces only, this PC only (the tablet reaches it through adb), and where the bars are on the
made-up originals, which no engine read.   python serve.py <data folder> [port=8153]"""
import json, pathlib, re, sys
import uvicorn
from sheeets.server.app import create_app
from sheeets.server.config import Settings
data, port = pathlib.Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8153
app = create_app(Settings(data=data)); WHERE = data / "boxes.json"
async def over(scope, receive, send):
    at = re.fullmatch(r"/api/versions/([^/]+)/bars", scope.get("path", "")) if scope["type"] == "http" else None
    boxes = json.loads(WHERE.read_text()).get(at[1]) if at and WHERE.exists() else None
    if boxes is None or scope["method"] != "GET": return await app(scope, receive, send)
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"access-control-allow-origin", b"*")]})
    await send({"type": "http.response.body", "body": json.dumps(boxes).encode()})
uvicorn.run(over, host="127.0.0.1", port=port, log_level="info")
