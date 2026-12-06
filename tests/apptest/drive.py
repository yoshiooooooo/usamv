"""CDP driver for the ScreenShare app inside usamv/apptest: python3 drive.py '<js expression>'
Evaluates the expression (awaiting promises) in the panel page and prints the JSON result."""
import json, sys, time, urllib.request, websocket
for _ in range(60):
    try:
        tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json"))
        t = [x for x in tabs if x.get("url", "").endswith("/ui/index.html")]
        if t: break
    except Exception: pass
    time.sleep(0.5)
ws = websocket.create_connection(t[0]["webSocketDebuggerUrl"], timeout=60)
if sys.argv[1] == "--reload":
    ws.send(json.dumps({"id": 1, "method": "Page.reload", "params": {"ignoreCache": True}}))
else:
    ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": sys.argv[1], "awaitPromise": True, "returnByValue": True}}))
while True:
    m = json.loads(ws.recv())
    if m.get("id") == 1:
        r = m["result"]
        print(json.dumps(r.get("result", {}).get("value", r.get("exceptionDetails")) if isinstance(r, dict) else r, ensure_ascii=False)); break
