# MastMuffin for Windows

MastMuffin is a Mastodon client that talks through your screen reader. It lets you read your Home feed, notifications, mentions and direct messages, follow conversations, post, reply, boost, favourite and bookmark, and play audio, YouTube and Suno links. It is the Windows version of MastMuffin for the BTSpeak, with the same keys wherever Windows allows.

Each feed is an ordinary Windows list, one post per item, so your screen reader (JAWS, NVDA and others) reads each post as you arrow to it and shows it on your braille display, just as in any other list. Short messages, such as "Boosted" or "Home loaded", come through your screen reader too, using Prism. New posts arrive live while MastMuffin is open, with a short sound so you know something came in.

## Getting Started

Run MastMuffin.exe, or "Start MastMuffin.bat" if you run it from the Python source.

### Logging In the First Time

1. MastMuffin asks for your Mastodon server, for example allovertheplace.ca. Type it and press Enter.
2. Your web browser opens at your server's own login page. Log in as you normally would, then choose Authorize.
3. The page says you are logged in. MastMuffin says "Logged in" and opens your Home feed. If MastMuffin's window stays behind the browser, press Alt+Tab to get to it.

MastMuffin remembers your login, so you only do this once. If you'd rather not use the browser, choose "Use an access token" and paste a token made in your Mastodon web settings, under Development.

To log in to a different account, open the MastMuffin menu with Alt and choose "Log in to another account".

### When MastMuffin Starts

MastMuffin fetches the newest 50 posts in your Home feed, which takes a couple of seconds, then your screen reader says the window and the Home list, and reads the newest post. If you're offline, you get the 50 newest posts saved last time. Use Up and Down Arrows to move between posts. Each post is read as you move to it, and moving on stops the reading straight away.

Each post ends with roughly when it was posted, such as "Posted 3 minutes ago", "Posted 2 hours ago" or, after four weeks, "Posted on October 21". For a boost it's when the original was posted, and for a notification such as a favourite, when it happened. The times are brought up to date every minute, but never on the post you're on, so your screen reader isn't made to read it again; it catches up once you move off it. C reads the post you're on with the time as of now.

## Feeds

Press a number to open a feed:

- 1: Home
- 2: Notifications
- 3: Mentions
- 4: Direct Messages
- 5: Sent, your own posts
- 6: Bookmarks
- 7: Favourites
- 8: Hashtags you follow, each in its own feed

Tab or Alt+Right Arrow goes to the next feed, and Shift+Tab or Alt+Left Arrow to the one before, in your order. After the last one, 7, it goes back round to 1, and before 1, to 7. From a thread, it goes from the feed you opened the thread in.

That's the usual order, and you can change it. Open a feed, then press Control+Shift+Up Arrow to move it one number nearer 1, or Control+Shift+Down Arrow to move it one number nearer 7. It swaps places with the feed that was there, and MastMuffin says both, for example "Direct Messages is now 3. Mentions is 4." Press it again to move the feed further. MastMuffin remembers the order; "Put the feeds back in their usual order" in the MastMuffin menu undoes it.

Every feed except Home is fetched fresh when you open it. Home is kept up to date live, and remembers your place: when you come back, you land on the post you were reading, and MastMuffin tells you how many newer posts arrived, for example "Home loaded. 3 newer posts above." Press Up Arrow to read them.

### Newest at the Top or Bottom

Feeds start with the newest post at the top. Press Control+R, or choose "Newest posts at the bottom" in the MastMuffin menu, to have them run the other way, oldest to newest, like a chat. Then Up Arrow goes to older posts and Down Arrow to newer ones, and Home and End swap too. You stay on the post you were reading, and MastMuffin remembers your choice. Threads always read from the first post at the top.

## Keys

Press F1 or H at any time for the full list.

