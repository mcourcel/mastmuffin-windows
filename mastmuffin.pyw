"""MastMuffin for Windows - a Mastodon client that talks through your screen reader.

Ported from MastMuffin for the BTSpeak. Read your Home feed, notifications,
mentions and direct messages, follow threads, post, reply, boost, favourite
and bookmark, and play audio, YouTube and Suno links. Posts are spoken through the
running screen reader (JAWS, NVDA, ...) with Prism, and new posts arrive live
with a short sound. F1 lists the keys.

Start with --login to log in to a different account.
"""
import mimetypes
import os
import sys
import tempfile
import threading
import time
import webbrowser
import winsound
from datetime import datetime, timedelta
from urllib.parse import unquote, urlparse

import wx

from mastodon import MastodonError, MastodonUnauthorizedError

import core
import suno
import describe
import mastauth
import updater
from core import (get_target, get_post_summary, get_display_name, get_clean_handle, person_label,
                  list_names, is_direct, without_hidden)

try:
    import prism
    PRISM_ERROR = None
except Exception as e:
    prism = None
    PRISM_ERROR = f"{type(e).__name__}: {e}"

APP_NAME = "MastMuffin"
VERSION = "1.6.0"   # the release's tag on GitHub, without the v
REPO = "mcourcel/mastmuffin-windows"
RELEASE_ZIP = "MastMuffin-Windows.zip"
ABOUT_TEXT = """A Mastodon client that talks through your screen reader.

By Martin Courcelles.

The Windows version of MastMuffin for the BTSpeak. Speech uses Prism, and YouTube sound uses yt-dlp."""
APP_DIR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
SOUNDS_DIR = os.path.join(APP_DIR, "sounds")
ALERT_SOUNDS = {'post': "new-post.wav", 'mention': "mention.wav", 'dm': "direct-message.wav"}
NAV_KEYS = (wx.WXK_UP, wx.WXK_DOWN, wx.WXK_PAGEUP, wx.WXK_PAGEDOWN, wx.WXK_HOME, wx.WXK_END)
# Who can see a post: Mastodon's name for it, and what it's called here.
VISIBILITIES = [("public", "Public"),
                ("unlisted", "Quiet public: anyone can see it, but it's kept out of public timelines"),
                ("private", "Followers only"),
                ("direct", "Direct: only the people mentioned")]
VISIBILITY_ORDER = [key for key, _ in VISIBILITIES]  # least to most private

NUMPAD_NAV = {wx.WXK_NUMPAD_UP: wx.WXK_UP, wx.WXK_NUMPAD_DOWN: wx.WXK_DOWN,
              wx.WXK_NUMPAD_PAGEUP: wx.WXK_PAGEUP, wx.WXK_NUMPAD_PAGEDOWN: wx.WXK_PAGEDOWN,
              wx.WXK_NUMPAD_HOME: wx.WXK_HOME, wx.WXK_NUMPAD_END: wx.WXK_END}
MEDIA_WILDCARD = ("Pictures, video and sound|*.jpg;*.jpeg;*.png;*.gif;*.webp;*.heic;*.avif;*.mp4;*.mov;*.webm;"
                  "*.m4v;*.mp3;*.m4a;*.ogg;*.oga;*.opus;*.wav;*.flac;*.aac|All files|*.*")
PICTURE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".avif", ".bmp")
YOUTUBE_AUDIO_FORMAT ="bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio/best"

HELP_TEXT = """MastMuffin keys

Press Escape to close this help.

Feeds
1: Home
2: Notifications
3: Mentions
4: Direct Messages
5: Sent
6: Bookmarks
7: Favourites
Tab or Alt+Right Arrow: the next feed (after 7, back to 1). Shift+Tab or Alt+Left Arrow: the one before.
That's the usual order. Control+Shift+Up Arrow moves the feed you're in one number nearer 1, and Control+Shift+Down Arrow one nearer 7; it swaps places with the feed that was there, and MastMuffin says both. The order is remembered. "Put the feeds back in their usual order" in the MastMuffin menu undoes it.
8: hashtags you follow. Enter opens one in its own feed. The list also lets you type any hashtag to open, and shows hidden hashtags so you can show them again.
Each feed except Home is fetched fresh when you open it. Home keeps your place, so when you come back, Up Arrow reads the newer posts (Down Arrow, with newest posts at the bottom).
Control+R: newest posts at the top or at the bottom. At the top, Down Arrow goes to older posts; at the bottom, Up Arrow does, and Home and End swap too. You stay on the same post, and MastMuffin remembers your choice. Threads always read from the first post at the top.

Moving around
Each post ends with roughly when it was posted, such as "Posted 3 minutes ago" (for a boost, when the original was posted; for a notification, when it happened). The times are brought up to date every minute, except on the post you're on; C reads it with the time as of now.
Up and Down Arrows: previous and next post, read aloud. Moving past the oldest post loads older posts.
Page Up and Page Down: 10 posts up or down.
Home: the top of the feed: the newest post, or the oldest loaded with newest at the bottom.
End: the bottom of the feed.
C: read the current post again.
W: where you are, for example "Home, 4 of 20".
V: read the whole post in a viewer, with who and when, links, polls and image descriptions. Escape comes back.
I: profile of the post's author, and whether you follow each other.
U: read someone's posts, newest first, as their own feed: their posts, boosts and replies. A list of the people in the post comes up, starting on its author: arrow to the one you want and press Enter. Or Tab to the box below the list and type @ and part of a name; Up and Down Arrows go through the matching people, just like when you write a post, and Enter opens the one you're on. Tab puts the name in the box instead. You can also type a whole handle, such as @name@server. Shift+U starts in that box. Moving past the oldest post loads older ones. Escape goes back to where you were.

Threads
T: open the thread of the post: the whole conversation, from the first post to the latest reply.
G in a thread: fetch it again for new replies.
Escape or Backspace: close the thread and go back to where you were.

Posting
N: new post.
R: reply to everyone in the conversation. A reply to a direct message or followers-only post keeps that privacy.
D: direct message about the post. On someone else's post it goes to the author; on yours, to the people you wrote it to.
Q: quote the post in a post of your own.
P: new poll: one form with the question, a box for each answer, how long it runs, and whether people can choose more than one answer.
O: vote in the post's poll, or hear its results.
E: edit your post.
Delete: delete your post, after you confirm.
In the box where you type: Enter sends, Shift+Enter starts a new line, Escape cancels. Type @ and the start of a name, then Up and Down Arrows go through the people who match, and Tab puts the one you're on into your post.
When you reply or send a direct message, Tab from the box to the list of people in the conversation. Everyone starts ticked; arrow to anyone who asked to be left out and press Space to untick them, so their @name isn't added. A direct message needs at least one person ticked.
New posts, replies and quotes have a "Who can see it" combo box below the box you type in (Alt+W goes straight to it): Public; Quiet public, which anyone can see but is kept out of public timelines; Followers only; or Direct, which only the people mentioned see. A new post starts on the setting from your Mastodon preferences. A reply starts as private as the post you're replying to, or your own setting if that's more private. MastMuffin says which it was sent as, for example "Reply sent to followers only."
Attachments: in the box where you type a new post, reply, direct message or quote, Tab to "Attach media" (or press Alt+M), choose a picture, video or sound, then type a description of it for people who can't see or hear it. The attachments list shows what's attached; "Remove attachment" (Alt+R) takes the selected one off.
Scheduling: "When to post" (Alt+N), in the box where you type and on the new poll form, starts on Now. Choose a time from it, such as "In 1 hour" or "Tomorrow morning", or choose "Another date and time", press Tab and type it: tomorrow 3 PM, Friday 9:30 AM, January 5 noon, or in 2 hours. MastMuffin says when it will go out. Your Mastodon server keeps the post and publishes it, so MastMuffin and your computer can be off. It has to be more than 5 minutes from now.
9: your scheduled posts, the next one first. Enter changes the time of the one you're on, Delete deletes it, and Escape closes the list. To change the words, delete it and write it again.

Responding
F: favourite, or remove your favourite.
B: boost, or remove your boost.
K: bookmark, or remove your bookmark.
On a boost, these act on the original post.
L: follow or unfollow someone in the post, or choose "Type a handle" to follow or unfollow anyone by their handle, such as @name@server (the @name completion works there too).
X: hide or show boosts from someone you follow.
A: the hashtags in the post: open one, follow or unfollow it, or hide or show its posts.

Links and the context menu
Control+Shift+Enter: open the post's link in your web browser. With more than one link, choose which from a list.
Shift+F10 or the Applications key: a menu of everything you can do with the post you're on, each with its key.
Control+T: translate the post into English. MastMuffin says "Translating...", then reads the translation and the language it came from. Press Control+T again on the same post to read the translation in a viewer, at your own pace. Translations come from Google Translate's free service, or MyMemory's if Google isn't answering, so the words of a post you translate are sent to them.

Pictures
Enter, on a post with a picture that has no description (and no audio to play): Gemini, the AI that comes with Google Chrome, describes the picture, and the description opens in a viewer you can read with speech or braille. Escape closes it. It all happens on this computer; the picture isn't sent anywhere. The first description takes about half a minute while Gemini loads, later ones about 10 seconds. If Gemini isn't on this computer, MastMuffin offers to download it, and says how far it's got every 10 percent; Enter on a picture says it at any time. Press Enter again to read it again; V shows it with the rest of the post. AI descriptions can be wrong.
Control+D, on a post with a picture: download the picture to a file. A Save box lets you choose the name and folder. If the post has more than one picture, or audio too, a list asks what to download; "All pictures" saves every one to a folder you choose.

Audio, YouTube and Suno
Enter: play the post's audio or video (sound only), an MP3 link in it, its YouTube link (sound only), or its Suno song.
Space: pause or resume.
S: stop.
M: what's playing, and how far through it is.
Left and Right brackets: back or forward 10 seconds.
Minus and Equals: volume down or up.
Control+D: download the post's audio or video, or its YouTube link's sound, to a file. A Save box lets you choose the name and folder; it starts in the folder you saved to last. With no audio or video in the post, it downloads what's playing. Suno songs can't be downloaded. You can keep reading while it downloads, and MastMuffin says when it's saved.

Other
G: refresh the current feed.
F1 or H: this help.
The Help menu (Alt+H) has this help, "Check for updates", and "About MastMuffin", which says which version you have.
MastMuffin looks for a newer version when it starts, and only says something if there is one. Update now downloads it, installs it and starts MastMuffin again; Not now asks again next time; Skip this version waits for the one after. To stop it looking, untick "Check for updates when MastMuffin starts" in the Help menu.
Alt+F4: quit MastMuffin.
The MastMuffin menu (Alt) can also log you in to another account.

Sounds
A soft ping for a new post in Home, two notes going up for a mention, three notes coming down for a direct message. Your own posts make no sound.
"""


class Speech:
    """Speaks (and brailles) through the running screen reader with Prism."""

    # How often to look again for a better screen reader (one started after
    # MastMuffin, say). Looking takes a few milliseconds, too slow for every
    # arrow press.
    RECHECK = 10.0

    def __init__(self):
        self._ctx = None
        self._backend = None
        self._found_at = 0.0
        self.error = None
        if prism:
            try:
                self._ctx = prism.Context()
            except Exception as e:
                self._ctx = None
                self.error = f"{type(e).__name__}: {e}"

    def _get_backend(self, fresh=False):
        if fresh or self._backend is None or time.monotonic() - self._found_at > self.RECHECK:
            self._backend = self._ctx.acquire_best()
            self._found_at = time.monotonic()
        return self._backend

    def _output(self, backend, text, interrupt):
        if backend.features.supports_output:
            backend.output(text, interrupt=interrupt)
        else:
            backend.speak(text, interrupt=interrupt)

    def say(self, text, interrupt=True):
        if not self._ctx or not text:
            return
        try:
            self._output(self._get_backend(), text, interrupt)
        except Exception:
            # The screen reader may have been closed or restarted: look again once.
            try:
                self._output(self._get_backend(fresh=True), text, interrupt)
            except Exception:
                self._backend = None


speech = Speech()


class Timing:
    """A timing log, switched on from the MastMuffin menu (or --debug), to
    find out where time goes on someone's own computer. Errors that would
    otherwise vanish (there's no console) are always written to errors.log."""

    def __init__(self):
        self.enabled = "--debug" in sys.argv
        self.path = os.path.join(mastauth.CONFIG_DIR, "timing.log")
        self.errors_path = os.path.join(mastauth.CONFIG_DIR, "errors.log")
        self.speech_seconds = 0.0

    def log(self, text):
        if self.enabled:
            self._write(self.path, text)

    def error(self, text):
        self._write(self.errors_path, text)
        self.log("ERROR " + text)

    def _write(self, path, text):
        try:
            os.makedirs(mastauth.CONFIG_DIR, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d} {text}\n")
        except OSError:
            pass


timing = Timing()
if PRISM_ERROR or speech.error:
    timing.error(f"Speech library could not load, so MastMuffin can't speak: {PRISM_ERROR or speech.error}")


def _speak(text, interrupt=True):
    start = time.perf_counter()
    speech.say(text, interrupt)
    spent = time.perf_counter() - start
    timing.speech_seconds += spent
    if timing.enabled and spent > 0.03:
        timing.log(f"  slow speech {spent * 1000:.0f} ms ({len(text or '')} chars, "
                   f"interrupt={interrupt}): {(text or '')[:50]!r}")


class Announcer:
    """Says MastMuffin's messages at a moment the screen reader will let
    them be heard.

    Straight after a box closes, the screen reader reads the list and the
    post you're back on; straight after MastMuffin has been waiting on the
    server, it catches up on what it missed. Either way it talks over
    anything said at that moment, so "Boosted." or "Now following Ann." was
    lost. Messages said while MastMuffin is busy, or just after, wait until
    things have been quiet for SETTLE seconds."""

    SETTLE = 0.45

    def __init__(self):
        self.frame = None        # the main window, once there is one
        self.busy = 0            # inside busy(): waiting on the server
        self.settle_until = 0.0
        self.pending = []
        self.timer = None

    def disturb(self):
        """Something just happened that the screen reader will speak about."""
        self.settle_until = time.monotonic() + self.SETTLE

    def must_wait(self):
        return self.busy or time.monotonic() < self.settle_until

    def say(self, text, interrupt=True):
        if not text:
            return
        if threading.current_thread() is not threading.main_thread():
            wx.CallAfter(self.say, text, interrupt)
            return
        frame = self.frame
        # Only the main window's messages wait: in a box, the box's own
        # messages (such as "Attached photo.") are said straight away.
        if frame and frame.IsActive() and (self.pending or self.must_wait()):
            self.pending.append(text)
            timing.log(f"  holding message: {text[:50]!r}")
            self._schedule()
            return
        _speak(text, interrupt)

    def _schedule(self):
        delay = max(self.settle_until - time.monotonic(), 0.05)
        if self.timer and self.timer.IsRunning():
            self.timer.Stop()
        self.timer = wx.CallLater(int(delay * 1000), self._flush)

    def _flush(self):
        if not self.pending:
            return
        if self.must_wait():
            self._schedule()
            return
        texts, self.pending = self.pending, []
        timing.log(f"  saying held message: {' '.join(texts)[:80]!r}")
        _speak(" ".join(texts), interrupt=True)

    def drop(self):
        """You've moved on (another post, a box opened): old news isn't said."""
        self.pending = []
        if self.timer and self.timer.IsRunning():
            self.timer.Stop()


announcer = Announcer()


def say(text, interrupt=True):
    announcer.say(text, interrupt)


class busy:
    """Waiting on the server: the busy pointer, and messages said meanwhile
    held until the screen reader has caught up."""

    def __enter__(self):
        self.cursor = wx.BusyCursor()
        announcer.busy += 1
        return self

    def __exit__(self, *exc):
        announcer.busy -= 1
        announcer.disturb()
        del self.cursor
        return False


def _log_exception(kind, exc_type, exc, tb):
    import traceback
    timing.error(f"{kind}: " + "".join(traceback.format_exception(exc_type, exc, tb)))


