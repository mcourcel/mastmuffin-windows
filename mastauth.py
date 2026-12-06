"""
Login handling for MastMuffin on Windows.

The login lives in %APPDATA%\\MastMuffin\\config.json. To log in, MastMuffin
asks for your server, opens your server's own login page in your web browser,
and a small listener on this computer (127.0.0.1 only) catches the answer when
you choose Authorize. A pasted access token works too.
"""
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from mastodon import Mastodon

APPDATA = os.environ.get("APPDATA") or os.path.expanduser("~")
CONFIG_DIR = os.path.join(APPDATA, "MastMuffin")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
APP_NAME = "MastMuffin"
SCOPES = ["read", "write", "follow", "push"]
PORTS = [8765, 8766, 8767, 8768]
DEFAULT_INSTANCE = "allovertheplace.ca"


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def save_config(config):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    os.replace(tmp, CONFIG_PATH)

SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.json")

def load_settings():
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def save_settings(settings):
    """Write all the settings. Use update_setting to change one, so two
    copies of MastMuffin open at once don't undo each other's choices."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = SETTINGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except OSError:
        pass

def forget_login():
    config = load_config()
    for key in ("access_token", "account"):
        config.pop(key, None)
    save_config(config)

def normalize_instance(raw):
    raw = (raw or "").strip().rstrip("/")
    if not raw:
        raw = DEFAULT_INSTANCE
    if raw.startswith("@") or ("@" in raw and "://" not in raw):
        raw = raw.rsplit("@", 1)[-1]  # a full handle, e.g. @me@example.social
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw

def saved_server():
    """The server name from the saved login, for the login box."""
    instance = load_config().get("instance")
    return urlparse(instance).netloc if instance else DEFAULT_INSTANCE

def make_client(instance, token):
    return Mastodon(access_token=token, api_base_url=instance, request_timeout=20)

def saved_client():
    """A client for the saved login, or None if there isn't one."""
    config = load_config()
    if config.get("access_token") and config.get("instance"):
        return make_client(config["instance"], config["access_token"])
    return None

def use_token(instance, token):
    """Check a pasted access token and save it. Returns the account handle;
    raises if the token doesn't work."""
    instance = normalize_instance(instance)
    acct = make_client(instance, token).account_verify_credentials()["acct"]
    config = load_config()
    config.update(instance=instance, access_token=token, account=acct)
    save_config(config)
    return acct


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title></head>
<body><main><h1>{title}</h1><p>{text}</p></main></body></html>"""


class BrowserLogin:
    """One login through the browser. start() returns the address to open;
    on_done(acct or None, error text or None) is called on the listener's
    thread when the browser comes back."""

    def __init__(self, instance, on_done):
        self.instance = normalize_instance(instance)
        self.on_done = on_done
        self.state = secrets.token_urlsafe(24)
        self.httpd = None
        self.finished = False

    def start(self):
        for port in PORTS:
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
                break
            except OSError:
                continue
        if not self.httpd:
            raise RuntimeError("no free port for the login listener")
        self.redirect_uri = f"http://127.0.0.1:{self.httpd.server_address[1]}/callback"
        self.client_id, self.client_secret = self._app_credentials()
        m = Mastodon(client_id=self.client_id, client_secret=self.client_secret,
                     api_base_url=self.instance, request_timeout=20)
        url = m.auth_request_url(redirect_uris=self.redirect_uri, scopes=SCOPES, state=self.state)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return url

    def stop(self):
        if self.httpd:
            httpd, self.httpd = self.httpd, None
            threading.Thread(target=lambda: (httpd.shutdown(), httpd.server_close()), daemon=True).start()

    def _app_credentials(self):
        # Reuse the app registered for this server and address, so the
        # server doesn't get a new app every login.
        config = load_config()
        apps = config.setdefault("apps", {})
        key = f"{self.instance} {self.redirect_uri}"
        if key not in apps:
            cid, csecret = Mastodon.create_app(APP_NAME, scopes=SCOPES, redirect_uris=self.redirect_uri,
                                               api_base_url=self.instance, request_timeout=20)
            apps[key] = {"client_id": cid, "client_secret": csecret}
            save_config(config)
        return apps[key]["client_id"], apps[key]["client_secret"]

    def _finish(self, code):
        m = Mastodon(client_id=self.client_id, client_secret=self.client_secret,
                     api_base_url=self.instance, request_timeout=20)
        token = m.log_in(code=code, redirect_uri=self.redirect_uri, scopes=SCOPES)
        return use_token(self.instance, token)

    def _handler(self):
        login = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def page(self, title, text, status=200):
                import html
                data = PAGE.format(title=html.escape(title), text=html.escape(text)).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                url = urlparse(self.path)
                if url.path != "/callback":
                    self.page("Not found", "Nothing here.", 404)
                    return
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if login.finished:
                    self.page("MastMuffin", "This login is already finished. You can close this tab.")
                    return
                if q.get("error"):
                    error = q.get("error_description") or q["error"]
                    self.page("Login not completed", f"Login was not completed: {error}")
                    login.finished = True
                    login.on_done(None, error)
                    return
                if q.get("state") != login.state or not q.get("code"):
                    self.page("Login link expired", "That login link has expired. Try again from MastMuffin.")
                    return
                try:
                    acct = login._finish(q["code"])
                except Exception as e:
                    self.page("Login failed", f"Login failed: {e}")
                    login.finished = True
                    login.on_done(None, str(e))
                    return
                self.page("Logged in", f"Logged in as @{acct}. You can close this tab and go back to MastMuffin.")
                login.finished = True
                login.on_done(acct, None)

        return Handler

def update_setting(settings, key, value):
    """Change one setting: in settings (this copy's) and in the file, on top
    of whatever is in the file now, so another copy of MastMuffin's changes
    are kept rather than overwritten."""
    settings[key] = value
    on_disk = load_settings()
    on_disk[key] = value
    save_settings(on_disk)
