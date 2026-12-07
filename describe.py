"""
Picture descriptions from Gemini Nano, the AI model Google Chrome downloads to
run on this computer. Nothing is sent anywhere: MastMuffin starts a hidden
copy of Chrome with its own settings folder, which borrows the model your
Chrome already downloaded, and asks it through Chrome's Prompt API.

Describer().describe(image bytes, mime type) gives the text; it blocks for a
few seconds (about half a minute the first time, while the model loads), so
call it from a worker thread. Chrome is closed after a few idle minutes, or
by close().
"""
import base64
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import subprocess
import threading
import time
import urllib.request

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
CHROME_DATA = os.path.join(LOCAL, "Google", "Chrome", "User Data")
MODEL_DIR = "OptGuideOnDeviceModel"
PROFILE = os.path.join(LOCAL, "MastMuffin", "Gemini")
PAGE_URL = "https://mastmuffin.invalid/"  # never fetched: Chrome is told to answer it itself
IDLE_SECONDS = 5 * 60
FEATURES = ("OptimizationGuideOnDeviceModel:BypassPerfRequirement/true,"
            "AIPromptAPI,AIPromptAPIMultimodalInput")

INSTRUCTIONS = ("You describe pictures for people who can't see them. Start with one sentence "
                "saying what the picture is, then describe the important details. If there is "
                "text in it, quote the text exactly. Don't guess who people are, and don't "
                "guess their gender. Be concise. Write in English.")


class NotAvailable(Exception):
    """Chrome, or its Gemini model, isn't on this computer. The message
    says so in words to read out."""


def find_chrome():
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), LOCAL):
        if base:
            path = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.isfile(path):
                return path
    return None


def hide_windows(pids):
    """Hide every visible top-level window owned by these processes. Chrome
    runs hidden, but security software that guards browsers (ESET's Banking
    and Payment Protection does) puts its own frame windows round it, which
    turn up as blank entries in Alt+Tab. Gives how many were hidden."""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    for hwnd in found:
        user32.ShowWindow(hwnd, 0)  # SW_HIDE
    return len(found)


