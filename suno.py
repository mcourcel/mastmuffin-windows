"""Plays Suno songs through Suno's own player page, in a hidden Edge web view.

Suno's sound files can only be played by its own player, so MastMuffin loads
the small player page Suno makes for other sites, presses its play button,
and works it from there. SunoControl has the parts of wx.media.MediaCtrl that
MastMuffin's Player uses, so the same keys work for both."""
import json
import os
import re
import time

import wx
import wx.media

SONG_ID = re.compile(r"/(?:song|embed)/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", re.I)
DATA_FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "MastMuffin", "Suno")
POLL = 400          # milliseconds between looks at the page
PRESS_AGAIN = 1.5   # seconds before pressing play again, if the page wasn't ready for it


def song_id(url):
    """The song's id from its link. A short share link (suno.com/s/...) has
    to be looked up, so don't call this on the window's thread."""
    match = SONG_ID.search(url)
    if not match:
        import requests
        with requests.get(url, timeout=20, stream=True, headers={"User-Agent": "Mozilla/5.0"}) as reply:
            match = SONG_ID.search(reply.url)
    if not match:
        raise ValueError("no song at that link")
    return match.group(1).lower()


# Looks at the page's player, sets the volume, stops it starting the song over
# at the end, and says how it's doing.
LOOK = """(() => {
  const a = document.querySelector('audio');
  if (a && Math.abs(a.volume - %(volume)s) > 0.001) a.volume = %(volume)s;
  if (a && a.loop) a.loop = false;
  return JSON.stringify({suno: location.pathname, title: document.title,
    button: !!document.querySelector('button'),
    ready: !!a && a.readyState > 0 && isFinite(a.duration),
    paused: !a || a.paused, ended: !!a && a.ended,
    at: a ? a.currentTime : 0, length: a && isFinite(a.duration) ? a.duration : 0});
})()"""
PRESS_PLAY = "(() => { const b = document.querySelector('button'); if (b) b.click(); return ''; })()"


class SunoControl:
    def __init__(self, parent):
        import wx.html2
        if not wx.html2.WebView.IsBackendAvailable(wx.html2.WebViewBackendEdge):
            raise RuntimeError("Microsoft Edge WebView2 isn't on this computer.")
        # Without this, the page may only play after a real mouse click.
        arguments = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        if "--autoplay-policy" not in arguments:
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = \
                (arguments + " --autoplay-policy=no-user-gesture-required").strip()
        os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", DATA_FOLDER)
        # In a window of its own that's never shown, so the screen reader
        # and Tab can't end up in the web page.
        self.window = wx.Frame(parent, title="Suno player", style=wx.FRAME_NO_TASKBAR)
        self.web = wx.html2.WebView.New(self.window, backend=wx.html2.WebViewBackendEdge,
                                        url="about:blank", size=(400, 200))
        self.web.Bind(wx.html2.EVT_WEBVIEW_SCRIPT_RESULT, self._result)
        self.web.Bind(wx.html2.EVT_WEBVIEW_NEWWINDOW, lambda event: event.Veto())
        self.timer = wx.Timer(self.window)
        self.window.Bind(wx.EVT_TIMER, self._look, self.timer)
        self.volume = 1.0
        self._reset()

    def _reset(self):
        self.path = None        # the page wanted, such as /embed/<id>
        self.state = wx.media.MEDIASTATE_STOPPED
        self.started = False
        self.title = ""
        self.at = self.length = 0
        self.pressed = 0.0
        self.changed = 0.0      # when a key last paused, resumed or moved it

    def load(self, song):
        self._reset()
        self.path = "/embed/" + song
        self.web.LoadURL("https://suno.com" + self.path)
        self.timer.Start(POLL)

    def _run(self, script):
        self.web.RunScriptAsync(script)

    def _look(self, event):
        self._run(LOOK % {'volume': self.volume})

    def _result(self, event):
        if event.IsError() or self.path is None:
            return
        try:
            page = json.loads(event.GetString())
        except ValueError:
            return
        if not isinstance(page, dict) or page.get('suno') != self.path:
            return   # another script's answer, or the page before this one
        now = time.monotonic()
        if not self.started:
            if page['ready'] and not page['paused'] and page['at'] > 0:
                self.started = True
                self.title = re.sub(r"\s*\|\s*Suno\s*$", "", page['title']) or "the song"
                self.state = wx.media.MEDIASTATE_PLAYING
            elif page['button'] and page['paused'] and now - self.pressed > PRESS_AGAIN:
                self.pressed = now
                self._run(PRESS_PLAY)
                return
            else:
                return
        if now - self.changed < 1.0:
            return   # this may be from before the key was pressed
        near_end = self.length and self.at >= self.length - 2000
        started_over = near_end and page['at'] < 5
        self.at, self.length = int(page['at'] * 1000), int(page['length'] * 1000)
        if page['ended'] or started_over or (page['paused'] and near_end and self.state == wx.media.MEDIASTATE_PLAYING):
            self.Stop()
        else:
            self.state = wx.media.MEDIASTATE_PAUSED if page['paused'] else wx.media.MEDIASTATE_PLAYING

    # --- The same as wx.media.MediaCtrl ---

    def GetState(self):
        return self.state

    def Tell(self):
        return self.at

    def Length(self):
        return self.length

    def GetVolume(self):
        return self.volume

    def SetVolume(self, volume):
        self.volume = volume
        self._look(None)

    def Play(self):
        self._change("a.play()", wx.media.MEDIASTATE_PLAYING)

    def Pause(self):
        self._change("a.pause()", wx.media.MEDIASTATE_PAUSED)

    def Seek(self, position):
        self.at = int(position)
        self._change(f"a.currentTime = {position / 1000}", self.state)

    def _change(self, action, state):
        if self.started:
            self.state, self.changed = state, time.monotonic()
            self._run(f"(() => {{ const a = document.querySelector('audio'); if (a) {{ {action}; }} return ''; }})()")

    def Stop(self):
        """Stop, and leave the page so nothing goes on in the background."""
        self.timer.Stop()
        if self.path is not None:
            self._reset()
            self.web.LoadURL("about:blank")
