"""Headless Edge QA for the generated local replay; no user browser profile."""

import base64
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen


def check_browser(index, output):
    from websockets.sync.client import connect
    edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
    if not edge.exists():
        edge = Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe")
    if not edge.exists():
        raise RuntimeError("Headless Edge unavailable; browser QA must be recorded separately")
    output = Path(output).resolve(); output.mkdir(parents=True, exist_ok=False)
    profile = output / "profile"
    command = [str(edge), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-background-networking", "--disable-extensions",
               "--remote-debugging-port=0", "--remote-allow-origins=*", "--user-data-dir="+str(profile), Path(index).resolve().as_uri()]
    with (output / "browser.log").open("wb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            deadline = time.monotonic()+20
            while not (profile / "DevToolsActivePort").exists():
                if time.monotonic() > deadline or process.poll() is not None:
                    raise RuntimeError("Headless browser did not start")
                time.sleep(.1)
            port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
            with urlopen("http://127.0.0.1:"+port+"/json/list", timeout=5) as response:
                page = next(p for p in json.load(response) if p["type"] == "page")
            with connect(page["webSocketDebuggerUrl"], proxy=None, open_timeout=5, max_size=16*1024*1024) as socket:
                counter, exceptions, requests = 0, [], []
                def rpc(method, params=None):
                    nonlocal counter
                    counter += 1; identifier = counter
                    socket.send(json.dumps({"id": identifier, "method": method, "params": params or {}}))
                    while True:
                        message = json.loads(socket.recv(timeout=10))
                        if message.get("method") == "Runtime.exceptionThrown": exceptions.append(message)
                        if message.get("method") == "Network.requestWillBeSent": requests.append(message["params"]["request"]["url"])
                        if message.get("id") == identifier:
                            if "error" in message: raise RuntimeError(str(message["error"]))
                            return message.get("result", {})
                def evaluate(expression):
                    value = rpc("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
                    if "exceptionDetails" in value: raise RuntimeError(str(value["exceptionDetails"]))
                    return value["result"].get("value")
                rpc("Runtime.enable"); rpc("Network.enable")
                while not evaluate("document.documentElement.dataset.replayReady === 'true'"):
                    if time.monotonic() > deadline: raise RuntimeError("Replay JS/CSP failed to initialize")
                    time.sleep(.1)
                rpc("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1100, "deviceScaleFactor": 1, "mobile": False})
                initial = evaluate("document.getElementById('step-count').textContent")
                evaluate("document.getElementById('next').click()")
                assert evaluate("document.getElementById('slider').value") == "1"
                evaluate("document.getElementById('previous').click()")
                assert evaluate("document.getElementById('slider').value") == "0"
                evaluate("document.getElementById('play').click()")
                time.sleep(2.1)
                assert int(evaluate("document.getElementById('slider').value")) >= 1
                evaluate("document.getElementById('play').click()")
                assert evaluate("document.getElementById('play').textContent") == "Play"
                shots = []
                for case_index, name, outcome in ((0, "supported", "Benign"), (1, "uncertain", "Insufficient evidence"), (2, "failure", "No diagnosis")):
                    evaluate(f"document.getElementById('case-select').value='{case_index}';document.getElementById('case-select').dispatchEvent(new Event('change'))")
                    assert evaluate("document.getElementById('slider').value") == "0"
                    evaluate("document.getElementById('slider').value=document.getElementById('slider').max;document.getElementById('slider').dispatchEvent(new Event('input'))")
                    assert outcome in evaluate("document.getElementById('stage').textContent")
                    shot = rpc("Page.captureScreenshot", {"format": "png"})["data"]
                    (output / (name+".png")).write_bytes(base64.b64decode(shot)); shots.append(name+".png")
                rpc("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 1100, "deviceScaleFactor": 1, "mobile": True})
                evaluate("document.getElementById('case-select').value='0';document.getElementById('case-select').dispatchEvent(new Event('change'))")
                assert evaluate("document.body.scrollWidth <= window.innerWidth+1")
                (output / "mobile.png").write_bytes(base64.b64decode(rpc("Page.captureScreenshot", {"format": "png"})["data"]))
                assert not exceptions
                assert not [url for url in requests if url.startswith(("http:", "https:"))]
                return {"browser": str(edge), "command": command, "initial_step": initial,
                        "checks": ["CSP/JSON initialization", "next/previous", "timed play/pause", "case selection", "slider/final outcomes", "mobile no horizontal overflow", "no JS exception or page HTTP requests"],
                        "screenshots": [*shots, "mobile.png"]}
        finally:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