class Describer:
    def __init__(self):
        self.lock = threading.Lock()
        self.port = None
        self.ws = None
        self.next_id = 0
        self.idle_timer = None

    @property
    def ready(self):
        """True when the model is loaded, so a description is quick."""
        return self.ws is not None

    # --- talking to Chrome ---

    def _send(self, method, **params):
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        return self.next_id

    def _call(self, method, timeout=30, **params):
        wanted = self._send(method, **params)
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"Chrome didn't answer {method}")
            message = json.loads(self.ws.recv(timeout=left))
            if message.get("method") == "Fetch.requestPaused":
                self._answer_page(message)
            elif message.get("id") == wanted:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error'].get('message')}")
                return message.get("result", {})

    def _answer_page(self, message):
        body = base64.b64encode(b"<!doctype html><title>MastMuffin</title>").decode()
        self._send("Fetch.fulfillRequest", requestId=message["params"]["requestId"], responseCode=200,
                   responseHeaders=[{"name": "Content-Type", "value": "text/html"}], body=body)

    def _evaluate(self, script, timeout):
        result = self._call("Runtime.evaluate", timeout=timeout, expression=script,
                            awaitPromise=True, returnByValue=True)
        if result.get("exceptionDetails"):
            details = result["exceptionDetails"]
            text = (details.get("exception") or {}).get("description") or details.get("text")
            raise RuntimeError(f"Gemini: {text}")
        return (result.get("result") or {}).get("value")

    def _devtools(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return json.load(r)

    def _browser_call(self, method, **params):
        """A call to the browser itself, not the page."""
        browser = self._devtools("/json/version")["webSocketDebuggerUrl"]
        with connect(browser, open_timeout=5) as ws:
            ws.send(json.dumps({"id": 1, "method": method, "params": params}))
            while True:
                message = json.loads(ws.recv(timeout=5))
                if message.get("id") == 1:
                    return message.get("result", {})

    def _hide_windows(self):
        """Hide windows other programs hang on the hidden Chrome (see
        hide_windows). Never stops a description."""
        try:
            info = self._browser_call("SystemInfo.getProcessInfo")
            hide_windows({p["id"] for p in info.get("processInfo", [])})
        except Exception:
            pass

    # --- starting and stopping ---

    def _prepare_profile(self):
        model = os.path.join(CHROME_DATA, MODEL_DIR)
        if not os.path.isdir(model) or not any(
                os.path.isfile(os.path.join(model, v, "weights.bin")) for v in os.listdir(model)):
            raise NotAvailable("Chrome's built-in Gemini isn't on this computer. It comes with "
                               "Google Chrome on computers that can run it, and Chrome downloads "
                               "it the first time a website or Chrome feature needs it.")
        os.makedirs(PROFILE, exist_ok=True)
        link = os.path.join(PROFILE, MODEL_DIR)
        if not os.path.exists(link):
            # A junction: the model is used where Chrome keeps it, not copied.
            subprocess.run(["cmd", "/c", "mklink", "/J", link, model], check=True,
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        # Chrome's notes on the model (its version, whether it suits this
        # computer), so the hidden copy uses it without checking again.
        try:
            with open(os.path.join(CHROME_DATA, "Local State"), encoding="utf-8") as f:
                theirs = json.load(f).get("optimization_guide", {})
        except (OSError, ValueError):
            theirs = {}
        ours_path = os.path.join(PROFILE, "Local State")
        try:
            with open(ours_path, encoding="utf-8") as f:
                ours = json.load(f)
        except (OSError, ValueError):
            ours = {}
        ours["optimization_guide"] = theirs
        with open(ours_path, "w", encoding="utf-8") as f:
            json.dump(ours, f)

    def _running_port(self):
        """The port of a hidden Chrome already running on our folder (left
        from before), or None."""
        try:
            with open(os.path.join(PROFILE, "DevToolsActivePort"), encoding="utf-8") as f:
                port = int(f.readline().strip())
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).close()
            return port
        except (OSError, ValueError):
            return None

    def _start(self):
        chrome = find_chrome()
        if not chrome:
            raise NotAvailable("Google Chrome isn't installed, and picture descriptions use "
                               "the Gemini model that comes with it.")
        self._prepare_profile()
        self.port = self._running_port()
        if not self.port:
            port_file = os.path.join(PROFILE, "DevToolsActivePort")
            try:
                os.remove(port_file)
            except OSError:
                pass
            subprocess.Popen(
                [chrome, "--headless=new", f"--user-data-dir={PROFILE}", "--remote-debugging-port=0",
                 "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                 f"--enable-features={FEATURES}", "about:blank"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # chrome.exe often hands over to a new process and exits, so
            # wait for the port rather than watching the first one.
            deadline = time.monotonic() + 30
            while not self.port:
                if time.monotonic() > deadline:
                    raise RuntimeError("the hidden Chrome didn't start")
                time.sleep(0.2)
                self.port = self._running_port()
        page = next((t for t in self._devtools("/json/list") if t.get("type") == "page"), None)
        if not page:
            page = self._devtools("/json/new?about:blank")
        # Entered like a "with" block, as websockets asks, but kept open.
        self.ws = connect(page["webSocketDebuggerUrl"], max_size=None, open_timeout=10).__enter__()
        # A secure page to run in (the Prompt API needs one), answered by
        # Chrome itself.
        self._call("Fetch.enable", patterns=[{"urlPattern": PAGE_URL + "*"}])
        self._call("Page.enable")
        self._send("Page.navigate", url=PAGE_URL)
        deadline = time.monotonic() + 30
        while True:
            message = json.loads(self.ws.recv(timeout=max(0.1, deadline - time.monotonic())))
            if message.get("method") == "Fetch.requestPaused":
                self._answer_page(message)
            elif message.get("method") == "Page.loadEventFired":
                break
        self._call("Fetch.disable")
        status = self._evaluate("""(async () => {
            if (typeof LanguageModel === 'undefined') return 'no api';
            const options = {expectedInputs: [{type: 'image'}, {type: 'text'}],
                             expectedOutputs: [{type: 'text', languages: ['en']}]};
            const status = await LanguageModel.availability(options);
            if (status !== 'available') return status;
            window.base = await LanguageModel.create({...options,
                initialPrompts: [{role: 'system', content: %s}]});
            return 'ready';
        })()""" % json.dumps(INSTRUCTIONS), timeout=180)
        self._hide_windows()
        if status != "ready":
            raise NotAvailable("Chrome's built-in Gemini can't describe pictures on this computer "
                               f"right now (Chrome says: {status}). Updating Chrome may help.")

    def close(self):
        with self.lock:
            self._close()

    def _close(self):
        if self.idle_timer:
            self.idle_timer.cancel()
            self.idle_timer = None
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None
        if self.port:
            try:
                self._browser_call("Browser.close")
            except Exception:
                pass
            self.port = None

    def _idle(self):
        if self.lock.acquire(blocking=False):
            try:
                self._close()
            finally:
                self.lock.release()

    # --- describing ---

    def describe(self, data, mime="image/jpeg"):
        """A description of the picture in data (its bytes)."""
        with self.lock:
            if self.idle_timer:
                self.idle_timer.cancel()
            try:
                if not self.ws:
                    try:
                        self._start()
                    except Exception:
                        self._close()
                        raise
                picture = base64.b64encode(data).decode()
                script = """(async () => {
                    const bytes = Uint8Array.from(atob(%s), c => c.charCodeAt(0));
                    const session = await window.base.clone();
                    try {
                        return await session.prompt([{role: 'user', content: [
                            {type: 'text', value: 'Describe this picture.'},
                            {type: 'image', value: new Blob([bytes], {type: %s})}]}]);
                    } finally {
                        session.destroy();
                    }
                })()""" % (json.dumps(picture), json.dumps(mime))
                try:
                    text = self._evaluate(script, timeout=180)
                except (TimeoutError, OSError, ConnectionClosed) as e:
                    self._close()  # start afresh next time
                    raise RuntimeError(f"the hidden Chrome stopped answering: {e}")
                return (text or "").strip()
            finally:
                if self.port:
                    self._hide_windows()
                if self.ws:
                    self.idle_timer = threading.Timer(IDLE_SECONDS, self._idle)
                    self.idle_timer.daemon = True
                    self.idle_timer.start()


if __name__ == "__main__":
    import sys
    d = Describer()
    try:
        for path in sys.argv[1:]:
            start = time.monotonic()
            with open(path, "rb") as f:
                print(d.describe(f.read(), "image/png" if path.lower().endswith(".png") else "image/jpeg"))
            print(f"({time.monotonic() - start:.1f} s)")
    finally:
        d.close()