| Key | What it does |
| --- | --- |
| 1 to 7 | Home, Notifications, Mentions, Direct Messages, Sent, Bookmarks, Favourites (the usual order) |
| Tab, Shift+Tab (or Alt+Right and Left Arrows) | The next feed, or the one before |
| Control+Shift+Up and Down Arrows | Move the feed you're in one number nearer 1, or nearer 7 |
| 8 | Hashtags you follow; open any hashtag; show hidden ones again |
| 9 | Your scheduled posts: Enter changes the time, Delete deletes one |
| a | Hashtags in the post: open, follow or unfollow, hide or show |
| Up and Down Arrows | Previous and next post; Down on the last post loads older ones |
| Page Up and Page Down | 10 posts up or down |
| Home and End | Top and bottom of the feed |
| Control+R | Newest posts at the top or the bottom |
| w | Where you are |
| c | Read the current post again |
| v | Read the whole post in a viewer; Escape closes it |
| i | Author's profile |
| u | Someone's posts: pick a person in the post, or Tab to the box and type @ and part of a name, then Up or Down Arrow and Enter |
| Shift+U | The same, starting in the box |
| t | Open the thread |
| Escape or Backspace | Close the thread |
| n | New post |
| r | Reply to everyone in the conversation |
| d | Direct message |
| q | Quote the post in a post of your own |
| p | New poll: question, answers, how long and multiple choice on one form |
| Control+Shift+Enter | Open the post's link in your browser |
| Shift+F10 or Applications | Menu of everything you can do with the post |
| Control+T | Translate the post into English; again to read it in a viewer |
| Enter, on a picture with no description | Gemini describes it, in a viewer; Escape closes it |
| o | Vote in the post's poll, or hear its results |
| e | Edit your post |
| Delete | Delete your post |
| f | Favourite, or remove it |
| b | Boost, or remove it |
| k | Bookmark, or remove it |
| l | Follow or unfollow someone in the post, or anyone by typing their handle |
| x | Hide or show boosts from someone you follow |
| Enter | Play audio, a YouTube link or a Suno song |
| Space | Pause or resume |
| s | Stop playing |
| m | What's playing and how far through |
| [ and ] | Back or forward 10 seconds |
| - and = | Volume down or up |
| Control+D | Download the picture, audio or YouTube sound to a file |
| g | Refresh the current feed |
| F1 or h | Help |
| Alt+F4 | Quit |

### Writing Posts

Posts are typed in an ordinary edit box. Enter sends, Shift+Enter starts a new line, and Escape cancels. Below the box it shows how many characters you have left.

Type @ and the start of a name, then Up and Down Arrows go through the people who match, and Tab puts the one you're on into your post.

When you reply or send a direct message, Tab from the box to the list of people in the conversation. Everyone starts ticked; arrow to anyone who asked to be left out and press Space to untick them, so their @name isn't added. A direct message needs at least one person ticked. The count of characters left includes the @names that will be added.

New posts, replies and quotes have a "Who can see it" combo box below the box you type in (Alt+W goes straight to it): Public; Quiet public, which anyone can see but is kept out of public timelines; Followers only; or Direct, which only the people mentioned see. A new post starts on the setting from your Mastodon preferences. A reply starts as private as the post you're replying to, or your own setting if that's more private. MastMuffin says which it was sent as, for example "Reply sent to followers only."

To attach pictures, video or sound to a new post, reply, direct message or quote, Tab to "Attach media" (or press Alt+M) and choose the file. MastMuffin then asks for a description of it for people who can't see or hear it. The attachments list shows what's attached, and "Remove attachment" (Alt+R) takes one off. Your server sets how many you can attach, usually 4 pictures, or 1 video or sound.

To schedule a post, use "When to post" (Alt+N), in the box where you type or on the new poll form. It starts on Now. Choose a time from it, such as "In 1 hour" or "Tomorrow morning", or choose "Another date and time", press Tab and type it: tomorrow 3 PM, Friday 9:30 AM, January 5 noon, or in 2 hours. MastMuffin says when it will go out. Your Mastodon server keeps the post and publishes it, so MastMuffin and your computer can be off. It has to be more than 5 minutes from now.

Press 9 for your scheduled posts, the next one first. Enter changes the time of the one you're on, Delete deletes it, and Escape closes the list. To change the words, delete it and write it again.

## Audio, YouTube and Suno

Press Enter on a post to play its audio or video attachment, an MP3 link in it, or a YouTube link in it. YouTube takes a few seconds to load; you can keep reading while it does, and MastMuffin says the video's title when it starts. Only the sound is played. Everything plays through Windows' own media player, so nothing extra needs installing.

Enter also plays a Suno song linked in a post, with the same keys to pause, stop, move and change the volume. It plays through Suno's own player, kept out of sight, which needs Microsoft Edge WebView2 (Windows 11 comes with it). Suno songs can't be downloaded with Control+D; Control+Shift+Enter opens the song in your browser.