sys.excepthook = lambda t, e, tb: _log_exception("error", t, e, tb)
threading.excepthook = lambda a: _log_exception(f"error in thread {a.thread.name if a.thread else ''}",
                                                a.exc_type, a.exc_value, a.exc_traceback)


def play_alert(alerts):
    kind = core.most_important(alerts)
    if kind:
        try:
            winsound.PlaySound(os.path.join(SOUNDS_DIR, ALERT_SOUNDS[kind]),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass


def clock(ms):
    seconds = max(0, int(ms or 0) // 1000)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# --- Audio files ---

def youtube_options(**more):
    opts = {'quiet': True, 'no_warnings': True, 'noplaylist': True,
            'format': YOUTUBE_AUDIO_FORMAT, 'socket_timeout': 20}
    opts.update(more)
    return opts


def safe_file_name(text, limit=120):
    """text made fit for a Windows file name."""
    bad = '<>:"/\\|?*'
    cleaned = "".join(" " if c in bad or ord(c) < 32 else c for c in text)
    cleaned = " ".join(cleaned.split()).strip(" .")[:limit].strip(" .")
    return cleaned or "audio"


def audio_file_name(item, url):
    """A name to offer for a post's audio. An MP3 link usually has a
    proper name of its own; an attachment's is a server code, so it's named
    after who posted it and when instead."""
    path_name = os.path.basename(unquote(urlparse(url).path))
    ext = os.path.splitext(path_name)[1].lower() or ".mp3"
    post = get_target(item)
    attached = any(url in (a.get('url'), a.get('remote_url')) for a in post.get('media_attachments') or [])
    if path_name and not attached:
        return safe_file_name(os.path.splitext(path_name)[0]) + ext
    who = get_display_name(post.get('account') or {}) or "audio"
    when = str(post.get('created_at') or "")[:10]
    return safe_file_name(f"{who} {when}") + ext


def picture_url(attachment):
    return attachment.get('url') or attachment.get('remote_url') or attachment.get('preview_url')


def picture_file_name(item, attachment, number=None):
    """A name to offer for a post's picture: who posted it and when, plus
    its number if the post has more than one."""
    ext = os.path.splitext(urlparse(picture_url(attachment)).path)[1].lower()
    if ext not in PICTURE_EXTENSIONS:
        ext = ".jpg"
    post = get_target(item)
    who = get_display_name(post.get('account') or {})
    when = str(post.get('created_at') or "")[:10]
    return safe_file_name(f"{who} {when} picture" + (f" {number}" if number else "")) + ext


def unused_path(path):
    """path, or if there's already a file there, path with (2), (3)... added."""
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


def download_file(url, path):
    """Download url to path. It goes to a .part file first, so a download
    that fails part way never leaves half a file under your name."""
    import requests
    partial = path + ".part"
    try:
        with requests.get(url, stream=True, timeout=30,
                          headers={'User-Agent': f"{APP_NAME}/Windows"}) as response:
            response.raise_for_status()
            with open(partial, "wb") as f:
                for chunk in response.iter_content(64 * 1024):
                    f.write(chunk)
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def download_youtube(url, path):
    """Save a YouTube link's sound to path (no conversion, so nothing extra
    needs installing)."""
    import yt_dlp
    # % starts a yt-dlp name pattern, so a % in the folder or name is doubled.
    opts = youtube_options(outtmpl={'default': path.replace("%", "%%")}, fixup='never',
                           overwrites=True, noprogress=True)
    with yt_dlp.YoutubeDL(opts) as ydl:
        if ydl.download([url]) != 0:
            raise RuntimeError("YouTube refused it")
    if not os.path.exists(path):
        raise RuntimeError("no file was made")
    repack(path)


def repack(path):
    """YouTube's sound comes packed for streaming (DASH), and Windows'
    player refuses some of those files outright. Copying the sound into an
    ordinary .m4a fixes that. Nothing is converted, so it takes a moment and
    sounds the same. If it can't be done, the file is left as it was."""
    try:
        import av
    except ImportError:
        return
    fixed = path + ".fixing"
    try:
        with av.open(path) as source:
            if not source.streams.audio:
                return
            audio = source.streams.audio[0]
            fmt = "mp4" if audio.codec_context.name == "aac" else None
            if fmt is None:
                return   # not AAC (say, Opus in WebM): leave it alone
            with av.open(fixed, "w", format=fmt) as out:
                copy = out.add_stream_from_template(audio)
                for packet in source.demux(audio):
                    if packet.dts is None:
                        continue
                    packet.stream = copy
                    out.mux(packet)
        os.replace(fixed, path)
    except Exception as e:
        timing.log(f"  could not repack {path}: {e}")
    finally:
        if os.path.exists(fixed):
            try:
                os.remove(fixed)
            except OSError:
                pass


PLAYER_TEMP = os.path.join(tempfile.gettempdir(), "MastMuffin")


def download_picture(attachment):
    """(bytes, mime type) of a picture attachment."""
    import requests
    r = requests.get(picture_url(attachment), timeout=30, headers={"User-Agent": "MastMuffin"})
    r.raise_for_status()
    if len(r.content) > 30_000_000:
        raise ValueError("picture too big")
    mime = (r.headers.get("Content-Type") or "").split(";")[0].strip()
    return r.content, mime if mime.startswith("image/") else "image/jpeg"


def clear_player_temp():
    """Remove YouTube sound fetched for playing earlier (not downloads you
    saved: those are wherever you put them)."""
    if not os.path.isdir(PLAYER_TEMP):
        return
    for name in os.listdir(PLAYER_TEMP):
        try:
            os.remove(os.path.join(PLAYER_TEMP, name))
        except OSError:
            pass   # still open in the player


# --- Audio player ---

class Player:
    """Plays audio links and YouTube sound through Windows' own media player,
    in a hidden control, so nothing else needs installing."""

    def __init__(self, frame):
        self.frame = frame
        self.ctrl = None
        self.suno = None      # plays Suno songs; made the first time it's needed
        self.active = None    # whichever of the two was asked to play last
        self.level = None     # the volume you've chosen, for both
        self.title = ""
        self.announce = None
        self.loading = 0  # bumped for each request, so a slow lookup can't override a newer one
        # What was last asked to play, for Control+D: ('audio', url, name)
        # ('youtube', page url, None), or
        # ('suno', page url, None), which can't be downloaded.
        self.source = None
        self.fallback = None
        self.ticket = 0
        self.started_at = 0.0

    def is_playing(self):
        """Something is playing or paused."""
        state = self._state()
        return state is not None and state != self.media.MEDIASTATE_STOPPED

    def _control(self):
        if self.ctrl is None:
            import wx.media
            self.media = wx.media
            self.ctrl = wx.media.MediaCtrl(self.frame, szBackend=wx.media.MEDIABACKEND_WMP10, size=(0, 0))
            self.ctrl.Hide()
            self.ctrl.Bind(wx.media.EVT_MEDIA_LOADED, self._loaded)
        return self.ctrl

    # How long Windows' player gets to really start before MastMuffin
    # decides it won't.
    START_WAIT = 5.0
    # The same when there's no other way to play it: a big video on a slow
    # server can take a while.
    LONG_START_WAIT = 20.0

    def play(self, url, title, announce, fallback=None):
        """Play url (a web address or a file). "announce" is said once the
        sound has really started. If it doesn't start, fallback is called
        (YouTube's way round it), or MastMuffin says it couldn't play it."""
        try:
            ctrl = self._control()
        except Exception as e:
            say(f"Could not start the media player. {e}")
            return
        ctrl.Stop()
        if self.suno is not None:
            self.suno.Stop()
        self.active = ctrl
        if self.level is not None:
            ctrl.SetVolume(self.level)
        self.title, self.announce, self.fallback = title, announce, fallback
        self.ticket = self.loading
        self.started_at = time.monotonic()
        loaded = ctrl.Load(url) if os.path.isfile(url) else ctrl.LoadURI(url)
        if not loaded:
            self._failed()
            return
        wx.CallLater(250, self._watch, self.ticket)

    def _loaded(self, event):
        if self.active is self.ctrl:
            self.ctrl.Play()

    def _watch(self, ticket):
        """Wait until the sound has really started, then say so. Windows'
        player can say a file is loaded and then never play it."""
        if ticket != self.loading or self.ctrl is None:
            return   # you've asked for something else, or stopped it
        state = self.ctrl.GetState()
        if state == self.media.MEDIASTATE_PAUSED:
            return   # you paused it, so it must have started
        if state == self.media.MEDIASTATE_PLAYING and self.ctrl.Tell() > 0:
            if self.announce:
                # Starting Windows' player can make the screen reader speak
                # about the window, so let that pass first.
                announcer.disturb()
                say(self.announce)
            return
        wait = self.START_WAIT if self.fallback else self.LONG_START_WAIT
        if time.monotonic() - self.started_at > wait:
            self.ctrl.Stop()
            self._failed()
            return
        wx.CallLater(250, self._watch, ticket)

    def _failed(self):
        timing.log(f"  player would not start {self.title!r}; fallback: {bool(self.fallback)}")
        if self.fallback:
            fallback, self.fallback = self.fallback, None
            fallback()
        else:
            say("Could not play it.")

    def play_youtube(self, url):
        self.source = ('youtube', url, None)
        self.loading += 1
        ticket = self.loading
        say("Loading video...")

        def worker():
            try:
                import yt_dlp
                with yt_dlp.YoutubeDL(youtube_options()) as ydl:
                    info = ydl.extract_info(url, download=False)
                stream, title = info.get('url'), info.get('title') or "the video"
                if not stream:
                    raise ValueError("no audio")
            except Exception:
                wx.CallAfter(say, "Could not load the video.")
                return
            if ticket == self.loading:
                wx.CallAfter(self.play, stream, title, f"Playing {title}.",
                             lambda: self._fetch_youtube(url, title, ticket))
        threading.Thread(target=worker, daemon=True).start()

    def _fetch_youtube(self, url, title, ticket):
        """Windows' player wouldn't play YouTube's stream: fetch the sound
        into a file, repack it into an ordinary .m4a, and play that."""
        say("Getting it ready...")

        def worker():
            clear_player_temp()
            try:
                os.makedirs(PLAYER_TEMP, exist_ok=True)
                path = os.path.join(PLAYER_TEMP, f"youtube-{ticket}-{int(time.time())}.m4a")
                download_youtube(url, path)
            except Exception:
                say("Could not load the video.")
                return
            if ticket == self.loading:
                wx.CallAfter(self.play, path, title, f"Playing {title}.")
        threading.Thread(target=worker, daemon=True).start()

    # How long Suno's page gets to load and start.
    SUNO_WAIT = 25.0

    def play_suno(self, url):
        """Play a Suno song through Suno's own player, kept out of sight."""
        self.source = ('suno', url, None)
        self.loading += 1
        ticket = self.loading
        say("Loading song...")

        def worker():
            try:
                song = suno.song_id(url)
            except Exception as e:
                timing.log(f"  Suno link not found: {e!r}")
                wx.CallAfter(self._suno_failed, ticket)
                return
            wx.CallAfter(self._start_suno, song, ticket)
        threading.Thread(target=worker, daemon=True).start()

    def _start_suno(self, song, ticket):
        if ticket != self.loading:
            return
        import wx.media
        self.media = wx.media
        try:
            if self.suno is None:
                self.suno = suno.SunoControl(self.frame)
        except Exception as e:
            say(f"Could not start Suno's player. {e} Control+Shift+Enter opens the song in your browser.")
            return
        if self.ctrl is not None:
            self.ctrl.Stop()
        self.active = self.suno
        if self.level is not None:
            self.suno.volume = self.level
        self.title = "the song"
        self.suno.load(song)
        self.started_at = time.monotonic()
        wx.CallLater(250, self._watch_suno, ticket)

    def _watch_suno(self, ticket):
        if ticket != self.loading or self.active is not self.suno:
            return
        if self.suno.started:
            self.title = self.suno.title
            announcer.disturb()
            say(f"Playing {self.title}.")
        elif time.monotonic() - self.started_at > self.SUNO_WAIT:
            self.suno.Stop()
            self._suno_failed(ticket)
        else:
            wx.CallLater(250, self._watch_suno, ticket)

    def _suno_failed(self, ticket):
        if ticket == self.loading:
            say("Could not play the song. Control+Shift+Enter opens it in your browser.")

    def _state(self):
        if self.active is None:
            return None
        return self.active.GetState()

    def toggle_pause(self):
        state = self._state()
        if state is None:
            say("Nothing is playing.")
        elif state == self.media.MEDIASTATE_PLAYING:
            self.active.Pause()
            say("Paused.")
        elif state == self.media.MEDIASTATE_PAUSED:
            self.active.Play()
            say("Playing.")
        else:
            say("Nothing is playing.")

    def stop(self):
        state = self._state()
        self.loading += 1
        if state is not None and state != self.media.MEDIASTATE_STOPPED:
            self.active.Stop()
            say("Stopped.")
        elif self.suno is not None and self.active is self.suno and self.suno.path:
            self.suno.Stop()   # still loading
            say("Stopped.")
        else:
            say("Nothing is playing.")

    def seek(self, seconds):
        state = self._state()
        if state is None or state == self.media.MEDIASTATE_STOPPED:
            say("Nothing is playing.")
            return
        length = self.active.Length()
        pos = max(0, self.active.Tell() + seconds * 1000)
        if length > 0:
            pos = min(pos, length - 500)
        self.active.Seek(pos)
        say(clock(pos))

    def volume(self, step):
        if self.active is None:
            say("Nothing is playing.")
            return
        vol = min(1.0, max(0.0, round(self.active.GetVolume() + step, 2)))
        self.level = vol
        self.active.SetVolume(vol)
        say(f"Volume {int(vol * 100)} percent.")

    def status(self):
        state = self._state()
        if state is None or state == self.media.MEDIASTATE_STOPPED:
            say("Nothing is playing.")
            return
        word = "Paused" if state == self.media.MEDIASTATE_PAUSED else "Playing"
        length, at = self.active.Length(), self.active.Tell()
        where = f"{clock(at)} of {clock(length)}" if length > 0 else clock(at)
        say(f"{word} {self.title}, {where}.")

    def close(self):
        self.loading += 1
        if self.suno is not None:
            self.suno.Stop()
        if self.ctrl is not None:
            try:
                self.ctrl.Stop()
                self.ctrl.Load("")   # let go of the file so it can be removed
            except Exception:
                pass
        clear_player_temp()


# --- Dialogs ---

class ViewerDialog(wx.Dialog):
    """Text to read at your own pace in an ordinary read-only edit box."""

    def __init__(self, parent, title, text):
        super().__init__(parent, title=title, size=(640, 480),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        box = wx.TextCtrl(self, value=text.replace("\n", "\r\n"),
                          style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        box.SetName(title)
        close = wx.Button(self, wx.ID_CANCEL, "Close")
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(box, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        box.SetInsertionPoint(0)
        box.SetFocus()


class NameCompletion:
    """@name completion for a dialog with a text box in self.text: on an
    @name, Up and Down Arrows go through matching people and Tab puts one in."""

    def setup_completion(self, mastodon):
        self.mastodon = mastodon
        self.completion = {'query': None, 'matches': [], 'index': -1}

    def completed(self):
        """Called after a name has been put in."""

    def completion_key(self, event):
        """Act on a key pressed in the box. True if it was used."""
        key = event.GetKeyCode()
        if event.GetModifiers() != wx.MOD_NONE or not self.word_at_cursor():
            return False
        if key in (wx.WXK_UP, wx.WXK_DOWN, wx.WXK_NUMPAD_UP, wx.WXK_NUMPAD_DOWN):
            self.move_completion(-1 if key in (wx.WXK_UP, wx.WXK_NUMPAD_UP) else 1)
        elif key == wx.WXK_TAB:
            self.complete()
        else:
            return False
        return True

    def word_at_cursor(self):
        """(text, start, end, query) for an @word at the cursor, or None."""
        if self.mastodon is None:
            return None
        text = self.text.GetValue()
        pos = max(0, min(self.text.GetInsertionPoint(), len(text)))
        start = pos
        while start > 0 and not text[start - 1].isspace():
            start -= 1
        end = pos
        while end < len(text) and not text[end].isspace():
            end += 1
        word = text[start:end]
        if len(word) < 2 or not word.startswith("@"):
            return None
        return text, start, end, word[1:]

    def lookup(self, query):
        state = self.completion
        if state['query'] != query:
            state.update(query=query, matches=[], index=-1)
            try:
                with busy():
                    # People you follow first, then everyone else.
                    found = list(self.mastodon.account_search(query, limit=10, following=True))
                    found += list(self.mastodon.account_search(query, limit=10))
                seen = set()
                for a in found:
                    if a['acct'] not in seen and len(state['matches']) < 10:
                        seen.add(a['acct'])
                        state['matches'].append((a['acct'], a.get('display_name') or a.get('username') or ""))
            except Exception:
                state['query'] = None
                say("Could not search for people.")
                return False
        if not state['matches']:
            say(f"No one found for @{query}.")
            return False
        return True

    def move_completion(self, step):
        found = self.word_at_cursor()
        if not self.lookup(found[3]):
            return
        state = self.completion
        index = 0 if state['index'] < 0 else state['index'] + step
        if 0 <= index < len(state['matches']):
            state['index'] = index
            acct, name = state['matches'][index]
            say(f"@{acct}, {name}, {index + 1} of {len(state['matches'])}")
        else:
            wx.Bell()

    def complete(self):
        text, start, end, query = self.word_at_cursor()
        if not self.lookup(query):
            return
        acct, name = self.completion['matches'][max(self.completion['index'], 0)]
        rest = text[end:]
        if not rest.startswith(" "):
            rest = " " + rest
        self.text.ChangeValue(text[:start] + "@" + acct + rest)
        self.text.SetInsertionPoint(start + len(acct) + 2)
        self.completed()
        self.completion.update(query=None, matches=[], index=-1)
        say(f"@{acct}")


class WhenChoice:
    """A "When to post" combo box for a dialog, and a box to type a date and
    time in, used only when "Another date and time" is chosen."""

    when_box = None

    def add_when(self, sizer, now=True):
        """Without now, there's no "Now" to choose (for changing the time of
        a post that's already scheduled)."""
        self.times = ([(None, "Now")] if now else []) + core.quick_times()
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self, label="Whe&n to post:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.when_choice = wx.Choice(self, choices=[label for _, label in self.times]
                                     + ["Another date and time, typed in the next box"])
        self.when_choice.SetName("When to post")
        self.when_choice.SetSelection(0)
        row.Add(self.when_choice, 1)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        name = "Date and time, such as tomorrow 3 PM"
        row.Add(wx.StaticText(self, label=name + ":"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.when_box = wx.TextCtrl(self)
        self.when_box.SetName(name)
        self.when_box.Disable()
        row.Add(self.when_box, 1)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.when_choice.Bind(wx.EVT_CHOICE, self.on_when)

    def on_when(self, event):
        self.when_box.Enable(self.when_choice.GetSelection() == len(self.times))

    def when(self):
        """None for now, or the time chosen. ValueError, with a message to
        say, if it can't be used."""
        if self.when_box is None:
            return None
        i = self.when_choice.GetSelection()
        when = self.times[i][0] if i < len(self.times) else core.parse_when(self.when_box.GetValue())
        if when is None:
            return None
        if isinstance(when, timedelta):
            when = datetime.now() + when
        return core.check_when(when)

    def when_problem(self):
        """Says what's wrong with the time and goes to it. True if there's a
        problem; otherwise the time is kept in self.chosen_when."""
        try:
            self.chosen_when = self.when()
            return False
        except ValueError as e:
            say(str(e))
            (self.when_box if self.when_box.IsEnabled() else self.when_choice).SetFocus()
            return True


class ComposeDialog(NameCompletion, WhenChoice, wx.Dialog):
    """A box to type a post in. Enter sends, Shift+Enter is a new line. On an
    @name, Up and Down Arrows go through matching people and Tab puts one in.

    With people (a list of (handle, label)), a list of checkboxes below the
    box says who the reply goes to, all ticked; untick anyone who should be
    left out. With people_required, at least one must stay ticked.

    With visibility (public, unlisted, private or direct), a "Who can see
    it" combo box starts on that choice. With scheduling, a "When to post"
    combo box lets the post wait for its time; chosen_when is that time, or
    None for now."""

    chosen_when = None

    def __init__(self, parent, prompt, default="", mastodon=None, limit=500, max_media=0,
                 people=None, people_required=False, visibility=None, scheduling=False):
        super().__init__(parent, title=prompt, size=(560, 480 if scheduling else 400),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.setup_completion(mastodon)
        self.limit = limit
        self.max_media = max_media
        self.media = []  # (file path, description)
        self.people = list(people or [])
        self.people_required = people_required
        label = wx.StaticText(self, label=prompt)
        self.text = wx.TextCtrl(self, value=default, style=wx.TE_MULTILINE)
        self.text.SetName(prompt)
        self.count = wx.StaticText(self, label="")
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(label, 0, wx.ALL, 8)
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.count, 0, wx.ALL, 8)
        self.audience = None
        if visibility:
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(self, label="&Who can see it:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
            self.audience = wx.Choice(self, choices=[label for _, label in VISIBILITIES])
            self.audience.SetName("Who can see it")
            keys = [key for key, _ in VISIBILITIES]
            self.audience.SetSelection(keys.index(visibility) if visibility in keys else 0)
            row.Add(self.audience, 1)
            sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        if scheduling:
            self.add_when(sizer)
        self.people_list = None
        if self.people:
            title = "People in this conversation (untick anyone to leave out)"
            sizer.Add(wx.StaticText(self, label=title), 0, wx.LEFT | wx.RIGHT, 8)
            self.people_list = wx.CheckListBox(self, choices=[label for _, label in self.people],
                                               size=(-1, 90))
            self.people_list.SetName(title)
            for i in range(len(self.people)):
                self.people_list.Check(i)
            self.people_list.SetSelection(0)
            self.people_list.Bind(wx.EVT_CHECKLISTBOX, self.on_text)
            sizer.Add(self.people_list, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        if max_media:
            sizer.Add(wx.StaticText(self, label="Attachments"), 0, wx.LEFT | wx.RIGHT, 8)
            self.media_list = wx.ListBox(self, size=(-1, 70))
            self.media_list.SetName("Attachments")
            sizer.Add(self.media_list, 0, wx.EXPAND | wx.ALL, 8)
            attach = wx.Button(self, label="Attach &media...")
            self.remove = wx.Button(self, label="&Remove attachment")
            attach.Bind(wx.EVT_BUTTON, self.on_attach)
            self.remove.Bind(wx.EVT_BUTTON, self.on_remove)
            buttons.Add(attach, 0, wx.RIGHT, 8)
            buttons.Add(self.remove, 0, wx.RIGHT, 24)
            self.update_media()
        send = wx.Button(self, wx.ID_OK, "&Send")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        send.Bind(wx.EVT_BUTTON, lambda e: self.send())
        buttons.Add(send, 0, wx.RIGHT, 8)
        buttons.Add(cancel)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.text.Bind(wx.EVT_TEXT, self.on_text)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.on_text(None)
        self.text.SetFocus()
        self.text.SetInsertionPointEnd()

    def value(self):
        return self.text.GetValue().replace("\r\n", "\n").strip()

    def visibility(self):
        """public, unlisted, private or direct; None without the combo box."""
        return VISIBILITIES[self.audience.GetSelection()][0] if self.audience else None

    def chosen(self):
        """The handles still ticked, in order."""
        if not self.people_list:
            return []
        return [handle for i, (handle, _) in enumerate(self.people) if self.people_list.IsChecked(i)]

    def send(self):
        if not self.value() and not self.media:
            say("Type something to send first, or press Escape to cancel.")
            return
        if self.people_required and not self.chosen():
            say("Tick at least one person to send it to.")
            return
        if self.visibility() == "direct" and not self.chosen() and "@" not in self.value():
            say("A direct post goes only to the people it mentions, and this mentions no one. "
                "Type an @name, or choose who can see it.")
            return
        if self.when_problem():
            return
        self.EndModal(wx.ID_OK)

    def update_media(self):
        self.media_list.Set([f"{os.path.basename(path)}: {desc or 'no description'}"
                             for path, desc in self.media] or ["None"])
        self.media_list.SetSelection(max(0, len(self.media) - 1))
        self.remove.Enable(bool(self.media))

    def on_attach(self, event):
        if len(self.media) >= self.max_media:
            wx.MessageBox(f"Your server allows {self.max_media} attachments on a post.", "Attach media",
                          wx.ICON_INFORMATION, self)
            return
        dlg = wx.FileDialog(self, "Attach a picture, video or sound", wildcard=MEDIA_WILDCARD,
                            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        path = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        dlg.Destroy()
        if not path:
            return
        dlg = wx.TextEntryDialog(self, f"Describe {os.path.basename(path)} for people who can't see or "
                                       "hear it (alt text). You can leave it blank.",
                                 "Description", style=wx.TextEntryDialogStyle | wx.TE_MULTILINE)
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        description = dlg.GetValue().strip()
        dlg.Destroy()
        self.media.append((path, description))
        self.update_media()
        self.text.SetFocus()
        say(f"Attached {os.path.basename(path)}.", interrupt=False)

    def on_remove(self, event):
        i = self.media_list.GetSelection()
        if 0 <= i < len(self.media):
            name = os.path.basename(self.media.pop(i)[0])
            self.update_media()
            say(f"Removed {name}.")

    def on_text(self, event):
        handles = " ".join(self.chosen())
        left = (self.limit - len(self.text.GetValue().replace("\r\n", "\n"))
                - (len(handles) + 1 if handles else 0))  # the @names go in front
        self.count.SetLabel(f"{left} characters left" if left >= 0 else f"{-left} characters too many")
        if event:
            event.Skip()

    def on_key(self, event):
        key = event.GetKeyCode()
        mods = event.GetModifiers()
        focus = wx.Window.FindFocus()
        if (self.when_box is not None and focus is self.when_box and mods == wx.MOD_NONE
                and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)):
            self.send()
            return
        if focus is not self.text:
            event.Skip()
            return
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and mods in (wx.MOD_NONE, wx.MOD_CONTROL):
            self.send()
        elif not self.completion_key(event):
            event.Skip()

    def completed(self):
        self.on_text(None)


class PollDialog(WhenChoice, wx.Dialog):
    """The whole poll on one form: the question, a box for each answer, how
    long it runs, whether people can pick more than one answer, and when to
    post it."""

    chosen_when = None

    def __init__(self, parent, max_options, max_length, durations):
        super().__init__(parent, title="New poll", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.max_length = max_length
        self.durations = durations
        grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=8)
        grid.AddGrowableCol(1)

        def field(label):
            grid.Add(wx.StaticText(self, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            box = wx.TextCtrl(self, size=(360, -1))
            box.SetName(label.replace("&", ""))
            grid.Add(box, 1, wx.EXPAND)
            return box

        self.question = field("&Question")
        self.answers = [field(f"Answer &{i + 1}" + ("" if i < 2 else " (optional)"))
                        for i in range(max_options)]
        grid.Add(wx.StaticText(self, label="&Runs for"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.duration = wx.Choice(self, choices=[label for _, label in durations])
        self.duration.SetName("Runs for")
        seconds = [s for s, _ in durations]
        self.duration.SetSelection(seconds.index(86400) if 86400 in seconds else 0)
        grid.Add(self.duration)
        self.multiple = wx.CheckBox(self, label="&Let people choose more than one answer")

        publish = wx.Button(self, wx.ID_OK, "&Publish")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        publish.SetDefault()
        publish.Bind(wx.EVT_BUTTON, self.on_publish)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(publish, 0, wx.RIGHT, 8)
        buttons.Add(cancel)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 10)
        sizer.Add(self.multiple, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.add_when(sizer)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.question.SetFocus()

    def values(self):
        """(question, answers, seconds, label, multiple)."""
        seconds, label = self.durations[self.duration.GetSelection()]
        answers = [a.GetValue().strip() for a in self.answers if a.GetValue().strip()]
        return self.question.GetValue().strip(), answers, seconds, label, self.multiple.GetValue()

    def problem(self):
        question, answers, *_ = self.values()
        if not question:
            return self.question, "Type the poll question."
        if len(answers) < 2:
            empty = next(a for a in self.answers if not a.GetValue().strip())
            return empty, "A poll needs at least 2 answers."
        for box in self.answers:
            n = len(box.GetValue().strip())
            if n > self.max_length:
                return box, f"{box.GetName()} is {n} characters. The limit is {self.max_length}."
        if len({a.lower() for a in answers}) < len(answers):
            return self.answers[0], "Two answers are the same."
        return None

    def on_publish(self, event):
        problem = self.problem()
        if problem:
            box, message = problem
            say(message)
            box.SetFocus()
            return
        if self.when_problem():
            return
        self.EndModal(wx.ID_OK)


class TimeDialog(WhenChoice, wx.Dialog):
    """A new time for a scheduled post, in chosen_when."""

    chosen_when = None

    def __init__(self, parent, current):
        super().__init__(parent, title="Change the time", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label=f"Now set for {current}."), 0, wx.ALL, 8)
        self.add_when(sizer, now=False)
        ok = wx.Button(self, wx.ID_OK, "&Change")
        ok.SetDefault()
        ok.Bind(wx.EVT_BUTTON, lambda e: self.when_problem() or self.EndModal(wx.ID_OK))
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(ok, 0, wx.RIGHT, 8)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"))
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.when_choice.SetFocus()


class ScheduledDialog(wx.Dialog):
    """Your scheduled posts, the next one first. Enter changes the time of
    the one you're on, Delete cancels it."""

    def __init__(self, parent, mastodon, posts):
        super().__init__(parent, title="Scheduled posts", size=(640, 400),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.mastodon = mastodon
        self.posts = list(posts)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_HSCROLL | wx.WANTS_CHARS)
        self.list.SetName("Scheduled posts")
        self.change = wx.Button(self, label="Change &time...")
        self.remove = wx.Button(self, label="&Delete")
        self.change.Bind(wx.EVT_BUTTON, lambda e: self.change_time())
        self.remove.Bind(wx.EVT_BUTTON, lambda e: self.delete())
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.change, 0, wx.RIGHT, 8)
        buttons.Add(self.remove, 0, wx.RIGHT, 8)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Close"))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.change_time())
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.show_posts(0)
        self.list.SetFocus()

    def show_posts(self, selected):
        self.list.Set([core.scheduled_summary(p) for p in self.posts] or ["No scheduled posts"])
        self.list.SetSelection(max(0, min(selected, len(self.posts) - 1)))
        self.change.Enable(bool(self.posts))
        self.remove.Enable(bool(self.posts))

    def current(self):
        i = self.list.GetSelection()
        return self.posts[i] if 0 <= i < len(self.posts) else None

    def on_key(self, event):
        key = event.GetKeyCode()
        if wx.Window.FindFocus() is self.list and event.GetModifiers() == wx.MOD_NONE:
            if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
                self.change_time()
                return
            if key in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE):
                self.delete()
                return
        event.Skip()

    def change_time(self):
        post = self.current()
        if not post:
            return
        dlg = TimeDialog(self, core.describe_when(post['scheduled_at']))
        when = dlg.chosen_when if dlg.ShowModal() == wx.ID_OK else None
        dlg.Destroy()
        if when is None:
            return
        try:
            with busy():
                updated = self.mastodon.scheduled_status_update(post['id'], when)
        except Exception as e:
            say(f"Could not change the time. {e}")
            return
        post['scheduled_at'] = updated['scheduled_at']
        self.posts.sort(key=lambda p: core.parse_time(p['scheduled_at']))
        self.show_posts(next(i for i, p in enumerate(self.posts) if p is post))
        self.list.SetFocus()
        say(f"Now scheduled for {core.describe_when(post['scheduled_at'])}.", interrupt=False)

    def delete(self):
        post = self.current()
        if not post:
            return
        dlg = wx.MessageDialog(self, f"Delete this scheduled post? It won't be published. "
                                     f"{core.scheduled_summary(post)}", APP_NAME,
                               wx.YES_NO | wx.ICON_QUESTION | wx.NO_DEFAULT)
        sure = dlg.ShowModal() == wx.ID_YES
        dlg.Destroy()
        if not sure:
            say("Not deleted.")
            return
        try:
            with busy():
                self.mastodon.scheduled_status_delete(post['id'])
        except Exception as e:
            say(f"Could not delete it. {e}")
            return
        i = self.list.GetSelection()
        self.posts.remove(post)
        self.show_posts(i)
        self.list.SetFocus()
        say("Scheduled post deleted.", interrupt=False)


class PersonDialog(NameCompletion, wx.Dialog):
    """Whose posts to read: a list of the people in a post, and below it a
    box to type anyone's @name instead, with the same completion as when
    writing a post. Enter in either opens. Returns with person() (an account
    from the list) or handle() (what was typed). With typing, the box starts
    with the focus instead of the list."""

    def __init__(self, parent, people, mastodon=None, typing=False):
        super().__init__(parent, title="Whose posts", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.setup_completion(mastodon)
        self.people = list(people)
        self.from_list = False
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.list = None
        if self.people:
            sizer.Add(wx.StaticText(self, label="&People in this post"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
            self.list = wx.ListBox(self, choices=[person_label(p) for p in self.people], size=(420, 120))
            self.list.SetName("People in this post")
            self.list.SetSelection(0)
            sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 10)
        sizer.Add(wx.StaticText(self, label="Or &type @ and part of a name, then Up or Down Arrow"),
                  0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.text = wx.TextCtrl(self, size=(420, -1))
        self.text.SetName("Or type @ and part of a name, then Up or Down Arrow")
        sizer.Add(self.text, 0, wx.EXPAND | wx.ALL, 10)
        show = wx.Button(self, wx.ID_OK, "&Open")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        show.SetDefault()
        show.Bind(wx.EVT_BUTTON, self.on_open)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(show, 0, wx.RIGHT, 8)
        buttons.Add(cancel)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        if self.list:
            self.list.Bind(wx.EVT_LISTBOX_DCLICK, self.on_open)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        if self.list and not typing:
            self.list.SetFocus()
        else:
            self.text.SetFocus()

    def on_key(self, event):
        if wx.Window.FindFocus() is not self.text or not self.completion_key(event):
            event.Skip()

    def handle(self):
        """What was typed; or, if you've arrowed to one of the matches
        without pressing Tab, that person."""
        if self.from_list:
            return ""
        found, state = self.word_at_cursor(), self.completion
        if found and state['index'] >= 0 and state['query'] == found[3]:
            return state['matches'][state['index']][0]
        text = self.text.GetValue().strip().lstrip("@")
        return text.split()[0] if text else ""

    def person(self):
        """The person picked in the list, unless a name was typed. Enter in
        the list always means the list."""
        if self.handle() or not self.list:
            return None
        i = self.list.GetSelection()
        return self.people[i] if 0 <= i < len(self.people) else None

    def on_open(self, event):
        self.from_list = self.list is not None and wx.Window.FindFocus() is self.list
        if not self.handle() and not self.person():
            say("Type a name first, or press Escape to cancel.")
            self.text.SetFocus()
            return
        self.EndModal(wx.ID_OK)


class LoginDialog(wx.Dialog):
    """Asks for the server, then logs in through the browser (or with a
    pasted access token). EndModal(wx.ID_OK) once logged in."""

    def __init__(self, parent=None, message=""):
        super().__init__(parent, title="Log in to Mastodon", size=(520, 300))
        self.login = None
        self.account = None
        intro = (message + " " if message else "") + \
            "Type the name of your Mastodon server, then choose Log in with browser."
        self.info = wx.StaticText(self, label=intro)
        label = wx.StaticText(self, label="Mastodon server")
        self.server = wx.TextCtrl(self, value=mastauth.saved_server())
        self.server.SetName("Mastodon server")
        browser = wx.Button(self, wx.ID_OK, "Log in with &browser")
        token = wx.Button(self, label="Use an access &token...")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for b in (browser, token, cancel):
            buttons.Add(b, 0, wx.RIGHT, 8)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.info, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(label, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.server, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(buttons, 0, wx.ALL, 8)
        self.SetSizer(sizer)
        self.info.Wrap(480)
        browser.SetDefault()
        browser.Bind(wx.EVT_BUTTON, self.on_browser)
        token.Bind(wx.EVT_BUTTON, self.on_token)
        self.Bind(wx.EVT_BUTTON, self.on_cancel, id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda e: self.on_cancel(None))
        self.server.SetFocus()
        self.server.SelectAll()

    def on_browser(self, event):
        if self.login:
            self.login.stop()
        server = self.server.GetValue()
        self.login = mastauth.BrowserLogin(server, lambda acct, err: wx.CallAfter(self.on_done, acct, err))
        try:
            with busy():
                url = self.login.start()
        except Exception as e:
            self.login.stop()
            self.login = None
            wx.MessageBox(f"Could not reach {server}. {e}", "Log in", wx.ICON_ERROR, self)
            return
        webbrowser.open(url)
        text = ("Your web browser is open at your server's login page. Log in as you normally do and "
                "choose Authorize. MastMuffin carries on by itself when you're done.")
        self.info.SetLabel(text)
        self.info.Wrap(480)
        say(text, interrupt=False)

    def on_done(self, acct, error):
        if not self:
            return
        if acct:
            self.account = acct
            if self.login:
                self.login.stop()
            say(f"Logged in as {acct}.")
            self.EndModal(wx.ID_OK)
        else:
            self.Raise()
            say(f"Login was not completed. {error}")
            self.info.SetLabel(f"Login was not completed: {error}. Try again.")
            self.info.Wrap(480)

    def on_token(self, event):
        dlg = wx.TextEntryDialog(self, "In your Mastodon web settings, under Development, create a new "
                                       "application with read, write, follow and push access, then paste "
                                       "its access token here.", "Access token")
        if dlg.ShowModal() == wx.ID_OK and dlg.GetValue().strip():
            try:
                with busy():
                    self.account = mastauth.use_token(self.server.GetValue(), dlg.GetValue().strip())
            except Exception as e:
                wx.MessageBox(f"That token did not work. {e}", "Log in", wx.ICON_ERROR, self)
            else:
                dlg.Destroy()
                if self.login:
                    self.login.stop()
                say(f"Logged in as {self.account}.")
                self.EndModal(wx.ID_OK)
                return
        dlg.Destroy()

    def on_cancel(self, event):
        if self.login:
            self.login.stop()
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)


def run_login(parent=None, message=""):
    """The login box. Returns a client, or None if cancelled."""
    dlg = LoginDialog(parent, message)
    result = dlg.ShowModal()
    dlg.Destroy()
    return mastauth.saved_client() if result == wx.ID_OK else None


# --- The feed ---

NO_POSTS = "No posts."


class FeedView(wx.Panel):
    """The feed as an ordinary Windows list, one post per item, so the screen
    reader reads and brailles posts itself as you arrow, the way it does in
    any list. The label above it names the feed."""

    def __init__(self, parent, frame):
        super().__init__(parent)
        self.frame = frame
        self.label = wx.StaticText(self, label="Home")
        # WANTS_CHARS: without it the window takes Enter and Escape for itself
        # (default and cancel buttons) and they never reach MastMuffin.
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_NEEDED_SB | wx.WANTS_CHARS)
        self.list.SetName("Home")
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.label, 0, wx.ALL, 6)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        self.SetSizer(sizer)
        self.shown_keys = []   # what each list item is, top to bottom
        self.shown_texts = []
        self.list.Bind(wx.EVT_KEY_DOWN, frame.on_key)
        self.list.Bind(wx.EVT_CHAR, self.on_char)
        self.list.Bind(wx.EVT_LISTBOX, frame.on_select)
        self.list.Bind(wx.EVT_CONTEXT_MENU, lambda e: frame.context_menu())  # right-click

    def SetFocus(self):
        self.list.SetFocus()

    def on_char(self, event):
        """Typed letters are MastMuffin's keys, never the list's own jump to
        the first item starting with that letter (which could otherwise move
        you when a key opens a box, such as R for reply)."""
        if event.GetUnicodeKey() >= 32 and not (event.GetModifiers() & (wx.MOD_CONTROL | wx.MOD_ALT)):
            return
        event.Skip()

    def set_feed_name(self, name):
        if self.label.GetLabel() != name:
            self.label.SetLabel(name)
            self.list.SetName(name)

    def show(self, keys, texts, selected):
        """Make the list hold texts, changing as little as possible, and
        select item number selected. Only what really changed is touched, so
        the screen reader isn't made to read the same post again. Returns
        True if the selection was moved (the screen reader reads it)."""
        old_keys, old_texts, lb = self.shown_keys, self.shown_texts, self.list
        n_old, n_new = len(old_keys), len(keys)
        moved = False
        if keys == old_keys:
            changed = [i for i in range(n_new) if texts[i] != old_texts[i]]
        elif n_old and n_new > n_old and keys[n_new - n_old:] == old_keys:
            lb.InsertItems(texts[:n_new - n_old], 0)       # newer posts above
            changed = [i for i in range(n_new - n_old, n_new) if texts[i] != old_texts[i - (n_new - n_old)]]
        elif n_old and n_new > n_old and keys[:n_old] == old_keys:
            lb.AppendItems(texts[n_old:])                  # more posts below
            changed = [i for i in range(n_old) if texts[i] != old_texts[i]]
        else:
            lb.Set(texts)
            changed = []
            moved = True
        for i in changed:
            lb.SetString(i, texts[i])  # an edited post
        self.shown_keys, self.shown_texts = list(keys), list(texts)
        if n_new and (moved or lb.GetSelection() != selected):
            lb.SetSelection(selected)
            moved = True
        return moved


class MainFrame(wx.Frame):
    def __init__(self, mastodon, db):
        super().__init__(None, title=APP_NAME, size=(800, 560))
        self.db = db
        self.player = Player(self)
        self.panel = FeedView(self, self)
        self.summaries = {}  # (post id, edit time) -> what the list shows for it
        self.session = 0
        self.stream = None
        self.poll_stop = None
        self.last_stream_warning = 0
        self.settings = mastauth.load_settings()
        self.updates = updater.Updates(
            self, APP_NAME, VERSION, REPO, RELEASE_ZIP, ABOUT_TEXT, say, self.settings.get,
            lambda key, value: mastauth.update_setting(self.settings, key, value),
            os.path.join(os.environ.get("LOCALAPPDATA") or mastauth.CONFIG_DIR, "MastMuffin"))
        self.build_menu()
        self.beat_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.heartbeat, self.beat_timer)
        self.beat_timer.Start(100)
        self.ages = {}  # post id -> "posted 3 minutes ago", as last worked out
        self.translations = {}  # post id -> (translation, language name), for Control+T again
        self.server_translates = None  # found out the first time you translate
        self.describer = describe.Describer()  # Gemini in a hidden Chrome, started when needed
        self.picture_descriptions = {}  # post id -> [description of each picture], for Enter again
        self.describing = False
        self.age_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.refresh_ages(), self.age_timer)
        self.age_timer.Start(60 * 1000)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_ACTIVATE, self.on_activate)
        announcer.frame = self
        self.start_session(mastodon)

    def on_activate(self, event):
        if event.GetActive():
            # Back from a box, or from another program: the screen reader
            # reads the window and the post first.
            announcer.disturb()
        else:
            announcer.drop()
        event.Skip()

    def build_menu(self):
        menu = wx.Menu()
        self.order_item = menu.AppendCheckItem(wx.ID_ANY, "&Newest posts at the bottom\tCtrl+R")
        self.order_item.Check(self.newest_at_bottom())
        self.reset_order_item = menu.Append(wx.ID_ANY, "Put the &feeds back in their usual order")
        self.reset_order_item.Enable(self.feed_order() != core.FEEDS)
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.reset_feed_order), self.reset_order_item)
        download_item = menu.Append(wx.ID_ANY, "&Download picture, audio or video...\tCtrl+D")
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.download), download_item)
        translate_item = menu.Append(wx.ID_ANY, "&Translate post\tCtrl+T")
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.translate), translate_item)
        scheduled_item = menu.Append(wx.ID_ANY, "&Scheduled posts (9)...")
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.scheduled_posts), scheduled_item)
        self.timing_item = menu.AppendCheckItem(wx.ID_ANY, "Record a &timing log")
        self.timing_item.Check(timing.enabled)
        self.Bind(wx.EVT_MENU, lambda e: self.toggle_timing(), self.timing_item)
        login_item = menu.Append(wx.ID_ANY, "&Log in to another account...")
        menu.AppendSeparator()
        exit_item = menu.Append(wx.ID_EXIT, "E&xit")
        bar = wx.MenuBar()
        bar.Append(menu, "&MastMuffin")
        help_menu = wx.Menu()
        help_item = help_menu.Append(wx.ID_HELP, "&Keys and help\tF1")
        update_item = help_menu.Append(wx.ID_ANY, "Check for &updates...")
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.updates.check), update_item)
        start_item = help_menu.AppendCheckItem(wx.ID_ANY, "Check for updates when MastMuffin &starts")
        start_item.Check(self.updates.at_start())
        self.Bind(wx.EVT_MENU, lambda e: self.updates.toggle_at_start(), start_item)
        help_menu.AppendSeparator()
        about_item = help_menu.Append(wx.ID_ABOUT, "&About MastMuffin")
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.updates.about), about_item)
        bar.Append(help_menu, "&Help")
        self.SetMenuBar(bar)
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.show_help), help_item)
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.toggle_order), self.order_item)
        self.Bind(wx.EVT_MENU, lambda e: self.acting_on(self.switch_account), login_item)
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), exit_item)

    # --- Timing log ---

    def toggle_timing(self):
        if not timing.enabled:
            timing.enabled = True
            timing.log(f"=== timing log on. Prism backend: {self._backend_name()}, "
                       f"{self.where()}, threads {threading.active_count()}")
            say("Recording a timing log.")
        else:
            timing.log("=== timing log off")
            timing.enabled = False
            say("Timing log stopped.")
        self.timing_item.Check(timing.enabled)

    def _backend_name(self):
        try:
            return speech._get_backend().name
        except Exception as e:
            return f"none ({e})"

    def heartbeat(self, event):
        """Every 100 ms: notes when the window was too busy to tick on time,
        and now and then what's going on."""
        now = time.perf_counter()
        gap = now - getattr(self, 'last_beat', now)
        self.last_beat = now
        if not timing.enabled:
            return
        if gap > 0.3:
            timing.log(f"!! window was busy for {gap * 1000:.0f} ms")
        if now - getattr(self, 'last_status', 0) > 10:
            self.last_status = now
            timing.log(f"-- {self.where()}, {len(self.timeline)} posts, threads {threading.active_count()}, "
                       f"active {self.IsActive()}, focus on feed {wx.Window.FindFocus() is self.panel.list}")

    # --- Which way feeds run ---

    def newest_at_bottom(self):
        return bool(self.settings.get('newest_at_bottom'))

    def flipped(self):
        """True when the feed on screen runs oldest to newest. Threads always
        read in conversation order, first post at the top."""
        return self.newest_at_bottom() and not self.thread_stack

    # The feeds on keys 1 to 7. Control+Shift+Up Arrow moves the feed you're
    # in one place nearer 1, Control+Shift+Down Arrow nearer 7, swapping with
    # the feed that was there. Kept in settings.json.
    def feed_order(self):
        order = self.settings.get('feed_order')
        if isinstance(order, list) and sorted(order) == sorted(core.FEEDS):
            return list(order)
        return list(core.FEEDS)

    def move_feed(self, step):
        if self.thread_stack:
            say("Close this first with Escape, then move the feed.")
            return
        order = self.feed_order()
        if self.feed_name not in order:
            say("Only feeds 1 to 7 can be moved. Open one with its number first.")
            return
        i = order.index(self.feed_name)
        j = i + step
        if not 0 <= j < len(order):
            say(f"{self.feed_name} is already {i + 1}.")
            return
        order[i], order[j] = order[j], order[i]
        mastauth.update_setting(self.settings, 'feed_order', order)
        self.reset_order_item.Enable(True)
        say(f"{self.feed_name} is now {j + 1}. {order[i]} is {i + 1}.")

    def next_feed(self, step):
        """Tab or Alt+Right Arrow: the next feed in your order (after 7, back
        to 1). Shift+Tab or Alt+Left Arrow: the one before. From a thread, from the feed it was
        opened in; from a hashtag, Right goes to 1 and Left to 7."""
        order = self.feed_order()
        here = self.thread_stack[0]['feed'] if self.thread_stack else self.feed_name
        if here in order:
            target = order[(order.index(here) + step) % len(order)]
        else:
            target = order[0] if step > 0 else order[-1]
        self.open_feed(target)

    def reset_feed_order(self):
        mastauth.update_setting(self.settings, 'feed_order', list(core.FEEDS))
        self.reset_order_item.Enable(False)
        say("Feeds back in their usual order: " +
            ", ".join(f"{i} {name}" for i, name in enumerate(core.FEEDS, 1)) + ".")

    def toggle_order(self):
        mastauth.update_setting(self.settings, 'newest_at_bottom', not self.newest_at_bottom())
        self.order_item.Check(self.newest_at_bottom())
        self.update_view()  # the list turns over, staying on the same post, and reads it
        say(("Newest posts at the bottom. " if self.newest_at_bottom() else "Newest posts at the top. ")
            + self.where() + ".", interrupt=False)

    # --- Session: login, stream, catch-up poll ---

    def start_session(self, mastodon):
        self.mastodon = mastodon
        self.session += 1
        session = self.session
        self.feed_name = "Home"
        self.row = 0
        self.thread_stack = []
        self.home_spot = None
        self.default_visibility = "public"
        try:
            me = mastodon.account_verify_credentials()
            self.my_id = me['id']
            # The "Posting privacy" set in your Mastodon preferences.
            privacy = (me.get('source') or {}).get('privacy')
            if privacy in VISIBILITY_ORDER:
                self.default_visibility = privacy
        except Exception:
            self.my_id = None  # offline: own posts may sound an alert, nothing worse
        core.load_hidden_tags(mastodon)
        self.limit, self.max_media = core.post_limits(mastodon)

        # The newest posts, fresh from the server; offline, the ones saved
        # last time.
        try:
            self.timeline = core.fetch_home_start(mastodon, self.db)
        except Exception:
            self.timeline = self.db.get_cached_posts("Home", limit=core.START_POSTS)

        def notify(feeds, alerts, error=None):
            try:
                wx.CallAfter(self.on_live, session, feeds, alerts, error)
            except Exception:
                pass  # the app is closing

        try:
            self.stream = mastodon.stream_user(core.MastodonStreamer(self.db, notify, self.my_id),
                                               run_async=True, reconnect_async=True,
                                               reconnect_async_wait_sec=5)
        except Exception:
            self.stream = None
            wx.CallLater(1500, say, "Live updates could not start. Press G to refresh.", False)
        self.poll_stop = threading.Event()
        threading.Thread(target=core.poll_for_missed_posts,
                         args=(mastodon, self.db, notify, self.poll_stop),
                         kwargs={'my_id': self.my_id}, daemon=True).start()
        self.update_view()

    def stop_session(self):
        if self.poll_stop:
            self.poll_stop.set()
        if self.stream is not None:
            # Closing the live connection can wait on the server for 5 to
            # 10 seconds, which made quitting slow. Nothing needs to wait for
            # it, so it's closed in the background.
            stream, self.stream = self.stream, None

            def close_stream():
                try:
                    stream.close()
                except Exception:
                    pass
            threading.Thread(target=close_stream, daemon=True, name="close live connection").start()

    def switch_account(self):
        if not self.confirm("Log out of this account and log in to another one?", default=False):
            return
        client = run_login(self, "")
        if client is None:
            say("Still logged in to the same account.")
            return
        self.stop_session()
        self.db.clear()
        self.start_session(client)
        self.panel.SetFocus()
        self.update_view(read=True)
        say("Home loaded.", interrupt=False)

    def on_close(self, event):
        self.Hide()
        self.beat_timer.Stop()
        self.age_timer.Stop()
        self.stop_session()
        self.player.close()
        self.describer.close()
        self.Destroy()

    def on_live(self, session, feeds, alerts, error):
        if not self or session != self.session:
            return
        start = time.perf_counter()
        self._on_live(feeds, alerts, error)
        if timing.enabled:
            timing.log(f"live {sorted(feeds)} alerts {sorted(alerts)} error {error!r} "
                       f"took {(time.perf_counter() - start) * 1000:.1f} ms")

    def _on_live(self, feeds, alerts, error):
        if alerts:
            play_alert(alerts)
        if error:
            # Only while you're in MastMuffin, and not over and over.
            if self.IsActive() and time.time() - self.last_stream_warning > 60:
                self.last_stream_warning = time.time()
                say("Live connection lost. Retrying.", interrupt=False)
            return
        if self.feed_name in feeds:
            self.merge_new()

    def merge_new(self):
        """Pick up newly saved posts, staying on the same post. Not while a
        thread is open, and not for Bookmarks and Favourites, whose saved
        order the cache can't keep."""
        if self.thread_stack or self.feed_name in core.SAVED_ORDER_FEEDS:
            return
        selected = self.current()
        selected_id = selected.get('id') if selected else None
        # What's shown plus only what's newer, so the list doesn't keep growing.
        top_id = self.timeline[0].get('id') if self.timeline else None
        newer = self.db.count_newer(self.feed_name, top_id) if top_id else 0
        self.timeline = self.db.get_cached_posts(self.feed_name, limit=max(20, len(self.timeline) + newer))
        ids = [item.get('id') for item in self.timeline]
        if selected_id in ids:
            self.row = ids.index(selected_id)
        else:
            self.row = min(self.row, max(0, len(self.timeline) - 1))
        self.update_view()

    # --- Helpers ---

    def current(self):
        if self.timeline and 0 <= self.row < len(self.timeline):
            return self.timeline[self.row]
        return None

    def where(self):
        if not self.timeline:
            return f"{self.feed_name}, no posts"
        shown = len(self.timeline) - self.row if self.flipped() else self.row + 1
        return f"{self.feed_name}, {shown} of {len(self.timeline)}"

    def say_current(self, interrupt=True):
        item = self.current()
        say(self.summary(item, fresh=True) if item else NO_POSTS, interrupt)

    def summary(self, item, fresh=False):
        """The line the list shows for a post: its text, worked out once per
        version of the post, then how long ago it was posted. The time is
        the one last worked out (refresh_ages keeps them up to date), or with
        fresh, the time now."""
        target = get_target(item)
        key = (str(item.get('id')), str(target.get('edited_at')), str(target.get('id')))
        text = self.summaries.get(key)
        if text is None:
            if len(self.summaries) > 5000:
                self.summaries.clear()
            text = self.summaries[key] = get_post_summary(item)
        post_id = str(item.get('id'))
        age = core.post_age(item) if fresh else self.ages.get(post_id)
        if age is None:
            age = self.ages[post_id] = core.post_age(item)
        if not age:
            return text
        text = text.rstrip()
        return f"{text}{'' if text.endswith(('.', '!', '?')) else '.'} {age[0].upper()}{age[1:]}."

    def refresh_ages(self):
        """Once a minute: bring the "posted 3 minutes ago" up to date. The
        post you're on is left alone (the screen reader would read it again
        if it changed); it catches up once you've moved off it."""
        if not self.timeline or getattr(self, 'acting', 0) or not self.IsActive():
            return
        current = self.current()
        current_id = str(current.get('id')) if current else None
        changed = False
        for item in self.timeline:
            post_id = str(item.get('id'))
            if post_id == current_id:
                continue
            age = core.post_age(item)
            if self.ages.get(post_id) != age:
                self.ages[post_id] = age
                changed = True
        if len(self.ages) > 5000:
            keep = {str(item.get('id')) for item in self.timeline}
            self.ages = {k: v for k, v in self.ages.items() if k in keep}
        if changed:
            self.update_view()

    def display_index(self, row):
        """Where a post (by its place in the newest-first list) is on screen."""
        return len(self.timeline) - 1 - row if self.flipped() else row

    def update_view(self, read=False):
        """Show the feed in the list, on the current post. With read, the
        current post is read even if the list didn't move to it (the screen
        reader reads it when it does)."""
        # Setting the title, even to the same text, makes the screen reader
        # notice a change, so only when the feed changes.
        title = f"{APP_NAME} - {self.feed_name}"
        if self.GetTitle() != title:
            self.SetTitle(title)
        self.panel.set_feed_name(self.feed_name)
        if self.timeline:
            self.row = min(max(self.row, 0), len(self.timeline) - 1)
            order = list(reversed(self.timeline)) if self.flipped() else self.timeline
            keys = [str(item.get('id')) for item in order]
            texts = [self.summary(item) for item in order]
            selected = self.display_index(self.row)
        else:
            keys, texts, selected = ["none"], [NO_POSTS], 0
        moved = self.panel.show(keys, texts, selected)
        if read and not moved:
            self.say_current(interrupt=False)

    def on_select(self, event):
        """You moved in the list (arrows, Home, End, a click)."""
        d = self.panel.list.GetSelection()
        if getattr(self, 'acting', 0):
            # Something moved the list while a key's action (a reply box, say)
            # was going on. That wasn't you: stay on your post.
            timing.log(f"  list moved to {d} during an action; put back")
            if self.timeline:
                self.panel.list.SetSelection(self.display_index(self.row))
            return
        if self.timeline and 0 <= d < len(self.timeline):
            self.row = len(self.timeline) - 1 - d if self.flipped() else d
        timing.log(f"  list moved to {d}: {self.where()}")

    def acting_on(self, action):
        """Run what a key or menu item does, keeping you on your post
        throughout."""
        self.acting = getattr(self, 'acting', 0) + 1
        try:
            action()
        finally:
            self.acting -= 1

    def ask_text(self, prompt, default=""):
        dlg = ComposeDialog(self, prompt, default, self.mastodon, self.limit)
        result = dlg.ShowModal()
        text = dlg.value() if result == wx.ID_OK else ""
        dlg.Destroy()
        return text

    def ask_post(self, prompt, visibility=None):
        """The post box with attachments and, given a visibility to start
        on, the "Who can see it" choice. (text, [(path, description)],
        visibility, when), or None if cancelled. when is None for now."""
        answer = self.ask_post_to(prompt, [], visibility=visibility)
        return answer and (answer[0], answer[1], answer[3], answer[4])

    def ask_post_to(self, prompt, people, required=False, visibility=None):
        """The post box with a checkbox for each of people (accounts), all
        ticked. (text, media, [accounts still ticked], visibility, when), or
        None if cancelled."""
        choices = [(get_clean_handle(p), f"{get_display_name(p)}, {get_clean_handle(p)}") for p in people]
        dlg = ComposeDialog(self, prompt, "", self.mastodon, self.limit, self.max_media,
                            people=choices, people_required=required, visibility=visibility,
                            scheduling=True)
        result = None
        if dlg.ShowModal() == wx.ID_OK:
            ticked = set(dlg.chosen())
            result = (dlg.value(), list(dlg.media), [p for p in people if get_clean_handle(p) in ticked],
                      dlg.visibility(), dlg.chosen_when)
        dlg.Destroy()
        return result

    def reply_visibility(self, post):
        """A reply starts as private as the post, or as your usual setting
        if that's more private, as on Mastodon's website."""
        theirs, mine = post.get('visibility'), self.default_visibility
        if theirs not in VISIBILITY_ORDER:
            return mine
        return max(theirs, mine, key=VISIBILITY_ORDER.index)

    @staticmethod
    def feed_for(visibility):
        return "Direct Messages" if visibility == "direct" else "Sent"

    @staticmethod
    def sent_to(visibility):
        return {"unlisted": " quietly", "private": " to followers only",
                "direct": " as a direct message"}.get(visibility, "")

    def send_post(self, text, media, **kwargs):
        """Upload any attachments, then publish. Returns the new post, or
        None after saying what went wrong."""
        media_ids = []
        for i, (path, description) in enumerate(media):
            name = os.path.basename(path)
            say(f"Uploading {name}..." if len(media) == 1 else f"Uploading {i + 1} of {len(media)}, {name}...")
            try:
                with busy():
                    uploaded = self.mastodon.media_post(path, mime_type=mimetypes.guess_type(path)[0],
                                                        description=description or None, synchronous=True)
                media_ids.append(uploaded['id'])
            except Exception as e:
                say(f"Could not upload {name}. {e}")
                return None
        try:
            with busy():
                return self.mastodon.status_post(text, media_ids=media_ids or None, **kwargs)
        except Exception as e:
            say(f"Could not send it. {e}")
            return None

    def was_scheduled(self, result):
        """Says when a post will go out, if it's waiting for its time."""
        if not core.is_scheduled(result):
            return False
        say(f"Scheduled for {core.describe_when(result['scheduled_at'])}.")
        return True

    def scheduled_posts(self):
        """9: the posts waiting on the server for their time."""
        say("Loading scheduled posts...")
        try:
            with busy():
                posts = core.fetch_scheduled(self.mastodon)
        except Exception as e:
            say(f"Could not load your scheduled posts. {e}")
            return
        if not posts:
            say("No scheduled posts.")
            return
        dlg = ScheduledDialog(self, self.mastodon, posts)
        dlg.ShowModal()
        dlg.Destroy()

    def choose(self, choices, prompt, default=None):
        """choices: list of (key, label). Returns the chosen key or None."""
        dlg = wx.SingleChoiceDialog(self, prompt, APP_NAME, [label for _, label in choices])
        keys = [k for k, _ in choices]
        if default in keys:
            dlg.SetSelection(keys.index(default))
        key = keys[dlg.GetSelection()] if dlg.ShowModal() == wx.ID_OK else None
        dlg.Destroy()
        return key

    def confirm(self, text, default=False):
        dlg = wx.MessageDialog(self, text, APP_NAME,
                               wx.YES_NO | wx.ICON_QUESTION | (wx.YES_DEFAULT if default else wx.NO_DEFAULT))
        answer = dlg.ShowModal() == wx.ID_YES
        dlg.Destroy()
        return answer

    def view(self, title, text):
        dlg = ViewerDialog(self, title, text)
        dlg.ShowModal()
        dlg.Destroy()

    def is_mine(self, post):
        return ('content' in post and self.my_id is not None
                and str((post.get('account') or {}).get('id')) == str(self.my_id))

    def refresh_thread(self, selected):
        if self.person_open():
            return  # someone's posts: G fetches them again
        try:
            with busy():
                self.timeline, self.row = core.refetch_thread(self.mastodon, self.thread_stack[-1]['post'],
                                                              selected)
        except Exception:
            pass
        self.update_view()

    # --- Keys ---

    def on_key(self, event):
        if not timing.enabled:
            self._on_key(event)
            return
        # How long the key waited before MastMuffin got to it, then how long
        # handling it took and how much of that was the screen reader.
        import ctypes
        waited = (ctypes.windll.kernel32.GetTickCount() - event.GetTimestamp()) & 0xFFFFFFFF
        start, speech_before = time.perf_counter(), timing.speech_seconds
        self._on_key(event)
        took = (time.perf_counter() - start) * 1000
        spoke = (timing.speech_seconds - speech_before) * 1000
        waited = "?" if waited > 600000 else waited  # a key made up by a test has no time on it
        timing.log(f"key {event.GetKeyCode()} waited {waited} ms, took {took:.1f} ms "
                   f"(speech {spoke:.1f} ms), {self.where()}")

    def _on_key(self, event):
        key = event.GetKeyCode()
        mods = event.GetModifiers()
        if mods == wx.MOD_ALT and key in (wx.WXK_LEFT, wx.WXK_RIGHT, wx.WXK_NUMPAD_LEFT, wx.WXK_NUMPAD_RIGHT):
            step = -1 if key in (wx.WXK_LEFT, wx.WXK_NUMPAD_LEFT) else 1
            self.acting_on(lambda: self.next_feed(step))
            return
        if key == wx.WXK_TAB and mods in (wx.MOD_NONE, wx.MOD_SHIFT):
            step = -1 if mods == wx.MOD_SHIFT else 1
            self.acting_on(lambda: self.next_feed(step))
            return
        if mods & (wx.MOD_ALT | wx.MOD_META):
            event.Skip()
            return
        ctrl = mods == wx.MOD_CONTROL
        key = NUMPAD_NAV.get(key, key)  # keypad arrows (Num Lock off) work like the others
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and mods == wx.MOD_CONTROL | wx.MOD_SHIFT:
            self.acting_on(self.open_link)
            return
        if key == wx.WXK_WINDOWS_MENU or (key == wx.WXK_F10 and mods == wx.MOD_SHIFT):
            self.context_menu()
            return

        if key in (wx.WXK_UP, wx.WXK_DOWN) and mods == wx.MOD_CONTROL | wx.MOD_SHIFT:
            self.acting_on(lambda: self.move_feed(-1 if key == wx.WXK_UP else 1))
            return

        if key in NAV_KEYS and (mods == wx.MOD_NONE or (ctrl and key in (wx.WXK_HOME, wx.WXK_END))):
            self.navigate(event, key)
            return

        special = {
            wx.WXK_RETURN: self.play, wx.WXK_NUMPAD_ENTER: self.play,
            wx.WXK_DELETE: self.delete_post, wx.WXK_ESCAPE: self.close_thread,
            wx.WXK_BACK: self.close_thread,
            wx.WXK_SPACE: self.player.toggle_pause,
        }
        if key in special and mods == wx.MOD_NONE:
            self.acting_on(special[key])
            self.update_view()
            return
        if mods not in (wx.MOD_NONE, wx.MOD_SHIFT):
            event.Skip()
            return
        uc = event.GetUnicodeKey()
        if uc == wx.WXK_NONE:
            event.Skip()
            return
        ch = chr(uc).lower()
        if ch in "1234567" and mods == wx.MOD_NONE:
            self.acting_on(lambda: self.open_feed(self.feed_order()[int(ch) - 1]))
        elif ch == '8' and mods == wx.MOD_NONE:
            self.acting_on(self.hashtag_menu)
        elif ch == '9' and mods == wx.MOD_NONE:
            self.acting_on(self.scheduled_posts)
        else:
            action = {
                'h': self.show_help, 'v': self.view_post, 'i': self.show_profile, 't': self.open_thread,
                'u': lambda: self.person_posts(typing=mods == wx.MOD_SHIFT),
                'g': self.refresh, 'n': self.new_post, 'r': self.reply, 'd': self.direct_message,
                'q': self.quote, 'p': self.create_poll, 'o': self.vote, 'f': self.toggle_favourite,
                'b': self.toggle_boost, 'k': self.toggle_bookmark, 'l': self.follow_menu,
                'x': self.toggle_boosts_from, 'a': self.hashtag_actions, 'e': self.edit_post,
                'w': lambda: say(self.where() + "."), 'c': self.say_current,
                's': self.player.stop, 'm': self.player.status,
                '[': lambda: self.player.seek(-10), ']': lambda: self.player.seek(10),
                '-': lambda: self.player.volume(-0.1), '=': lambda: self.player.volume(0.1),
            }.get(ch)
            if not action:
                event.Skip()
                return
            self.acting_on(action)
        self.update_view()

    # --- Moving around ---

    def navigate(self, event, key):
        announcer.drop()  # you've moved on; the list reads the new post
        self._navigate(event, key)

    def _navigate(self, event, key):
        """Arrows, Page Up and Down, Home and End move in the list as they do
        in any list (the screen reader reads the post). Only at the ends does
        MastMuffin step in: past the oldest post it loads older ones."""
        if not self.timeline:
            say("No posts.")
            return
        d, last = self.panel.list.GetSelection(), len(self.timeline) - 1
        up = key in (wx.WXK_UP, wx.WXK_PAGEUP)
        down = key in (wx.WXK_DOWN, wx.WXK_PAGEDOWN)
        if not ((up and d <= 0) or (down and d >= last)):
            event.Skip()  # the list moves
            return
        at_oldest_end = down != self.flipped()  # oldest posts are at the bottom unless flipped
        if self.thread_stack and not self.person_open():
            say("End of thread." if down else "Top.")
        elif at_oldest_end:
            self.load_older()
        else:
            say("Bottom." if down else "Top.")

    def load_older(self):
        """Fetch older posts in the background, so the window keeps working
        (and a held key doesn't ask over and over) while the server answers."""
        if getattr(self, 'loading_older', False):
            return
        self.loading_older = True
        say("Loading older posts...")
        timeline, feed = self.timeline, self.feed_name
        last_id = timeline[-1].get('id')
        session = self.session
        person = self.person_open()

        def worker():
            try:
                if person:
                    older, error = core.fetch_person_posts(self.mastodon, person['id'], last_id), None
                else:
                    older, error = core.fetch_older(self.mastodon, self.db, feed, last_id, self.my_id), None
            except Exception:
                older, error = [], "Connection error."
            try:
                wx.CallAfter(self.older_loaded, session, timeline, older, error)
            except Exception:
                pass  # the app is closing
        threading.Thread(target=worker, daemon=True).start()

    def older_loaded(self, session, timeline, older, error):
        if not self:
            return
        self.loading_older = False
        # Only if you're still in the same feed it was loaded for.
        if session != self.session or timeline is not self.timeline:
            return
        if error:
            say(error)
            return
        # Don't repeat a post that's already in the list.
        have = {str(p.get('id')) for p in self.timeline}
        older = [p for p in older if str(p.get('id')) not in have]
        if not older:
            say("No more posts available.")
            return
        at_end = self.row == len(self.timeline) - 1
        self.timeline.extend(older)
        if at_end:
            self.row += 1  # on to the first of the older posts, which the list reads
            self.update_view(read=True)
        else:
            self.update_view()
            say(f"{core.plural(len(older), 'older post')} loaded.")

    def open_feed(self, new_feed):
        # Remember where you were in Home (or in the feed under an open
        # thread), so coming back lands on the same post.
        leaving = self.thread_stack[0] if self.thread_stack else {
            'feed': self.feed_name, 'timeline': self.timeline, 'row': self.row}
        if leaving['feed'] == "Home" and leaving['timeline']:
            row = min(leaving['row'], len(leaving['timeline']) - 1)
            self.home_spot = (leaving['timeline'][row].get('id'), len(leaving['timeline']),
                              leaving['timeline'][0].get('id'))
        self.thread_stack.clear()
        self.feed_name = new_feed
        self.row = 0
        self.timeline = self.db.get_cached_posts(new_feed)
        refresh_failed = False
        newer = 0
        if new_feed == "Home" and self.home_spot:
            spot_id, loaded, top_id = self.home_spot
            self.timeline = self.db.get_cached_posts("Home", limit=loaded + 200)
            ids = [str(item.get('id')) for item in self.timeline]
            if str(spot_id) in ids:
                self.row = ids.index(str(spot_id))
            if str(top_id) in ids:
                newer = ids.index(str(top_id))
        # Home is kept up to date live; the others are fetched fresh.
        if new_feed != "Home" or not self.timeline:
            say(f"Loading {new_feed}...")
            try:
                with busy():
                    self.timeline = core.fetch_feed(self.mastodon, self.db, new_feed, self.my_id)
            except Exception:
                refresh_failed = True
        self.row = min(self.row, max(0, len(self.timeline) - 1))
        # The list reads the post you land on; what's said here comes after it.
        self.update_view(read=True)
        if newer:
            say(f"{new_feed} loaded. {core.plural(newer, 'newer post')} "
                f"{'below' if self.flipped() else 'above'}.", interrupt=False)
        else:
            say(f"{new_feed} loaded.", interrupt=False)
        if refresh_failed:
            say("Could not refresh. Showing saved posts.", interrupt=False)

    def refresh(self):
        person = self.person_open()
        if person:
            say("Refreshing...")
            try:
                with busy():
                    self.timeline = core.fetch_person_posts(self.mastodon, person['id'])
            except Exception:
                say("Could not load their posts.")
                return
            self.row = 0
            self.update_view(read=True)
            return
        if self.thread_stack:
            say("Refreshing thread...")
            try:
                with busy():
                    self.timeline, self.row = core.refetch_thread(
                        self.mastodon, self.thread_stack[-1]['post'], self.current())
                self.update_view()
                say(f"Done. {core.plural(len(self.timeline), 'post')} in the thread.", interrupt=False)
            except Exception:
                say("Could not load the thread.")
            return
        say(f"Refreshing {self.feed_name}...")
        try:
            with busy():
                self.timeline = core.fetch_feed(self.mastodon, self.db, self.feed_name, self.my_id)
        except Exception:
            say("Could not refresh.")
            return
        self.row = 0  # the newest post
        self.update_view(read=True)

    # --- Threads ---

    def open_thread(self):
        item = self.current()
        post = get_target(item) if item else {}
        if 'content' not in post:
            say("This item has no thread.")
            return
        say("Loading thread...")
        try:
            with busy():
                thread, position = core.fetch_thread(self.mastodon, post)
        except Exception:
            say("Could not load the thread.")
            return
        self.thread_stack.append({'feed': self.feed_name, 'timeline': self.timeline,
                                  'row': self.row, 'post': post})
        self.feed_name = "Thread"
        self.timeline, self.row = thread, position
        self.update_view(read=True)
        say(f"Thread, {core.plural(len(thread), 'post')}. This is post {position + 1}.", interrupt=False)

    def close_thread(self):
        if not self.thread_stack:
            say("Nothing to close. Alt+F4 quits MastMuffin.")
            return
        closing = self.person_open()
        saved = self.thread_stack.pop()
        self.feed_name, self.timeline, self.row = saved['feed'], saved['timeline'], saved['row']
        if not self.thread_stack:
            self.merge_new()  # pick up what arrived while the thread was open
        self.update_view(read=True)
        closed = f"Closed posts by {get_display_name(closing)}" if closing else "Closed thread"
        say(f"{closed}. {self.feed_name}.", interrupt=False)

    # --- One person's posts ---

    def person_open(self):
        """The account whose posts are on screen (opened with U), or None."""
        top = self.thread_stack[-1] if self.thread_stack else None
        return top.get('person') if top else None

    def person_posts(self, typing=False):
        """U: the posts of whoever you pick from the people in the post, or
        whose name you type. Shift+U starts in the box to type in."""
        item = self.current()
        people = core.get_people_in_post(item, None) if item else []
        dlg = PersonDialog(self, people, self.mastodon, typing)
        ok = dlg.ShowModal() == wx.ID_OK
        person, handle = dlg.person(), dlg.handle()
        dlg.Destroy()
        if not ok:
            return
        if not person:
            say(f"Looking up @{handle}...")
            try:
                with busy():
                    person = find_account(self.mastodon, handle)
            except Exception:
                say(f"Could not look up @{handle}.")
                return
            if not person:
                say(f"No one found for @{handle}.")
                return
        self.open_person(person)

    def open_person(self, person):
        name = get_display_name(person)
        say(f"Loading posts by {name}...")
        try:
            with busy():
                posts = core.fetch_person_posts(self.mastodon, person['id'])
        except Exception:
            say(f"Could not load posts by {name}.")
            return
        if not posts:
            say(f"{name} has no posts you can see.")
            return
        self.thread_stack.append({'feed': self.feed_name, 'timeline': self.timeline,
                                  'row': self.row, 'person': person})
        self.feed_name = f"Posts by {name}"
        self.timeline, self.row = posts, 0
        self.update_view(read=True)
        say(f"Posts by {name}. Escape goes back.", interrupt=False)

    # --- Reading ---

    def show_help(self):
        self.view("MastMuffin help", HELP_TEXT)

    def view_post(self):
        item = self.current()
        if not item:
            say("No post to view.")
            return
        text = core.post_view_text(item)
        post_id = str(get_target(item).get('id'))
        if post_id in self.picture_descriptions:
            text += "\n\n" + self.picture_text(post_id)
        self.view("Post", text)

    def show_profile(self):
        item = self.current()
        account = core.get_profile_account(item) if item else None
        if not account or not account.get('id'):
            say("No profile for this item.")
            return
        say("Loading profile...")
        rel, offline = None, False
        try:
            with busy():
                account = self.mastodon.account(account['id'])
                rels = self.mastodon.account_relationships([account['id']])
            rel = rels[0] if rels else None
        except Exception:
            offline = True
        is_me = self.my_id is not None and str(account.get('id')) == str(self.my_id)
        self.view(f"Profile of {get_display_name(account)}",
                  core.profile_text(account, rel, is_me, offline))

    # --- Links and the context menu ---

    def open_link(self):
        item = self.current()
        links = core.get_links(item) if item else []
        if not links:
            say("No links in this post.")
            return
        if len(links) == 1:
            url = links[0][1]
        else:
            url = self.choose([(u, t if t == u else f"{t}: {u}") for t, u in links], "Open which link?")
            if url is None:
                return
        say(f"Opening {urlparse(url).netloc or url}.")
        webbrowser.open(url)

    def context_menu(self):
        """Everything you can do with the post you're on, with its key."""
        item = self.current()
        post = get_target(item) if item else {}
        has_post = 'content' in post
        entries = []

        def add(label, key, action, enabled=True):
            if enabled:
                entries.append((f"{label}\t{key}", action))

        def separator():
            if entries and entries[-1] is not None:
                entries.append(None)

        add("Reply", "R", self.reply, has_post)
        add("Direct message", "D", self.direct_message, bool(item))
        add("Quote", "Q", self.quote, has_post)
        add("Remove favourite" if post.get('favourited') else "Favourite", "F", self.toggle_favourite, has_post)
        add("Remove boost" if post.get('reblogged') else "Boost", "B", self.toggle_boost, has_post)
        add("Remove bookmark" if post.get('bookmarked') else "Bookmark", "K", self.toggle_bookmark, has_post)
        separator()
        add("Open link", "Ctrl+Shift+Enter", self.open_link, bool(item and core.get_links(item)))
        add("Play audio or video", "Enter", self.play,
            bool(item and (core.get_sound(item)[0] or core.get_youtube_url(item) or core.get_suno_url(item))))
        add("Describe picture", "Enter", self.describe_pictures,
            bool(item and core.undescribed_pictures(item)))
        pictures = core.get_pictures(item) if item else []
        sound = bool(item and (core.get_sound(item)[0] or core.get_youtube_url(item)))
        add("Download " + " or ".join((["picture" if len(pictures) == 1 else "pictures"] if pictures else [])
                                      + ([core.get_sound(item)[1] or "audio"] if sound else [])),
            "Ctrl+D", self.download, bool(pictures or sound))
        add("Translate", "Ctrl+T", self.translate, has_post)
        add("Vote or see poll results", "O", self.vote, bool(post.get('poll')))
        add("View whole post", "V", self.view_post, bool(item))
        add("Open thread", "T", self.open_thread, has_post)
        add("Profile", "I", self.show_profile, bool(item))
        add("Posts by...", "U", self.person_posts, bool(item))
        add("Posts by someone else...", "Shift+U", lambda: self.person_posts(typing=True))
        separator()
        add("Follow or unfollow", "L", self.follow_menu, bool(item))
        add("Hide or show boosts from", "X", self.toggle_boosts_from, bool(item))
        add("Hashtags in this post", "A", self.hashtag_actions, bool(item and core.tags_in_post(item)))
        separator()
        add("Edit post", "E", self.edit_post, self.is_mine(post))
        add("Delete post", "Delete", self.delete_post, self.is_mine(post))
        separator()
        add("New post", "N", self.new_post)
        add("New poll", "P", self.create_poll)
        add("Refresh", "G", self.refresh)
        add("Show newest posts at the top" if self.newest_at_bottom() else "Show newest posts at the bottom",
            "Ctrl+R", self.toggle_order)
        if self.thread_stack:
            add("Close posts by " + get_display_name(self.person_open()) if self.person_open()
                else "Close thread", "Escape", self.close_thread)
        if entries and entries[-1] is None:
            entries.pop()

        menu = wx.Menu()
        actions = {}
        for entry in entries:
            if entry is None:
                menu.AppendSeparator()
            else:
                actions[menu.Append(wx.ID_ANY, entry[0]).GetId()] = entry[1]
        chosen = self.panel.GetPopupMenuSelectionFromUser(menu)
        menu.Destroy()
        if chosen in actions:
            self.acting_on(actions[chosen])
            self.update_view()

    # --- Audio ---

    def play(self):
        item = self.current()
        if not item:
            say("No post selected.")
            return
        audio_url, what = core.get_sound(item)
        if audio_url:
            self.player.loading += 1
            self.player.source = ('audio', audio_url, audio_file_name(item, audio_url))
            say(f"Loading {what}...")
            self.player.play(audio_url, what, f"Playing {what}.")
            return
        youtube_url = core.get_youtube_url(item)
        if youtube_url:
            self.player.play_youtube(youtube_url)
        elif core.get_suno_url(item):
            self.player.play_suno(core.get_suno_url(item))
        elif core.undescribed_pictures(item):
            self.describe_pictures()
        else:
            say("No audio, video, YouTube link, Suno song or undescribed picture found.")

    # --- Describing pictures ---

    def describe_pictures(self):
        """Enter on a post whose pictures have no description: Gemini, in
        Chrome on this computer, describes them, shown in the viewer.
        Pressed again, the description opens straight away."""
        item = self.current()
        pictures = core.undescribed_pictures(item) if item else []
        if not pictures:
            say("No pictures without descriptions in this post.")
            return
        post_id = str(get_target(item).get('id'))
        if post_id in self.picture_descriptions:
            self.view("Picture description", self.picture_text(post_id))
            return
        if self.describing:
            percent = self.describer.progress
            say("Still describing a picture. Wait a moment, then try again." if percent is None
                else f"Still downloading Gemini, {percent} percent done.")
            return
        what = "the picture" if len(pictures) == 1 else f"the {len(pictures)} pictures"
        say(f"Describing {what}." + ("" if self.describer.ready else " The first one takes about half a minute."))
        self.start_describing(self.session, post_id, pictures)

    def start_describing(self, session, post_id, pictures, download=False):
        self.describing = True

        def progress(percent):
            if percent % 10 == 0 and percent < 100:
                say(f"Gemini download, {percent} percent.", interrupt=False)

        def worker():
            try:
                if download:
                    self.describer.download(progress)
                    say("Gemini is downloaded. Describing the picture you asked about.", interrupt=False)
                descriptions = []
                for picture in pictures:
                    data, mime = download_picture(picture)
                    descriptions.append(self.describer.describe(data, mime) or "No description came back.")
            except describe.Stopped:
                return
            except describe.DownloadNeeded:
                self.describing = False  # before the offer looks at it
                wx.CallAfter(self.offer_gemini, session, post_id, pictures)
                return
            except describe.NotAvailable as e:
                say(str(e))
                return
            except Exception as e:
                timing.error(f"Describing a picture failed: {type(e).__name__}: {e}")
                say("Could not finish downloading Gemini. Press Enter on the picture to try again."
                    if download and not self.describer.ready else
                    "Could not describe the picture. Try again in a moment.")
                return
            finally:
                self.describing = False
            wx.CallAfter(self._described, session, post_id, descriptions)
        threading.Thread(target=worker, daemon=True).start()

    def offer_gemini(self, session, post_id, pictures):
        """Gemini isn't on this computer (any more): ask before fetching
        something this big."""
        if not self or self.describing:
            return
        if self.confirm("Describing pictures needs Gemini, the AI that runs in Google Chrome on this computer, "
                        "and it isn't here. Download it now? It's about 4 gigabytes, and you can keep "
                        "reading while it downloads. Quitting MastMuffin stops the download.", default=True):
            say("Downloading Gemini. Press Enter on a picture to hear how far it's got.")
            self.start_describing(session, post_id, pictures, download=True)

    def _described(self, session, post_id, descriptions):
        self.picture_descriptions[post_id] = descriptions
        if len(self.picture_descriptions) > 100:
            self.picture_descriptions.pop(next(iter(self.picture_descriptions)))
        current = self.current()
        if (session == self.session and current and str(get_target(current).get('id')) == post_id
                and self.IsActive()):
            self.view("Picture description", self.picture_text(post_id))
        else:
            say("The picture description is ready. Go back to the post and press Enter to read it.")

    def picture_text(self, post_id):
        descriptions = self.picture_descriptions[post_id]
        head = "Described by Gemini, in Chrome on this computer. It can be wrong."
        if len(descriptions) == 1:
            return f"{head}\n\n{descriptions[0]}"
        return head + "".join(f"\n\nPicture {i}:\n{text}" for i, text in enumerate(descriptions, 1))

    # --- Translating ---

    def translate(self):
        """Control+T: say the post in English. Pressed again on the same
        post, the translation opens in the viewer to read at your own pace."""
        item = self.current()
        post = get_target(item) if item else {}
        if 'content' not in post:
            say("No post to translate.")
            return
        post_id = str(post.get('id'))
        if post_id in self.translations:
            translated, language = self.translations[post_id]
            author = get_display_name(post.get('account'))
            self.view(f"Translated from {language}", f"{author}, translated from {language}:\n\n{translated}")
            return
        say("Translating...")
        session = self.session

        def worker():
            try:
                if self.server_translates is None:
                    self.server_translates = core.server_translates(self.mastodon)
                translated, language = core.translate_post(self.mastodon, item, self.server_translates)
            except Exception as e:
                timing.error(f"Translating failed: {type(e).__name__}: {e}")
                say("Could not translate it. The translation services aren't answering; "
                    "try again in a while.")
                return
            if translated is None:
                say(f"It's already in {language}.")
                return
            wx.CallAfter(self._translated, session, post_id, translated, language)
        threading.Thread(target=worker, daemon=True).start()

    def _translated(self, session, post_id, translated, language):
        self.translations[post_id] = (translated, language)
        if len(self.translations) > 200:
            self.translations.pop(next(iter(self.translations)))
        current = self.current()
        if session != self.session or not current or str(get_target(current).get('id')) != post_id:
            say(f"Translated from {language}. Go back to the post and press Control+T to read it.")
            return
        say(f"Translated from {language}: " + " ".join(translated.split()))

    # --- Downloading audio ---

    def download(self):
        """Control+D: save the post's picture or its audio. If there's more
        than one thing to save, a list asks which."""
        item = self.current()
        pictures = core.get_pictures(item) if item else []
        if not pictures:
            self.download_audio()
            return
        choices = []
        for i, picture in enumerate(pictures, 1):
            description = " ".join((picture.get('description') or "").split()) or "no description"
            if len(description) > 150:
                description = description[:150].rsplit(" ", 1)[0] + "..."
            choices.append((i, (f"Picture {i}: " if len(pictures) > 1 else "Picture: ") + description))
        if len(pictures) > 1:
            choices.append(('all', f"All {len(pictures)} pictures"))
        if core.get_sound(item)[0]:
            choices.append(('audio', core.get_sound(item)[1].capitalize()))
        elif core.get_youtube_url(item):
            choices.append(('audio', "YouTube link's sound"))
        elif self.player.source and self.player.source[0] != 'suno' and self.player.is_playing():
            choices.append(('audio', "What's playing"))
        which = choices[0][0] if len(choices) == 1 else self.choose(choices, "Download what?")
        if which is None:
            return
        if which == 'audio':
            self.download_audio()
        elif which == 'all':
            self.download_all_pictures(item, pictures)
        else:
            picture = pictures[which - 1]
            path = self.ask_save_path(picture_file_name(item, picture, which if len(pictures) > 1 else None),
                                      "picture")
            if path:
                self.start_download(lambda: download_file(picture_url(picture), path), path)

    def download_all_pictures(self, item, pictures):
        """Save every picture in the post to a folder you choose. Files
        already there are never replaced."""
        dlg = wx.DirDialog(self, f"Folder to save the {len(pictures)} pictures in", self.download_folder())
        folder = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        dlg.Destroy()
        if not folder:
            return
        mastauth.update_setting(self.settings, 'download_folder', folder)
        say(f"Downloading {len(pictures)} pictures...")

        def worker():
            saved, error = 0, None
            for i, picture in enumerate(pictures, 1):
                try:
                    download_file(picture_url(picture),
                                  unused_path(os.path.join(folder, picture_file_name(item, picture, i))))
                    saved += 1
                except Exception as e:
                    error = e
            where = os.path.basename(folder) or folder
            if error:
                say(f"Saved {saved} of {len(pictures)} pictures in {where}. {error}")
            else:
                say(f"Saved {saved} pictures in {where}.")
        threading.Thread(target=worker, daemon=True).start()

    def download_audio(self):
        """Save the post's audio or video, or its YouTube link's sound, to a file you
        name. With no audio in the post, what's playing."""
        item = self.current()
        audio_url = core.get_sound(item)[0] if item else None
        youtube_url = None if audio_url or not item else core.get_youtube_url(item)
        if audio_url:
            source = ('audio', audio_url, audio_file_name(item, audio_url))
        elif youtube_url:
            source = ('youtube', youtube_url, None)
        elif (item and core.get_suno_url(item)) or (
                self.player.source and self.player.source[0] == 'suno' and self.player.is_playing()):
            say("Suno songs can't be downloaded.")
            return
        elif self.player.source and self.player.is_playing():
            source = self.player.source
            say("Downloading what's playing.")
        else:
            say("No picture, audio, video or YouTube link to download.")
            return
        kind, url, name = source
        if kind == 'audio':
            is_video = (mimetypes.guess_type(name)[0] or "").startswith("video/")
            path = self.ask_save_path(name, "video" if is_video else "audio")
            if path:
                self.start_download(lambda: download_file(url, path), path)
            return

        # YouTube: find the title first, to name the file after it.
        say("Getting the video's title...")

        def worker():
            try:
                import yt_dlp
                with yt_dlp.YoutubeDL(youtube_options()) as ydl:
                    info = ydl.extract_info(url, download=False)
            except Exception:
                say("Could not find the video.")
                return
            title = info.get('title') or "YouTube audio"
            wx.CallAfter(self.acting_on, lambda: self._save_youtube(url, info, title))
        threading.Thread(target=worker, daemon=True).start()

    def _save_youtube(self, url, info, title):
        path = self.ask_save_path(safe_file_name(title) + "." + (info.get('ext') or "m4a"))
        if path:
            self.start_download(lambda: download_youtube(url, path), path)

    def download_folder(self):
        """The folder you saved to last, or your Downloads folder."""
        folder = self.settings.get('download_folder')
        if not folder or not os.path.isdir(folder):
            folder = os.path.join(os.path.expanduser("~"), "Downloads")
        return folder

    def ask_save_path(self, name, what="audio"):
        """The standard Save box, starting in the folder you saved to last
        (your Downloads folder the first time). None if cancelled."""
        folder = self.download_folder()
        ext = os.path.splitext(name)[1] or ".mp3"
        if what != "audio":  # two posts by one person on one day would get the same name
            name = os.path.basename(unused_path(os.path.join(folder, name)))
        dlg = wx.FileDialog(self, f"Save {what} as", folder, name,
                            f"{what.capitalize()} (*{ext})|*{ext}|All files|*.*",
                            wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
        path = dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None
        dlg.Destroy()
        if path:
            mastauth.update_setting(self.settings, 'download_folder', os.path.dirname(path))
        return path

    def start_download(self, download, path):
        """Download in the background, so you can keep reading, and say when
        it's done."""
        name = os.path.basename(path)
        say(f"Downloading {name}...")

        def worker():
            try:
                download()
            except Exception as e:
                say(f"Could not download {name}. {e}")
                return
            say(f"Saved {name}.")
        threading.Thread(target=worker, daemon=True).start()

    # --- Favourite, boost, bookmark ---

    def _toggle(self, flag, on, off, on_msg, off_msg, what):
        item = self.current()
        post = get_target(item) if item else {}
        if 'content' not in post:
            say(f"Nothing to {what}.")
            return
        try:
            with busy():
                if post.get(flag):
                    off(post['id'])
                    post[flag] = False
                    say(off_msg)
                else:
                    on(post['id'])
                    post[flag] = True
                    say(on_msg)
        except Exception:
            say(f"Could not change the {what}.")

    def toggle_favourite(self):
        m = self.mastodon
        self._toggle('favourited', m.status_favourite, m.status_unfavourite,
                     "Favourited.", "Favourite removed.", "favourite")

    def toggle_boost(self):
        m = self.mastodon
        self._toggle('reblogged', m.status_reblog, m.status_unreblog, "Boosted.", "Boost removed.", "boost")

    def toggle_bookmark(self):
        m = self.mastodon
        self._toggle('bookmarked', m.status_bookmark, m.status_unbookmark,
                     "Bookmarked.", "Bookmark removed.", "bookmark")

    # --- Posting ---

    def posted(self, new_post, feed="Sent"):
        if new_post:
            self.db.save_posts(feed, new_post)
            if self.feed_name == feed:
                self.merge_new()

    def new_post(self):
        answer = self.ask_post("New post", self.default_visibility)
        if not answer:
            return
        text, media, visibility, when = answer
        new_post = self.send_post(text, media, visibility=visibility, scheduled_at=when)
        if new_post and not self.was_scheduled(new_post):
            self.posted(new_post, self.feed_for(visibility))
            say("Published" + self.sent_to(visibility) + ".")

    def reply(self):
        item = self.current()
        post = get_target(item) if item else {}
        if 'content' not in post:
            say("Nothing to reply to.")
            return
        people = core.get_reply_participants(post, self.my_id)
        names = [p.get('username') or p['acct'] for p in people]
        answer = self.ask_post_to(f"Reply to {list_names(names) or 'yourself'}", people,
                                  visibility=self.reply_visibility(post))
        if not answer:
            return
        text, media, people, visibility, when = answer
        handles = " ".join(get_clean_handle(p) for p in people)
        new_post = self.send_post(f"{handles} {text}".strip(), media, in_reply_to_id=post['id'],
                                  visibility=visibility, scheduled_at=when)
        if not new_post or self.was_scheduled(new_post):
            return
        self.posted(new_post, self.feed_for(visibility))
        say("Reply sent" + self.sent_to(visibility) + ".")
        if self.thread_stack:
            self.refresh_thread(item)

    def direct_message(self):
        item = self.current()
        if not item:
            say("No one to message.")
            return
        post = get_target(item)
        author = post.get('account') or item.get('account')
        if author and self.my_id is not None and str(author.get('id')) == str(self.my_id):
            recipients = core.get_reply_participants(post, self.my_id)
        else:
            recipients = [author] if author else []
        if not recipients:
            say("No one to message.")
            return
        names = [p.get('username') or p['acct'] for p in recipients]
        answer = self.ask_post_to(f"Direct message to {list_names(names)}", recipients, required=True)
        if not answer:
            return
        text, media, recipients, _, when = answer
        handles = " ".join(get_clean_handle(p) for p in recipients)
        reply_id = post['id'] if 'content' in post else None
        new_post = self.send_post(f"{handles} {text}".strip(), media, in_reply_to_id=reply_id,
                                  visibility="direct", scheduled_at=when)
        if not new_post or self.was_scheduled(new_post):
            return
        self.posted(new_post, "Direct Messages")
        say("Direct message sent.")
        if self.thread_stack:
            self.refresh_thread(item)

    def quote(self):
        item = self.current()
        post = get_target(item) if item else {}
        name = get_display_name(post.get('account'))
        permission = (post.get('quote_approval') or {}).get('current_user')
        if 'content' not in post:
            say("Nothing to quote.")
            return
        if post.get('visibility') in ('direct', 'private'):
            say("Direct and followers-only posts can't be quoted.")
            return
        if permission == 'denied':
            say(f"{name} doesn't allow quotes of this post.")
            return
        needs_approval = permission == 'manual'
        answer = self.ask_post(f"Quote {name}" + (", who must approve it" if needs_approval else ""),
                               self.default_visibility)
        if not answer:
            return
        text, media, visibility, when = answer
        new_post = self.send_post(text, media, quoted_status_id=post['id'], visibility=visibility,
                                  scheduled_at=when)
        if not new_post or self.was_scheduled(new_post):
            return
        self.posted(new_post, self.feed_for(visibility))
        say(f"Quote published. It shows the post once {name} approves." if needs_approval
            else "Quote published.")

    def edit_post(self):
        item = self.current()
        post = get_target(item) if item else {}
        if not self.is_mine(post):
            say("You can only edit your own posts.")
            return
        if post.get('poll'):
            say("Posts with polls can't be edited here, because it could remove the poll.")
            return
        try:
            with busy():
                source = self.mastodon.status_source(post['id'])
        except Exception:
            say("Could not get the post's text.")
            return
        old_text = source.get('text') or ""
        new_text = self.ask_text("Edit post", default=old_text)
        if not new_text:
            say("Edit cancelled.")
            return
        if new_text == old_text.strip():
            say("No changes.")
            return
        try:
            media_ids = [m['id'] for m in post.get('media_attachments') or []]
            with busy():
                updated = self.mastodon.status_update(
                    post['id'], new_text, spoiler_text=source.get('spoiler_text') or None,
                    sensitive=post.get('sensitive'), media_ids=media_ids or None)
        except Exception as e:
            say(f"Could not edit the post. {e}")
            return
        # Change it in place, so boosts and notifications holding it show the new text.
        post.clear()
        post.update(updated)
        self.db.replace_post(updated)
        say("Post edited.")

    def delete_post(self):
        item = self.current()
        post = get_target(item) if item else {}
        if not self.is_mine(post):
            say("You can only delete your own posts.")
            return
        preview = core.get_post_text(post)
        preview = preview[:80] + ("..." if len(preview) > 80 else "")
        if not self.confirm(f"Delete your post: {preview}", default=False):
            say("Not deleted.")
            return
        deleted_id = str(post['id'])
        try:
            with busy():
                self.mastodon.status_delete(deleted_id)
        except Exception as e:
            say(f"Could not delete the post. {e}")
            return
        self.db.delete_post(deleted_id)

        def gone(entry):
            return str(get_target(entry).get('id')) == deleted_id
        for saved in self.thread_stack:
            saved['timeline'][:] = [p for p in saved['timeline'] if not gone(p)]
            saved['row'] = min(saved['row'], max(0, len(saved['timeline']) - 1))
        self.row = len([p for p in self.timeline[:self.row] if not gone(p)])
        self.timeline[:] = [p for p in self.timeline if not gone(p)]
        self.row = min(self.row, max(0, len(self.timeline) - 1))
        self.update_view(read=True)
        say("Post deleted.", interrupt=False)

    # --- Polls ---

    def create_poll(self):
        with busy():
            max_options, max_length, min_time, max_time = core.poll_limits(self.mastodon)
        durations = [(s, label) for s, label in core.POLL_DURATIONS if min_time <= s <= max_time] \
            or core.POLL_DURATIONS
        dlg = PollDialog(self, max_options, max_length, durations)
        ok = dlg.ShowModal() == wx.ID_OK
        question, options, seconds, label, multiple = dlg.values()
        when = dlg.chosen_when
        dlg.Destroy()
        if not ok:
            say("Poll cancelled.")
            return
        try:
            with busy():
                new_post = self.mastodon.status_post(question, poll=self.mastodon.make_poll(
                    options, expires_in=int(seconds), multiple=multiple), scheduled_at=when)
        except Exception as e:
            say(f"Could not publish the poll. {e}")
            return
        if core.is_scheduled(new_post):
            say(f"Poll scheduled for {core.describe_when(new_post['scheduled_at'])}. It runs for {label} from then.")
            return
        self.posted(new_post)
        say(f"Poll published. It ends in {label}.")

    def vote(self):
        item = self.current()
        post = get_target(item) if item else {}
        poll = post.get('poll')
        if not poll:
            say("This post has no poll.")
            return
        try:
            with busy():
                poll = self.mastodon.poll(poll['id'])
            post['poll'] = poll
        except Exception:
            pass
        mine = self.is_mine(post)
        if poll.get('expired'):
            say("Poll ended. " + core.describe_poll_results(poll))
            return
        if poll.get('voted') or mine:
            say(("Your poll. " if mine else "You already voted. ") + core.describe_poll_results(poll))
            return
        options = [o.get('title') for o in poll.get('options') or []]
        if poll.get('multiple'):
            dlg = wx.MultiChoiceDialog(self, "Check the answers you want, then choose OK", APP_NAME, options)
            votes = sorted(dlg.GetSelections()) if dlg.ShowModal() == wx.ID_OK else None
            dlg.Destroy()
            if votes is not None and not votes:
                say("No answers chosen. Vote cancelled.")
                return
        else:
            choice = self.choose(list(enumerate(options)), "Vote for")
            votes = None if choice is None else [choice]
        if votes is None:
            say("Vote cancelled.")
            return
        try:
            with busy():
                poll = self.mastodon.poll_vote(poll['id'], votes)
            post['poll'] = poll
        except Exception as e:
            say(f"Could not vote. {e}")
            return
        say("Voted. " + core.describe_poll_results(poll))

    # --- People ---

    def _relationships(self, people):
        try:
            with busy():
                return {str(r['id']): r for r in self.mastodon.account_relationships([p['id'] for p in people])}
        except Exception:
            say("Could not check who you follow.")
            return None

    def follow_menu(self):
        """The people in the post, with whether you follow each, and a way
        to type anyone's handle instead."""
        item = self.current()
        people = core.get_people_in_post(item, self.my_id) if item else []
        if not people:
            self.follow_by_handle()
            return
        rels = self._relationships(people)
        if rels is None:
            return
        choices = [(str(p['id']), f"{person_label(p)}: {follow_status(rels.get(str(p['id'])))}")
                   for p in people]
        choices.append(("type", "Type a handle..."))
        key = self.choose(choices, "Follow or unfollow")
        if key is None:
            return
        if key == "type":
            self.follow_by_handle()
            return
        person = next(p for p in people if str(p['id']) == key)
        self.change_follow(person, rels.get(key) or {})

    def follow_by_handle(self):
        """Follow or unfollow anyone by typing their handle."""
        handle = self.ask_text("Handle to follow or unfollow, such as @name@server").strip().lstrip("@")
        handle = handle.split()[0] if handle else ""
        if not handle:
            return
        say(f"Looking up @{handle}...")
        try:
            with busy():
                person = find_account(self.mastodon, handle)
                rels = self.mastodon.account_relationships([person['id']]) if person else []
        except Exception:
            say(f"Could not look up @{handle}.")
            return
        if not person:
            say(f"No one found for @{handle}.")
            return
        if self.my_id is not None and str(person['id']) == str(self.my_id):
            say("That's you.")
            return
        rel = rels[0] if rels else {}
        status = follow_status(rel)
        question = (f"{person_label(person)}: {status}. "
                    + ("Unfollow them?" if rel.get('following') else
                       "Cancel the follow request?" if rel.get('requested') else "Follow them?"))
        if self.confirm(question, default=True):
            self.change_follow(person, rel)
        else:
            say("Nothing changed.")

    def change_follow(self, person, rel):
        """Follow someone you don't follow; unfollow (or cancel the request
        to) someone you do."""
        name = person.get('display_name') or person.get('username') or person.get('acct')
        try:
            with busy():
                if rel.get('following') or rel.get('requested'):
                    self.mastodon.account_unfollow(person['id'])
                    say(f"Unfollowed {name}." if rel.get('following') else
                        f"Cancelled the follow request to {name}.")
                else:
                    new_rel = self.mastodon.account_follow(person['id'])
                    if new_rel.get('requested') and not new_rel.get('following'):
                        say(f"Follow request sent to {name}. They approve followers by hand.")
                    else:
                        say(f"Now following {name}.")
        except Exception:
            say("Could not change following.")

    def toggle_boosts_from(self):
        """Hide or show someone's boosts in Home. Only for people you follow."""
        item = self.current()
        people = core.get_people_in_post(item, self.my_id) if item else []
        if not people:
            say("No one in this post.")
            return
        rels = self._relationships(people)
        if rels is None:
            return
        followed = [p for p in people if (rels.get(str(p['id'])) or {}).get('following')]
        if not followed:
            say("You don't follow anyone in this post. Boosts can only be hidden from people you follow.")
            return
        outer = item.get('status') or item
        booster = outer.get('account') if outer.get('reblog') else None
        if booster and any(str(p['id']) == str(booster.get('id')) for p in followed):
            person = booster
        elif len(followed) == 1:
            person = followed[0]
        else:
            choices = []
            for p in followed:
                shown = (rels.get(str(p['id'])) or {}).get('showing_reblogs') is not False
                choices.append((str(p['id']), f"{person_label(p)}: boosts {'shown' if shown else 'hidden'}"))
            key = self.choose(choices, "Hide or show boosts from")
            if key is None:
                return
            person = next(p for p in followed if str(p['id']) == key)

        name = get_display_name(person)
        rel = rels.get(str(person['id'])) or {}
        hide = rel.get('showing_reblogs') is not False
        try:
            # Following again only changes the settings. Keep the post
            # notification setting, or it's switched off.
            with busy():
                self.mastodon.account_follow(person['id'], reblogs=not hide, notify=bool(rel.get('notifying')))
        except Exception:
            say("Could not change the boost setting.")
            return
        if not hide:
            say(f"Boosts from {name} shown in Home again. Earlier ones come back when you refresh with G.")
            return
        say(f"Boosts from {name} hidden from Home.")
        hidden_id = str(person['id'])
        self.db.delete_boosts_by(hidden_id)

        def is_their_boost(entry):
            return bool(entry.get('reblog')) and str((entry.get('account') or {}).get('id')) == hidden_id
        if self.thread_stack:
            if self.thread_stack[0]['feed'] == "Home":
                saved = self.thread_stack[0]
                saved['timeline'][:] = [p for p in saved['timeline'] if not is_their_boost(p)]
                saved['row'] = min(saved['row'], max(0, len(saved['timeline']) - 1))
        elif self.feed_name == "Home":
            self._remove_from_view(is_their_boost)

    def _remove_from_view(self, drop):
        """Take posts out of the feed on screen, staying on the selected post
        or the next one left."""
        kept = [p for p in self.timeline if not drop(p)]
        if len(kept) == len(self.timeline):
            return
        selected_id = self.current().get('id') if self.current() else None
        ids = [p.get('id') for p in kept]
        if selected_id in ids:
            self.row = ids.index(selected_id)
        else:
            self.row = len([p for p in self.timeline[:self.row] if not drop(p)])
        self.timeline[:] = kept
        self.row = min(self.row, max(0, len(self.timeline) - 1))
        self.update_view(read=True)

    # --- Hashtags ---

    def hashtag_menu(self):
        try:
            with busy():
                followed = sorted((t['name'] for t in self.mastodon.followed_tags(limit=200)), key=str.lower)
        except Exception:
            followed = []
            say("Could not get the hashtags you follow.")
        choices = [("open:" + name, f"#{name}" + (", hidden" if name.lower() in core.HIDDEN_TAGS else ""))
                   for name in followed]
        choices.append(("type", "Open another hashtag by name"))
        for name in sorted(core.HIDDEN_TAGS):
            choices.append(("show:" + name, f"Hidden: #{name}. Enter shows its posts again"))
        key = self.choose(choices, "Hashtags you follow" if followed else "You don't follow any hashtags yet")
        if key is None:
            return
        if key.startswith("open:"):
            self.open_feed(core.tag_feed_name(key[5:]))
        elif key == "type":
            name = self.ask_text("Hashtag to open").replace(" ", "")
            if name.lstrip("#"):
                self.open_feed(core.tag_feed_name(name))
        else:
            name = key[5:]
            try:
                with busy():
                    core.show_tag(self.mastodon, name)
                say(f"Posts with #{name} are shown again. Earlier ones come back when you refresh with G.")
            except Exception:
                say("Could not change the hidden hashtags.")

    def hashtag_actions(self):
        item = self.current()
        names = core.tags_in_post(item) if item else []
        if not names:
            say("No hashtags in this post.")
            return
        following = {}
        with busy():
            for name in names:
                try:
                    following[name] = bool(self.mastodon.tag(name).get('following'))
                except Exception:
                    following[name] = None

        def state(name):
            parts = []
            if following[name] is not None:
                parts.append("following" if following[name] else "not following")
            if name.lower() in core.HIDDEN_TAGS:
                parts.append("hidden")
            return ", ".join(parts)

        if len(names) == 1:
            name = names[0]
        else:
            name = self.choose([(n, f"#{n}: {state(n)}" if state(n) else f"#{n}") for n in names],
                               "Hashtags in this post")
            if name is None:
                return
        hidden = name.lower() in core.HIDDEN_TAGS
        actions = [("open", f"Open #{name}")]
        if following[name] is not None:
            actions.append(("follow", f"Unfollow #{name}" if following[name]
                            else f"Follow #{name}: its posts come to Home"))
        actions.append(("hide", f"Show posts with #{name} again" if hidden else f"Hide posts with #{name}"))
        key = self.choose(actions, f"#{name}")
        if key is None:
            return
        if key == "open":
            self.open_feed(core.tag_feed_name(name))
            return
        try:
            with busy():
                if key == "follow":
                    if following[name]:
                        self.mastodon.tag_unfollow(name)
                        say(f"Unfollowed #{name}.")
                    else:
                        self.mastodon.tag_follow(name)
                        say(f"Following #{name}. Its posts come to Home, and 8 opens it on its own.")
                    return
                if hidden:
                    core.show_tag(self.mastodon, name)
                    say(f"Posts with #{name} are shown again. Earlier ones come back when you refresh with G.")
                    return
                core.hide_tag(self.mastodon, name)
        except Exception:
            say("Could not change the hashtag.")
            return
        say(f"Posts with #{name} hidden.")
        # Take the newly hidden posts out of what's on screen.
        for saved in self.thread_stack[:1]:
            saved['timeline'][:] = without_hidden(saved['feed'], saved['timeline'])
            saved['row'] = min(saved['row'], max(0, len(saved['timeline']) - 1))
        if not self.thread_stack:
            self._remove_from_view(lambda p: not without_hidden(self.feed_name, [p]))


def follow_status(rel):
    rel = rel or {}
    return ("following" if rel.get('following') else
            "follow requested" if rel.get('requested') else "not following")


def find_account(mastodon, handle):
    """The account for a handle such as name@server.social, or name on your
    own server, or None. Someone on another server your server hasn't seen
    yet is fetched from there."""
    handle = handle.strip().lstrip("@")
    own = urlparse(mastodon.api_base_url).netloc.lower()
    # Your own server lists its people without the @server part.
    if handle.lower().endswith("@" + own):
        handle = handle[:-(len(own) + 1)]
    try:
        return mastodon.account_lookup(handle)
    except Exception:
        pass  # not known here yet, or an older server: search for it
    for account in mastodon.account_search(handle, limit=5, resolve=True):
        if (account.get('acct') or '').lower() == handle.lower():
            return account
    return None


def get_client(force_login):
    """A client for the saved login, checked, or one from the login box.
    None if you cancel."""
    client = None if force_login else mastauth.saved_client()
    message = ""
    if client is not None:
        try:
            client.account_verify_credentials()
            return client
        except MastodonUnauthorizedError:
            message = "Your saved login no longer works."
            say(message)
        except (MastodonError, Exception):
            return client  # probably offline: the saved posts can still be read
    return run_login(None, message)


def main():
    if updater.finish_update(APP_NAME):
        return
    app = wx.App(False)
    os.makedirs(mastauth.CONFIG_DIR, exist_ok=True)
    client = get_client("--login" in sys.argv)
    if client is None:
        return
    db = core.DatabaseManager(os.path.join(mastauth.CONFIG_DIR, "mastodon_cache.db"))
    frame = MainFrame(client, db)
    frame.Show()
    frame.Raise()
    frame.panel.SetFocus()  # the screen reader says the feed and reads the post you're on
    frame.updates.started()
    app.MainLoop()


if __name__ == "__main__":
    main()
