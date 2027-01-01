"""
MastMuffin's Mastodon side: the saved-posts database, the live stream, the
feeds, and turning posts into the text that is spoken and shown. Nothing in
here touches the window, so it can be tested on its own.

Ported from the BTSpeak version (main.py); the logic is the same.
"""
import json
import re
import sqlite3
import threading
import time
import warnings
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning
from mastodon import StreamListener

# A post that is just a link makes BeautifulSoup print a warning.
warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

# When several things arrive at once, only the most important one sounds.
ALERT_PRIORITY = ['dm', 'mention', 'post']


# --- Database ---

class DatabaseManager:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        # The live stream and the catch-up poll write from their own threads.
        self.lock = threading.RLock()
        self.create_tables()

    def create_tables(self):
        with self.lock:
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS posts (
                    id TEXT,
                    feed TEXT,
                    created_at TIMESTAMP,
                    raw_json TEXT,
                    PRIMARY KEY (id, feed)
                )
            ''')
            self.conn.commit()

    def save_posts(self, feed_name, posts):
        if not isinstance(posts, list):
            posts = [posts]
        with self.lock:
            for item in posts:
                if feed_name == "Home" and is_direct(item):
                    continue
                # The item's OWN id: a boost or notification has its own id,
                # distinct from the post it is about, so two boosts of one
                # post don't collide on one row.
                if not item or 'id' not in item:
                    continue
                self.conn.execute('''
                    INSERT OR REPLACE INTO posts (id, feed, created_at, raw_json)
                    VALUES (?, ?, ?, ?)
                ''', (str(item['id']), feed_name, str(item.get('created_at')),
                      json.dumps(item, default=str)))
            self.conn.commit()

    def clear(self):
        """Forget all saved posts, for a different account."""
        with self.lock:
            self.conn.execute("DELETE FROM posts")
            self.conn.commit()

    def clear_feed(self, feed_name):
        """Forget one feed's saved posts."""
        with self.lock:
            self.conn.execute("DELETE FROM posts WHERE feed = ?", (feed_name,))
            self.conn.commit()

    def replace_post(self, post):
        """Store the edited version of a post wherever it's saved."""
        with self.lock:
            self.conn.execute("UPDATE posts SET raw_json = ? WHERE id = ?",
                              (json.dumps(post, default=str), str(post['id'])))
            self.conn.commit()

    def delete_post(self, post_id):
        """Remove a deleted post, and boosts and notifications of it."""
        post_id = str(post_id)
        with self.lock:
            self.conn.execute('''
                DELETE FROM posts WHERE id = ?
                  OR CAST(json_extract(raw_json, '$.reblog.id') AS TEXT) = ?
                  OR CAST(json_extract(raw_json, '$.status.id') AS TEXT) = ?
            ''', (post_id, post_id, post_id))
            self.conn.commit()

    def delete_boosts_by(self, account_id):
        """Remove the boosts an account made from the saved Home feed."""
        with self.lock:
            self.conn.execute('''
                DELETE FROM posts WHERE feed = 'Home'
                  AND json_extract(raw_json, '$.reblog') IS NOT NULL
                  AND CAST(json_extract(raw_json, '$.account.id') AS TEXT) = ?
            ''', (str(account_id),))
            self.conn.commit()

    def get_latest_id(self, feed_name):
        with self.lock:
            row = self.conn.execute(
                "SELECT id FROM posts WHERE feed = ? ORDER BY id DESC LIMIT 1", (feed_name,)).fetchone()
        return row[0] if row else None

    def count_newer(self, feed_name, post_id):
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM posts WHERE feed = ? AND id > ?",
                                     (feed_name, str(post_id))).fetchone()[0]

    def get_cached_posts(self, feed_name, limit=20, older_than_id=None):
        with self.lock:
            if older_than_id:
                rows = self.conn.execute('''
                    SELECT raw_json FROM posts WHERE feed = ? AND id < ?
                    ORDER BY id DESC LIMIT ?
                ''', (feed_name, str(older_than_id), limit)).fetchall()
            else:
                rows = self.conn.execute('''
                    SELECT raw_json FROM posts WHERE feed = ?
                    ORDER BY id DESC LIMIT ?
                ''', (feed_name, limit)).fetchall()
        return without_hidden(feed_name, [json.loads(r[0]) for r in rows])


# --- Live stream ---

class MastodonStreamer(StreamListener):
    """Saves what arrives and calls notify(feeds_changed, alerts) on the
    stream's own thread; the window hands that over to its own thread."""

    def __init__(self, db, notify, my_id=None):
        self.db = db
        self.notify = notify
        self.my_id = str(my_id) if my_id else None

    def _alerts_for(self, kind, status=None):
        # No sound for your own posts coming back from the server.
        account = (status or {}).get('account') or {}
        if self.my_id and str(account.get('id')) == self.my_id:
            return set()
        return {kind}

    def on_update(self, status):
        # Direct messages arrive here too; they're kept out of Home, and
        # their sound comes from the mention notification.
        if is_direct(status):
            return
        self.db.save_posts("Home", status)
        self.notify({"Home"}, self._alerts_for('post', status) if not is_hidden(status) else set())

    def on_conversation(self, conversation):
        last_status = conversation.get('last_status')
        if last_status:
            self.db.save_posts("Direct Messages", last_status)
            self.notify({"Direct Messages"}, set())

    def on_notification(self, notification):
        self.db.save_posts("Notifications", notification)
        feeds, alerts = {"Notifications"}, set()
        if notification.get('type') == 'mention':
            self.db.save_posts("Mentions", notification)
            feeds.add("Mentions")
            # A direct message to you also arrives as a mention.
            status = notification.get('status') or {}
            alerts = self._alerts_for('dm' if status.get('visibility') == 'direct' else 'mention', status)
        self.notify(feeds, alerts)

    def on_status_update(self, status):
        # Someone edited a post: show the new text wherever it's saved.
        self.db.replace_post(status)
        self.notify({"Home"}, set())

    def on_delete(self, status_id):
        self.db.delete_post(status_id)
        self.notify({"Home"}, set())

    def on_abort(self, err):
        self.notify(set(), set(), error=str(err))


def poll_for_missed_posts(mastodon, db, notify, stop, interval=30, my_id=None):
    """The stream drops and reconnects silently and doesn't replay what was
    missed meanwhile, so every so often ask for anything newer than what's
    saved. Runs until stop is set."""
    while not stop.wait(interval):
        try:
            latest_id = db.get_latest_id("Home")
            if latest_id:
                new_posts = mastodon.timeline_home(min_id=latest_id, limit=40)
            else:
                new_posts = mastodon.timeline_home(limit=40)
            new_posts = [p for p in new_posts if not is_direct(p)]
            if new_posts:
                db.save_posts("Home", new_posts)
                loud = any(str((p.get('account') or {}).get('id')) != str(my_id) and not is_hidden(p)
                           for p in new_posts)
                notify({"Home"}, {'post'} if loud else set())
        except Exception:
            pass  # a network hiccup; try again next time


def most_important(alerts):
    for kind in ALERT_PRIORITY:
        if kind in alerts:
            return kind
    return None


# --- Hashtags ---

# Hidden hashtags live in one Mastodon filter on your account, so the website
# and other apps hide them too. Each hashtag is a keyword in it. The BTSpeak
# version uses the same filter, so hiding on one hides on both.
HIDDEN_FILTER_TITLE = "MastMuffin hidden hashtags"
HIDDEN_TAGS = {}        # hashtag name (lower case) -> keyword id in the filter
HIDDEN_FILTER = {'id': None}

def load_hidden_tags(mastodon):
    HIDDEN_TAGS.clear()
    HIDDEN_FILTER['id'] = None
    try:
        for f in mastodon.filters_v2():
            if f.get('title') == HIDDEN_FILTER_TITLE:
                HIDDEN_FILTER['id'] = f['id']
                for kw in f.get('keywords') or []:
                    HIDDEN_TAGS[kw['keyword'].lstrip('#').lower()] = kw['id']
    except Exception:
        pass

def hide_tag(mastodon, name):
    keyword = "#" + name
    if HIDDEN_FILTER['id'] is None:
        mastodon.create_filter_v2(HIDDEN_FILTER_TITLE, ["home", "notifications", "public"], "hide",
                                  keywords_attributes=[{"keyword": keyword, "whole_word": True}])
    else:
        mastodon.add_filter_keyword_v2(HIDDEN_FILTER['id'], keyword, whole_word=True)
    load_hidden_tags(mastodon)

def show_tag(mastodon, name):
    keyword_id = HIDDEN_TAGS.get(name.lower())
    if keyword_id is not None:
        if len(HIDDEN_TAGS) == 1 and HIDDEN_FILTER['id'] is not None:
            mastodon.delete_filter_v2(HIDDEN_FILTER['id'])  # the last one: remove the empty filter
        else:
            mastodon.delete_filter_keyword_v2(keyword_id)
    load_hidden_tags(mastodon)

def is_hidden(item):
    """True for a post with a hidden hashtag, or one a filter on your account
    says to hide."""
    target = get_target(item)
    for post in (item, item.get('status') or {}, target):
        for result in post.get('filtered') or []:
            if (result.get('filter') or {}).get('filter_action') == 'hide':
                return True
    return any((tag.get('name') or "").lower() in HIDDEN_TAGS for tag in target.get('tags') or [])

def without_hidden(feed_name, posts):
    """A hashtag's own buffer shows everything in it, so opening a hidden
    hashtag still works."""
    if str(feed_name).startswith("#"):
        return list(posts)
    return [p for p in posts if not is_hidden(p)]

def tag_feed_name(name):
    return "#" + name.strip().lstrip("#").strip()

def tags_in_post(item):
    names = []
    for tag in get_target(item).get('tags') or []:
        if tag.get('name') and tag['name'].lower() not in [n.lower() for n in names]:
            names.append(tag['name'])
    return names


# --- Reading posts ---

def is_direct(item):
    post = item.get('reblog') or item
    return post.get('visibility') == 'direct'

def get_target(item):
    """The post an item is about: unwraps notifications and boosts."""
    target = item.get('status') or item
    return target.get('reblog') or target

def get_audio_url(item):
    target = get_target(item)
    for attachment in target.get('media_attachments') or []:
        url = attachment.get('url') or ""
        if attachment.get('type') == 'audio' or url.lower().endswith('.mp3'):
            return url
    soup = BeautifulSoup(target.get('content') or '', "html.parser")
    for a in soup.find_all('a', href=True):
        if a['href'].lower().endswith('.mp3'):
            return a['href']
    return None

def get_video_url(item):
    """The post's attached video. Animations ("gifv") have no sound, so
    they don't count."""
    for attachment in get_target(item).get('media_attachments') or []:
        url = attachment.get('url') or attachment.get('remote_url')
        if attachment.get('type') == 'video' and url:
            return url
    return None

def get_sound(item):
    """(web address, "audio" or "video") of what Enter plays from the post
    itself, or (None, None)."""
    url = get_audio_url(item)
    if url:
        return url, "audio"
    url = get_video_url(item)
    return (url, "video") if url else (None, None)

def get_pictures(item):
    """The post's picture attachments."""
    return [m for m in get_target(item).get('media_attachments') or []
            if m.get('type') == 'image'
            and (m.get('url') or m.get('remote_url') or m.get('preview_url'))]

def undescribed_pictures(item):
    """The post's picture attachments that have no description."""
    return [m for m in get_pictures(item) if not (m.get('description') or "").strip()]

YOUTUBE_LINK = re.compile(
    r"https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?|shorts/|live/)|youtu\.be/)\S+", re.I)

def get_youtube_url(item):
    return find_link(item, YOUTUBE_LINK)

SUNO_LINK = re.compile(r"https?://(?:www\.|app\.)?suno\.(?:com|ai)/(?:song|embed|s)/[\w-]+", re.I)

def get_suno_url(item):
    return find_link(item, SUNO_LINK)

def find_link(item, pattern):
    """The first link in the post, or its link preview, that fits."""
    target = get_target(item)
    links = [a['href'] for a in BeautifulSoup(target.get('content') or '', "html.parser").find_all('a', href=True)]
    card = target.get('card') or {}
    if card.get('url'):
        links.append(card['url'])
    for link in links:
        if pattern.match(link):
            return link
    return None

def get_links(item):
    """The web links in a post, as (text, address): not mentions or
    hashtags. The link preview's address comes last if it isn't already in."""
    target = get_target(item)
    links, seen = [], set()
    for post in (target, get_quoted_post(target) or {}):
        soup = BeautifulSoup(get_post_html(post), "html.parser")
        for a in soup.find_all('a', href=True):
            classes = a.get("class") or []
            if "mention" in classes or "hashtag" in classes or a.get_text().startswith(("#", "@")):
                continue
            url = a['href']
            if url not in seen and url.startswith(("http://", "https://")):
                seen.add(url)
                links.append((a.get_text().strip() or url, url))
    card = target.get('card') or {}
    if card.get('url') and card['url'] not in seen:
        links.append((card.get('title') or card['url'], card['url']))
    return links

QUOTE_UNAVAILABLE = {
    'pending': "waiting for the author's approval",
    'rejected': "the author declined the quote",
    'revoked': "the author removed the quote",
    'deleted': "the quoted post was deleted",
    'unauthorized': "you can't see the quoted post",
    'blocked_account': "you blocked the quoted account",
    'blocked_domain': "you blocked the quoted server",
    'muted_account': "you muted the quoted account",
}

def get_quoted_post(post):
    quote = post.get('quote') or {}
    if quote.get('state', 'accepted') != 'accepted':
        return None
    return quote.get('quoted_status') or None

def describe_unavailable_quote(post):
    quote = post.get('quote')
    if not quote or get_quoted_post(post):
        return None
    return QUOTE_UNAVAILABLE.get(quote.get('state'), "the quoted post isn't available")

def get_post_html(post):
    """The post's HTML, without the "RE: link" line servers add for apps that
    can't show quotes, when the quoted post itself is here to show."""
    html = post.get('content') or ""
    if 'quote-inline' in html and get_quoted_post(post):
        soup = BeautifulSoup(html, "html.parser")
        for line in soup.find_all(class_="quote-inline"):
            line.decompose()
        html = str(soup)
    return html

def clean_post_content(html_content):
    soup = BeautifulSoup(html_content, "html.parser")
    for mention in soup.find_all("a", class_="mention"):
        # People's @names and hashtags (also marked "mention") stay as
        # plain text, as written: @name, #tag.
        mention.replace_with(mention.get_text().strip())
    for a in soup.find_all('a'):
        url = a.get('href', '')
        if url and url not in a.text:
            a.replace_with(f"{a.text} [{url}]")
        else:
            a.replace_with(a.get_text().strip())
    for br in soup.find_all("br"):
        br.replace_with(" ")
    for p in soup.find_all("p"):
        p.append(" ")
    return re.sub(r"\s+", " ", soup.get_text()).strip()

def get_clean_handle(account):
    return f"@{account['acct']}"

def get_display_name(account):
    return (account or {}).get('display_name') or (account or {}).get('username') or "Unknown"

def get_post_text(post):
    """A post's text on one line, with its attachments described."""
    attachments = post.get('media_attachments') or []
    media_desc = ""
    if attachments:
        media_desc = " " + " ".join(
            f"[{(m.get('type') or 'file').capitalize()}: {m.get('description') or ''}]" for m in attachments)
    return clean_post_content(get_post_html(post)) + media_desc

def get_full_post_text(item):
    target = get_target(item)
    if 'content' not in target:
        return f"System notification: {item.get('type', 'Unknown event')}"
    text = get_post_text(target)
    quoted = get_quoted_post(target)
    if quoted:
        text += f" Quoting {get_display_name(quoted.get('account'))}: {get_post_text(quoted)}"
    else:
        unavailable = describe_unavailable_quote(target)
        if unavailable:
            text += f" (Quote not shown: {unavailable}.)"
    return text

def get_reply_target(post):
    to_id = post.get('in_reply_to_account_id')
    if not to_id:
        return None
    if str(to_id) == str((post.get('account') or {}).get('id')):
        return "themselves"
    for mention in post.get('mentions') or []:
        if str(mention.get('id')) == str(to_id):
            return mention.get('username') or mention.get('acct')
    return "a post"

def get_reply_participants(post, my_id=None):
    """Everyone a reply should mention: the author, then everyone the post
    mentions, without you and without repeats."""
    people, seen = [], set()
    for person in [post.get('account') or {}] + list(post.get('mentions') or []):
        acct = person.get('acct')
        if not acct or acct in seen or (my_id and str(person.get('id')) == str(my_id)):
            continue
        seen.add(acct)
        people.append(person)
    return people

def list_names(names):
    if len(names) > 1:
        return f"{', '.join(names[:-1])} and {names[-1]}"
    return names[0] if names else ""

NOTIFICATION_PHRASES = {
    'favourite': "favourited your post",
    'reblog': "boosted your post",
    'follow': "followed you",
    'follow_request': "asked to follow you",
    'update': "edited a post",
    'status': "posted",
    'quote': "quoted your post",
}

def get_post_summary(item):
    """One line describing an item, e.g.
    "Alex boosted Jessica replying to quin: text"."""
    target = get_target(item)
    text = get_full_post_text(item) if 'content' in target else ""

    kind = item.get('type')  # only notifications have a type
    if kind and kind != 'mention':
        who = get_display_name(item.get('account'))
        if kind in NOTIFICATION_PHRASES:
            head = f"{who} {NOTIFICATION_PHRASES[kind]}"
        elif kind == 'poll':
            head = f"Poll ended, {get_display_name(target.get('account'))}"
        else:
            head = f"{who}, {kind.replace('_', ' ')}"
        return f"{head}: {text}" if text else head

    outer = item.get('status') or item
    head = get_display_name(target.get('account'))
    reply_to = get_reply_target(target)
    if reply_to:
        head += f" replying to {reply_to}"
    if outer.get('reblog'):
        head = f"{get_display_name(outer.get('account'))} boosted {head}"
    if target.get('spoiler_text'):
        head += f", content warning {target['spoiler_text']}"
    return f"{head}: {text}"

def get_post_paragraphs(html_content):
    """The post's text with its paragraphs and line breaks kept, mentions
    left in, and each link's address after its text."""
    soup = BeautifulSoup(html_content or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for a in soup.find_all("a"):
        url = a.get("href", "")
        if url and "mention" not in (a.get("class") or []) and url not in a.get_text():
            a.replace_with(f"{a.get_text()} [{url}]")
    paragraphs = [p.get_text() for p in soup.find_all("p")] or [soup.get_text()]
    return "\n\n".join(p.strip() for p in paragraphs if p.strip())

# --- Translating ---

LANGUAGE_NAMES = {
    'af': "Afrikaans", 'ar': "Arabic", 'bg': "Bulgarian", 'bn': "Bengali", 'ca': "Catalan",
    'cs': "Czech", 'cy': "Welsh", 'da': "Danish", 'de': "German", 'el': "Greek", 'en': "English",
    'eo': "Esperanto", 'es': "Spanish", 'et': "Estonian", 'eu': "Basque", 'fa': "Persian",
    'fi': "Finnish", 'fr': "French", 'ga': "Irish", 'gd': "Scottish Gaelic", 'gl': "Galician",
    'he': "Hebrew", 'iw': "Hebrew", 'hi': "Hindi", 'hr': "Croatian", 'hu': "Hungarian",
    'hy': "Armenian", 'id': "Indonesian", 'is': "Icelandic", 'it': "Italian", 'ja': "Japanese",
    'ka': "Georgian", 'ko': "Korean", 'la': "Latin", 'lt': "Lithuanian", 'lv': "Latvian",
    'mk': "Macedonian", 'ms': "Malay", 'mt': "Maltese", 'nl': "Dutch", 'no': "Norwegian",
    'nb': "Norwegian", 'nn': "Norwegian", 'pl': "Polish", 'pt': "Portuguese", 'ro': "Romanian",
    'ru': "Russian", 'sk': "Slovak", 'sl': "Slovenian", 'sq': "Albanian", 'sr': "Serbian",
    'sv': "Swedish", 'sw': "Swahili", 'ta': "Tamil", 'th': "Thai", 'tl': "Filipino",
    'tr': "Turkish", 'uk': "Ukrainian", 'ur': "Urdu", 'vi': "Vietnamese", 'zh': "Chinese",
    'zh-CN': "Chinese", 'zh-TW': "Chinese", 'yi': "Yiddish",
}

def language_name(code):
    code = (code or "").strip()
    return (LANGUAGE_NAMES.get(code) or LANGUAGE_NAMES.get(code.split("-")[0].lower())
            or code or "another language")

def translation_source(item):
    """The post's words to translate: its content warning and text, with
    line breaks kept and links shown by their words only, so the
    translator doesn't mangle web addresses. Empty if there's no post."""
    post = get_target(item) if item else {}
    if 'content' not in post:
        return ""
    soup = BeautifulSoup(get_post_html(post), "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for a in soup.find_all("a"):
        a.replace_with(a.get_text())
    paragraphs = [p.get_text() for p in soup.find_all("p")] or [soup.get_text()]
    text = "\n\n".join(p.strip() for p in paragraphs if p.strip())
    if post.get('spoiler_text'):
        text = f"{post['spoiler_text']}\n\n{text}" if text else post['spoiler_text']
    return text

def translate_with_google(text, to="en"):
    """Google Translate's free services (no account or key). Google
    sometimes blocks one of its addresses for a while ("Too Many
    Requests"), so the other is tried too. Returns (translation, source
    language code)."""
    import requests
    errors = []
    try:
        # The address Google's own Chrome extension uses.
        response = requests.post("https://clients5.google.com/translate_a/t",
                                 params={'client': 'dict-chrome-ex', 'sl': 'auto', 'tl': to},
                                 data={'q': text}, timeout=15)
        response.raise_for_status()
        data = response.json()
        first = data[0]
        if isinstance(first, list):          # [[translation, source]]
            return str(first[0]).strip(), (first[1] if len(first) > 1 else None)
        return str(first).strip(), None      # [translation] when sl isn't auto
    except Exception as e:
        errors.append(e)
    try:
        response = requests.post("https://translate.googleapis.com/translate_a/single",
                                 params={'client': 'gtx', 'sl': 'auto', 'tl': to, 'dt': 't',
                                         'ie': 'UTF-8', 'oe': 'UTF-8'},
                                 data={'q': text}, timeout=15)
        response.raise_for_status()
        data = response.json()
        translated = "".join(part[0] for part in (data[0] or []) if part and part[0])
        return translated.strip(), (data[2] if len(data) > 2 else None)
    except Exception as e:
        errors.append(e)
    raise errors[-1]

def translate_with_mymemory(text, source, to="en"):
    """MyMemory's free service, used if Google won't answer. It needs the
    language the post is in (Mastodon records it for most posts) and takes
    under 500 characters at a time, so long posts go a paragraph at a time."""
    import requests
    chunks, current = [], ""
    for paragraph in text.split("\n\n"):
        while len(paragraph) > 450:              # one very long paragraph
            cut = paragraph.rfind(" ", 0, 450)
            cut = cut if cut > 0 else 450
            chunks.append(paragraph[:cut])
            paragraph = paragraph[cut:].strip()
        if current and len(current) + 2 + len(paragraph) > 450:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    translated = []
    for chunk in chunks:
        response = requests.get("https://api.mymemory.translated.net/get",
                                params={'q': chunk, 'langpair': f"{source}|{to}"}, timeout=15)
        response.raise_for_status()
        data = response.json()
        if str(data.get('responseStatus')) != "200":
            raise RuntimeError(data.get('responseDetails') or "MyMemory refused")
        translated.append(data['responseData']['translatedText'])
    return "\n\n".join(translated).strip(), source

def server_translates(mastodon):
    """Whether the Mastodon server itself offers translation."""
    try:
        config = mastodon.instance_v2().get('configuration') or {}
        return bool((config.get('translation') or {}).get('enabled'))
    except Exception:
        return False

def translate_post(mastodon, item, use_server=False, to="en"):
    """Translate the post into English: by the Mastodon server if it offers
    it, otherwise by Google, or MyMemory if Google won't answer. Returns (translation, language name), or
    (None, language name) if it's already in English."""
    post = get_target(item)
    if use_server:
        try:
            result = mastodon.status_translate(post['id'], lang=to)
            html = (f"<p>{result['spoiler_text']}</p>" if result.get('spoiler_text') else "") + (result.get('content') or "")
            return get_post_paragraphs(html), language_name(result.get('detected_source_language'))
        except Exception:
            pass  # fall back to Google
    text = translation_source(item)
    if not text:
        raise ValueError("no text")
    try:
        translated, source = translate_with_google(text, to)
    except Exception:
        language = (post.get('language') or "").split("-")[0].lower()
        if language == to:
            return None, language_name(language)
        if not language:
            raise
        translated, source = translate_with_mymemory(text, language, to)
    if (source or "").split("-")[0].lower() == to or translated == text:
        return None, language_name(source or to)
    return translated, language_name(source)

def parse_time(value):
    """A time from the server or the saved posts, as a datetime (or None)."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value

def how_long_ago(value, now=None):
    """'3 minutes ago', '2 hours ago', '4 days ago', 'just now', or for
    anything over four weeks old the date, such as 'on November 3'."""
    when = parse_time(value)
    if when is None:
        return ""
    now = now or datetime.now(timezone.utc)
    seconds = (now - when).total_seconds()
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{plural(minutes, 'minute')} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{plural(hours, 'hour')} ago"
    days = hours // 24
    if days < 28:
        return f"{plural(days, 'day')} ago"
    local, today = when.astimezone(), now.astimezone()
    date = f"{local.strftime('%B')} {local.day}"
    return f"on {date}" if local.year == today.year else f"on {date}, {local.year}"

def post_age(item, now=None):
    """When an item happened, for the end of its line in the list: 'posted
    3 minutes ago' for a post (a boosted post's own time), '3 minutes ago'
    for a notification such as a favourite."""
    kind = item.get('type')
    if kind and kind != 'mention':
        return how_long_ago(item.get('created_at'), now)
    ago = how_long_ago(get_target(item).get('created_at'), now)
    return f"posted {ago}" if ago else ""

def format_date(value):
    """'Thursday, October 30, 2026 at 2:15 PM' in local time."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    try:
        local = value.astimezone()
    except (AttributeError, ValueError, OSError):
        return str(value)
    hour = local.hour % 12 or 12
    return (f"{local.strftime('%A, %B')} {local.day}, {local.year} at "
            f"{hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}")

def post_view_text(item):
    """The whole post, with who and when, for the viewer."""
    target = get_target(item)
    outer = item.get('status') or item
    lines = []

    kind = item.get('type')
    if kind and kind != 'mention':
        lines.append(get_post_summary(item).split(":", 1)[0] + ".")
    author = target.get('account') or item.get('account') or {}
    lines.append(f"From: {get_display_name(author)} ({get_clean_handle(author)})" if author.get('acct')
                 else f"From: {get_display_name(author)}")
    if outer.get('reblog'):
        booster = outer.get('account') or {}
        lines.append(f"Boosted by: {get_display_name(booster)} ({get_clean_handle(booster)})")
    reply_to = get_reply_target(target)
    if reply_to:
        lines.append(f"Replying to: {reply_to}")
    if target.get('created_at'):
        lines.append(f"Posted: {format_date(target['created_at'])}")
    if target.get('edited_at'):
        lines.append(f"Edited: {format_date(target['edited_at'])}")
    if target.get('visibility') in ('direct', 'private', 'unlisted'):
        lines.append("Visibility: " + dict(direct='direct message', private='followers only',
                                            unlisted='quiet public')[target['visibility']])
    if target.get('spoiler_text'):
        lines.append(f"Content warning: {target['spoiler_text']}")
    lines.append("")

    if 'content' in target:
        lines.append(get_post_paragraphs(get_post_html(target)))
    else:
        lines.append("This notification has no post.")

    quoted = get_quoted_post(target)
    if quoted:
        quoted_author = quoted.get('account') or {}
        head = f"Quoting {get_display_name(quoted_author)}"
        if quoted_author.get('acct'):
            head += f" ({get_clean_handle(quoted_author)})"
        if quoted.get('created_at'):
            head += f", posted {format_date(quoted['created_at'])}"
        lines += ["", head + ":"]
        if quoted.get('spoiler_text'):
            lines.append(f"Content warning: {quoted['spoiler_text']}")
        lines.append(get_post_paragraphs(get_post_html(quoted)))
        for m in quoted.get('media_attachments') or []:
            lines.append(f"  {(m.get('type') or 'file').capitalize()}: {m.get('description') or 'no description'}")
        if quoted.get('url'):
            lines.append(quoted['url'])
        lines.append("End of quote.")
    else:
        unavailable = describe_unavailable_quote(target)
        if unavailable:
            lines += ["", f"Quote not shown: {unavailable}."]

    poll = target.get('poll')
    if poll:
        lines += ["", "Poll" + (" (ended)" if poll.get('expired') else "") + ":"]
        for option in poll.get('options') or []:
            lines.append(f"  {option.get('title')}: {option.get('votes_count') or 0} votes")

    media = target.get('media_attachments') or []
    if media:
        lines += ["", "Attachments:"]
        for m in media:
            lines.append(f"  {(m.get('type') or 'file').capitalize()}: {m.get('description') or 'no description'}")

    card = target.get('card') or {}
    if card.get('url') and card.get('title'):
        lines += ["", f"Link preview: {card['title']}"]
        if card.get('description'):
            lines.append(card['description'])
        lines.append(card['url'])

    if 'content' in target:
        replies = target.get('replies_count') or 0
        boosts = target.get('reblogs_count') or 0
        favs = target.get('favourites_count') or 0
        lines += ["", f"{plural(replies, 'reply', 'replies')}, {plural(boosts, 'boost')}, "
                      f"{plural(favs, 'favourite')}."]
        if target.get('url'):
            lines.append(target['url'])
    return "\n".join(lines)

def plural(n, word, many=None):
    return f"{n} {word if n == 1 else (many or word + 's')}"

def get_profile_account(item):
    target = get_target(item)
    if 'content' in target and target.get('account'):
        return target['account']
    return item.get('account') or target.get('account')

def describe_relationship(rel, is_me):
    if is_me:
        return ["This is you."]
    if not rel:
        return ["Following status: not available."]
    lines = []
    if rel.get('following'):
        lines.append("You follow them.")
    elif rel.get('requested'):
        lines.append("You have asked to follow them; waiting for approval.")
    else:
        lines.append("You don't follow them.")
    lines.append("They follow you." if rel.get('followed_by') else "They don't follow you.")
    if rel.get('requested_by'):
        lines.append("They have asked to follow you.")
    if rel.get('following') and rel.get('notifying'):
        lines.append("You get notified when they post.")
    if rel.get('following') and rel.get('showing_reblogs') is False:
        lines.append("Their boosts are hidden from your Home feed.")
    if rel.get('muting'):
        lines.append("You have muted them.")
    if rel.get('blocking'):
        lines.append("You have blocked them.")
    if rel.get('blocked_by'):
        lines.append("They have blocked you.")
    if rel.get('domain_blocking'):
        lines.append("You have blocked their server.")
    if rel.get('note'):
        lines.append(f"Your private note: {rel['note']}")
    return lines

def profile_text(account, rel, is_me, offline):
    lines = [get_display_name(account), get_clean_handle(account)]
    flags = []
    if account.get('bot'):
        flags.append("automated (bot) account")
    if account.get('group'):
        flags.append("group")
    if account.get('locked'):
        flags.append("approves followers by hand")
    if flags:
        lines.append("This is " + ", ".join(flags) + ".")
    if account.get('moved'):
        lines.append(f"This account has moved to {get_clean_handle(account['moved'])}.")
    if offline:
        lines.append("(Offline: showing what was saved with the post.)")

    lines += ["", "Following:"] + describe_relationship(rel, is_me)

    note = get_post_paragraphs(account.get('note') or '')
    if note:
        lines += ["", "About:", note]

    fields = account.get('fields') or []
    if fields:
        lines += ["", "Profile details:"]
        for field in fields:
            value = get_post_paragraphs(field.get('value') or '')
            verified = " (verified)" if field.get('verified_at') else ""
            lines.append(f"  {field.get('name')}: {value}{verified}")

    lines += ["", "Activity:",
              f"  {account.get('statuses_count') or 0} posts",
              f"  {account.get('following_count') or 0} following",
              f"  {account.get('followers_count') or 0} followers"]
    if account.get('created_at'):
        lines.append(f"  Joined {format_date(account['created_at']).split(' at ')[0]}")
    last = account.get('last_status_at')
    if last:
        shown = last if isinstance(last, str) and 'T' not in last else format_date(last).split(' at ')[0]
        lines.append(f"  Last posted {shown}")
    if account.get('url'):
        lines += ["", account['url']]
    return "\n".join(lines)

def get_people_in_post(item, my_id=None):
    """Everyone in a post you might want to follow, without you."""
    target = get_target(item)
    outer = item.get('status') or item
    candidates = [target.get('account')]
    if outer.get('reblog'):
        candidates.append(outer.get('account'))
    if item.get('type'):
        candidates.append(item.get('account'))
    candidates += list(target.get('mentions') or [])
    people, seen = [], set()
    for person in candidates:
        if not person or not person.get('id'):
            continue
        pid = str(person['id'])
        if pid in seen or (my_id is not None and pid == str(my_id)):
            continue
        seen.add(pid)
        people.append(person)
    return people

def person_label(person):
    name = person.get('display_name')
    return f"{name} ({get_clean_handle(person)})" if name else get_clean_handle(person)


# --- Feeds ---

FEEDS = ["Home", "Notifications", "Mentions", "Direct Messages", "Sent", "Bookmarks", "Favourites"]
# Feeds the server orders by when you saved the post. They page with the
# server's own markers, not post ids.
SAVED_ORDER_FEEDS = ("Bookmarks", "Favourites")
last_pages = {}

def fetch_feed(mastodon, db, feed_name, my_id=None):
    """The newest posts in a feed, straight from the server. They're also
    saved for when you're offline."""
    if feed_name == "Home":
        posts = [p for p in mastodon.timeline_home(limit=20) if not is_direct(p)]
    elif feed_name == "Notifications":
        posts = mastodon.notifications(limit=20)
    elif feed_name == "Mentions":
        posts = mastodon.notifications(types=["mention"], limit=20)
    elif feed_name == "Direct Messages":
        posts = [c['last_status'] for c in mastodon.conversations(limit=20) if c['last_status']]
    elif feed_name == "Sent":
        posts = mastodon.account_statuses(my_id or mastodon.account_verify_credentials()['id'], limit=20)
    elif feed_name in SAVED_ORDER_FEEDS:
        page = mastodon.bookmarks(limit=20) if feed_name == "Bookmarks" else mastodon.favourites(limit=20)
        posts = last_pages[feed_name] = page
    elif feed_name.startswith("#"):
        posts = mastodon.timeline_hashtag(feed_name[1:], limit=20)
    else:
        return db.get_cached_posts(feed_name)
    posts = list(posts)
    if posts:
        db.save_posts(feed_name, posts)
    return without_hidden(feed_name, posts)

START_POSTS = 50

def fetch_home_start(mastodon, db, count=START_POSTS):
    """The newest count posts in Home, for when MastMuffin opens. The
    server gives at most 40 at a time, so it may ask more than once. What
    was saved from last time is replaced, so there's no gap between last
    time's posts and today's when you read down. Raises if the server can't
    be reached (the saved posts are then left as they were)."""
    posts, max_id = [], None
    while len(posts) < count:
        page = list(mastodon.timeline_home(max_id=max_id, limit=40) if max_id
                    else mastodon.timeline_home(limit=40))
        if not page:
            break
        posts += [p for p in page if not is_direct(p)]
        max_id = page[-1]['id']
    db.clear_feed("Home")
    if posts:
        db.save_posts("Home", posts)
    return db.get_cached_posts("Home", limit=count)

def fetch_older(mastodon, db, feed_name, last_id, my_id=None):
    """Posts older than last_id: from the saved posts if there are any, from
    the server otherwise. Raises if the server can't be reached."""
    older = [] if feed_name in SAVED_ORDER_FEEDS else db.get_cached_posts(feed_name, older_than_id=last_id)
    if older:
        return older
    if feed_name == "Home":
        older = [p for p in mastodon.timeline_home(max_id=last_id, limit=20) if not is_direct(p)]
    elif feed_name == "Notifications":
        older = mastodon.notifications(max_id=last_id, limit=20)
    elif feed_name == "Mentions":
        older = mastodon.notifications(types=["mention"], max_id=last_id, limit=20)
    elif feed_name == "Direct Messages":
        older = [c['last_status'] for c in mastodon.conversations(max_id=last_id, limit=20) if c['last_status']]
    elif feed_name == "Sent":
        older = mastodon.account_statuses(my_id or mastodon.account_verify_credentials()['id'],
                                          max_id=last_id, limit=20)
    elif feed_name.startswith("#"):
        older = mastodon.timeline_hashtag(feed_name[1:], max_id=last_id, limit=20)
    elif feed_name in SAVED_ORDER_FEEDS:
        page = last_pages.get(feed_name)
        page = mastodon.fetch_next(page) if page is not None else None
        last_pages[feed_name] = page
        older = page or []
    older = list(older)
    if older:
        db.save_posts(feed_name, older)
    return without_hidden(feed_name, older)


# --- One person's posts ---

def fetch_person_posts(mastodon, account_id, max_id=None):
    """Someone's posts, boosts and replies, newest first, as Mastodon shows
    them on their profile. With max_id, the ones older than that post. Not
    saved: they're fetched fresh each time."""
    if max_id:
        return list(mastodon.account_statuses(account_id, max_id=max_id, limit=20))
    return list(mastodon.account_statuses(account_id, limit=20))


# --- Threads ---

def fetch_thread(mastodon, post):
    """The whole conversation, oldest first, and where the post is in it."""
    context = mastodon.status_context(post['id'])
    thread = list(context['ancestors']) + [post] + list(context['descendants'])
    return thread, len(context['ancestors'])

def refetch_thread(mastodon, post, selected):
    thread, position = fetch_thread(mastodon, post)
    if selected is not None:
        ids = [str(item['id']) for item in thread]
        if str(selected['id']) in ids:
            position = ids.index(str(selected['id']))
    return thread, position


# --- Polls ---

POLL_DURATIONS = [
    (300, "5 minutes"), (1800, "30 minutes"), (3600, "1 hour"), (6 * 3600, "6 hours"),
    (12 * 3600, "12 hours"), (86400, "1 day"), (3 * 86400, "3 days"), (7 * 86400, "7 days"),
]

def poll_limits(mastodon):
    """(most answers, longest answer, shortest and longest duration)."""
    try:
        polls = mastodon.instance_v2()['configuration']['polls']
        return (polls['max_options'], polls['max_characters_per_option'],
                polls['min_expiration'], polls['max_expiration'])
    except Exception:
        return 4, 50, 300, 2629746

def post_limits(mastodon):
    """(longest post in characters, most attachments) the server allows."""
    try:
        statuses = mastodon.instance_v2()['configuration']['statuses']
        return int(statuses['max_characters']), int(statuses.get('max_media_attachments') or 4)
    except Exception:
        return 500, 4

def describe_poll_results(poll):
    own = set(poll.get('own_votes') or [])
    parts = []
    for i, option in enumerate(poll.get('options') or []):
        votes = option.get('votes_count')
        part = f"{option.get('title')}: " + ("hidden" if votes is None else plural(votes, "vote"))
        if i in own:
            part += " (your vote)"
        parts.append(part)
    voters = poll.get('voters_count')
    if voters is None:
        voters = poll.get('votes_count') or 0
    return ", ".join(parts) + f". {voters} {'person' if voters == 1 else 'people'} voted."


# --- Scheduled posts ---
#
# The server keeps a scheduled post and publishes it when its time comes, so
# MastMuffin doesn't have to be running then.

SCHEDULE_MINIMUM = timedelta(minutes=5)   # Mastodon's own rule

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def clock_time(when):
    return f"{when.hour % 12 or 12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"


def describe_when(value, now=None):
    """'today at 3:30 PM', 'tomorrow at 9:00 AM' or 'Monday, January 5 at
    9:00 AM', in this computer's time."""
    when = parse_time(value)
    if when is None:
        return "an unknown time"
    when = when.astimezone()
    today = (now or datetime.now()).date()
    days = (when.date() - today).days
    if days in (0, 1):
        day = "today" if days == 0 else "tomorrow"
    else:
        day = f"{when.strftime('%A')}, {when.strftime('%B')} {when.day}"
        if when.year != today.year:
            day += f", {when.year}"
    return f"{day} at {clock_time(when)}"


def quick_times(now=None):
    """Times to offer for a scheduled post: (timedelta from when it's sent,
    or a datetime in this computer's time, and a label)."""
    now = now or datetime.now()
    def at(days, hour):
        return datetime.combine(now.date() + timedelta(days=days), datetime.min.time()).replace(hour=hour)
    def label(name, when):
        return f"{name}, {when.strftime('%A')}, {when.strftime('%B')} {when.day} at {clock_time(when)}"
    times = [(timedelta(hours=1), "In 1 hour"), (timedelta(hours=3), "In 3 hours")]
    if at(0, 18) - now > timedelta(minutes=30):
        times.append((at(0, 18), "This evening at 6:00 PM"))
    times.append((at(1, 9), label("Tomorrow morning", at(1, 9))))
    times.append((at(1, 18), label("Tomorrow evening", at(1, 18))))
    to_monday = (7 - now.weekday()) % 7 or 7
    if to_monday > 1:
        when = at(to_monday, 9)
        times.append((when, f"Monday morning, {when.strftime('%B')} {when.day} at {clock_time(when)}"))
    return times


WHEN_EXAMPLES = "For example: tomorrow 3 PM, Friday 9:30 AM, or January 5 noon."


def parse_when(text, now=None):
    """The time typed, in this computer's time. ValueError, with a message
    to say, for anything that isn't completely clear: a post that goes out
    at the wrong time is worse than being asked again."""
    now = now or datetime.now()
    words = text.lower().replace(",", " ")
    words = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", words)
    words = " ".join(w for w in words.split() if w not in ("at", "on", "the"))
    if not words:
        raise ValueError(f"Type the date and time to post it. {WHEN_EXAMPLES}")

    m = re.fullmatch(r"in (\d{1,4}|an?) (minute|hour|day|week)s?", words)
    if m:
        n = 1 if m[1].startswith("a") else int(m[1])
        return now + timedelta(**{m[2] + "s": n})

    found = list(re.finditer(r"(?<![\d:-])(\d{1,2})(?::(\d{2}))? ?(am|pm)\b|(?<![\d:-])(\d{1,2}):(\d{2})(?![\d:])|\bnoon\b",
                             words))
    if not found:
        raise ValueError(f"That needs a time of day, with AM or PM. {WHEN_EXAMPLES}")
    if len(found) > 1:
        raise ValueError(f"That has more than one time in it. {WHEN_EXAMPLES}")
    m = found[0]
    if m[0] == "noon":
        hour, minute = 12, 0
    elif m[3]:
        hour, minute = int(m[1]), int(m[2] or 0)
        if not 1 <= hour <= 12:
            raise ValueError(f"{m[0]} isn't a time of day.")
        hour = hour % 12 + (12 if m[3] == "pm" else 0)
    else:
        hour, minute = int(m[4]), int(m[5])
        if 1 <= hour <= 12:
            raise ValueError(f"Add AM or PM after {m[0]}.")
    if hour > 23 or minute > 59:
        raise ValueError(f"{m[0]} isn't a time of day.")

    def on(day):
        return datetime(day.year, day.month, day.day, hour, minute)
    day = " ".join((words[:m.start()] + " " + words[m.end():]).split())
    today = now.date()
    if not day:
        return on(today) if on(today) > now else on(today + timedelta(days=1))
    if day == "today":
        return on(today)
    if day == "tomorrow":
        return on(today + timedelta(days=1))
    for i, name in enumerate(WEEKDAYS):
        if len(day) >= 3 and name.startswith(day):
            when = on(today + timedelta(days=(i - today.weekday()) % 7))
            return when if when > now else when + timedelta(days=7)
    year = month = number = None
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", day)
    named = (re.fullmatch(r"(?P<month>[a-z]{3,}) (?P<day>\d{1,2})(?:st|nd|rd|th)?(?: (?P<year>\d{4}))?", day)
             or re.fullmatch(r"(?P<day>\d{1,2})(?:st|nd|rd|th)? (?P<month>[a-z]{3,})(?: (?P<year>\d{4}))?", day))
    if iso:
        year, month, number = (int(x) for x in iso.groups())
    elif named:
        month = next((i for i, name in enumerate(MONTHS, 1) if name.startswith(named['month'])), None)
        number, year = int(named['day']), int(named['year']) if named['year'] else None
    if not month:
        raise ValueError(f"I don't understand the date {day}. {WHEN_EXAMPLES}")
    try:
        when = on(datetime(year or now.year, month, number))
        if year is None and when < now:
            when = on(datetime(now.year + 1, month, number))
    except ValueError:
        raise ValueError(f"There's no such date as {day}.") from None
    return when


def check_when(when, now=None):
    """when (a time on this computer's clock) ready for the server, or
    ValueError with a message if it's too soon for Mastodon."""
    when = when.astimezone()
    now = (now or datetime.now()).astimezone()
    if when <= now:
        raise ValueError("That time has already passed.")
    if when <= now + SCHEDULE_MINIMUM:
        raise ValueError("A scheduled post has to be more than 5 minutes from now.")
    return when


def is_scheduled(result):
    """What the server sent back is a post waiting for its time, not one
    it has published."""
    return bool(result) and 'content' not in result and bool(result.get('scheduled_at'))


def fetch_scheduled(mastodon):
    """All your scheduled posts, the next one to go out first."""
    posts, seen, last_id = [], set(), None
    while len(posts) < 400:   # servers allow 300
        page = [p for p in mastodon.scheduled_statuses(max_id=last_id, limit=40) if str(p['id']) not in seen]
        if not page:
            break
        seen.update(str(p['id']) for p in page)
        posts += page
        last_id = page[-1]['id']
    return sorted(posts, key=lambda p: parse_time(p['scheduled_at']))


def scheduled_summary(post, now=None):
    """A scheduled post's line in the list."""
    params = post.get('params') or {}
    when = describe_when(post['scheduled_at'], now)
    parts = [f"{when[0].upper()}{when[1:]}: {' '.join((params.get('text') or '').split()) or 'no text'}"]
    if params.get('poll'):
        parts.append("Poll")
    if params.get('in_reply_to_id'):
        parts.append("Reply")
    if params.get('quoted_status_id'):
        parts.append("Quote")
    media = post.get('media_attachments') or params.get('media_ids') or []
    if media:
        parts.append(plural(len(media), "attachment"))
    who = {'unlisted': "Quiet public", 'private': "Followers only", 'direct': "Direct"}.get(params.get('visibility'))
    if who:
        parts.append(who)
    return ". ".join(parts) + "."