To keep a copy of other audio, press Control+D. The Save box opens with a name filled in: an MP3 link's own name, the video's title for YouTube, or who posted it and when for an attached sound or video. An attached video is saved whole, picture and all. Change the name or folder if you like and press Enter. You can keep reading while it downloads, and MastMuffin says "Saved" when it's done. The Save box starts in the folder you saved to last, your Downloads folder the first time. If the post you're on has no audio, Control+D downloads whatever is playing. YouTube sound is saved as it comes, usually an .m4a file, which Windows' media player and most others play.

## Downloading Pictures

Press Control+D on a post with a picture. The Save box opens with a name filled in, made from who posted it and when; change the name or folder if you like and press Enter. MastMuffin says "Saved" when it's done. If the post has more than one picture, or has audio too, a list comes up first: each picture with its description, all the pictures, and the audio. "All pictures" asks for a folder and saves every one there, without replacing any files you already have.

## Describing Pictures

Press Enter on a post with a picture that has no description, and no audio to play. MastMuffin says "Describing the picture", and the description opens in a viewer you can read with speech or braille; Escape closes it. Press Enter again to read it again, or V to see it with the rest of the post. A post with several undescribed pictures gets a description of each.

The descriptions come from Gemini Nano, the AI that Google Chrome downloads to run on your own computer, so you need Google Chrome, on a computer that can run Gemini. MastMuffin starts a hidden copy of Chrome with its own settings; your own Chrome, its windows and its logins aren't touched. Nothing is sent anywhere: the picture is described on your computer. The first description takes about half a minute while Gemini loads, later ones about 10 seconds; the hidden Chrome closes after five idle minutes, and when you quit MastMuffin. AI descriptions can be wrong, so don't rely on them for anything important.

If your Chrome already has Gemini, MastMuffin uses that. If not, it offers to download it: about 4 gigabytes, once. You can keep reading while it downloads. MastMuffin says how far it's got every 10 percent, or whenever you press Enter on an undescribed picture, and describes the picture you asked about when it's done. Quitting MastMuffin stops the download. Chrome deletes Gemini when it hasn't been used for about a month or the disk is nearly full; MastMuffin then offers to download it again.

## Translating

Press Control+T on a post in another language. MastMuffin says "Translating...", then reads it in English, starting with the language it was in, for example "Translated from French: Hello everyone". Press Control+T again on the same post to open the translation in a viewer, to read line by line or in braille; Escape closes it. If the post is already in English, MastMuffin says so.

Translations come from Google Translate's free service, which needs no account. Google sometimes refuses for a while, so MastMuffin then tries Google's other address, and then MyMemory, another free service. The words of a post you translate, and nothing else, are sent to them, and only when you press Control+T. If your Mastodon server offers translation itself, MastMuffin uses that instead.

## Sounds

- a single soft ping for a new post in Home
- two notes going up for a mention
- three notes coming down for a direct message

If several things arrive at once, you hear only the most important one. Your own posts make no sound. The sounds are in the sounds folder, made by make_sounds.py.

## Updates

MastMuffin looks for a newer version each time it starts, and says nothing unless there is one. Then a box tells you what's new, with these buttons:

- Update now downloads it, installs it and starts MastMuffin again. You can keep reading while it downloads. Your login and settings are kept.
- Skip this version doesn't offer that one again.
- Not now, or Escape, asks again next time.

To look for yourself, choose "Check for updates" in the Help menu (Alt+H). To stop MastMuffin looking when it starts, untick "Check for updates when MastMuffin starts" there. "About MastMuffin" says which version you have. The check asks GitHub, where MastMuffin is published, for the newest version, and sends nothing about you or your account.

## Troubleshooting

If MastMuffin says "Your saved login no longer works", the login box opens again.

If you're offline, MastMuffin still opens and shows the posts it saved last time, and says "Could not refresh. Showing saved posts." when you open a feed.

## Files

Your login and saved posts are kept in the MastMuffin folder inside your AppData\Roaming folder (type %APPDATA%\MastMuffin in the Run box to open it). To log out completely, delete config.json there.

The hidden Chrome used for picture descriptions keeps its settings in %LOCALAPPDATA%\MastMuffin\Gemini. Its OptGuideOnDeviceModel folder is Gemini itself, about 4 gigabytes, or a link to your Chrome's copy if it had one.

## Running From Source

Install Python 3.11 or later, then `pip install -r requirements.txt`, and run "Start MastMuffin.bat". To build the exe: `pyinstaller --noconfirm mastmuffin.spec`.
