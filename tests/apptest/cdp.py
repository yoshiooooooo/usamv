"""Minimal Chrome DevTools Protocol client for the UI tests."""
import base64, json, time, urllib.request, websocket

class Page:
    def __init__(self, port, match):
        for _ in range(80):
            try:
                t = [x for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")) if x.get("type") == "page" and match in x.get("url", "")]
                if t: break
            except Exception: pass
            time.sleep(0.5)
        self.ws = websocket.create_connection(t[0]["webSocketDebuggerUrl"], timeout=120)
        self.n = 0; self.errors = []
        self.call("Runtime.enable"); self.call("Page.enable")
    def call(self, method, **params):
        self.n += 1; i = self.n
        self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("method") == "Runtime.exceptionThrown":
                self.errors.append(m["params"]["exceptionDetails"].get("exception", {}).get("description", "exception"))
            if m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                self.errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"]))
            if m.get("id") == i: return m.get("result", {})
    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"])
        return r.get("result", {}).get("value")
    def wait(self, expr, timeout=30):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.js(expr): return True
            time.sleep(0.3)
        raise TimeoutError(expr)
    def shot(self, path, full=False):
        p = {"format": "png"}
        if full:
            m = self.call("Page.getLayoutMetrics")["cssContentSize"]
            p.update(clip={"x": 0, "y": 0, "width": m["width"], "height": m["height"], "scale": 1}, captureBeyondViewport=True)
        open(path, "wb").write(base64.b64decode(self.call("Page.captureScreenshot", **p)["data"]))
