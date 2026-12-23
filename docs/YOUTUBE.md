# Upload to YouTube

Seekframe can upload finished videos straight to your channel, with the title, description, tags and *Made for Kids* setting
from a `metadata.txt` file. It uses the free **YouTube Data API** with **your own** Google Cloud project, so nothing goes
through anyone else's server and your password is only ever typed on Google's own page.

> **Important:** until your Google Cloud project passes YouTube's API audit, YouTube keeps every video uploaded through the
> API **Private** (it cannot be made public later). Use it to upload private drafts, or apply for the audit (below).

## One-time setup (about 10 minutes, free)

1. Open [Google Cloud console](https://console.cloud.google.com/) and create a project (or use an existing one).
2. **APIs & Services → Library → YouTube Data API v3 → Enable.**
3. **Google Auth Platform → Get started:** app name `Seekframe`, your support email, audience **External**, your contact
   email, agree to the policy, **Create**.
4. **Audience → Test users → Add users:** the Google account(s) that own the channels you upload to.
5. **Clients → Create client → Desktop app**, name it, **Create**, then **Download JSON** and save it as
   `%USERPROFILE%\.shadow_youtube_client.json`. Keep this file private.

While the app is in *Testing*, a sign-in lasts 7 days. Publishing the app (*Audience → Publish app*; Google asks for a
homepage and a privacy policy link first) makes it last; Google then shows an "unverified app" screen at sign-in until
the app is verified - choose *Advanced → Go to Seekframe*.

## Use it

![The YouTube... dialog with a song video and its Short](screenshot_youtube.png)

1. Render your scenes as usual.
2. Press **YouTube...** (next to *Open log*). The dialog lists the videos you just rendered for the selected rows (or all
   rows). **Add video...** picks any other mp4.
3. **Sign in...** once per channel: Google's page opens in your browser, you pick the account and allow *upload videos*,
   *see your channel* and *manage your YouTube account* (3.38: `youtube.force-ssl`, needed for captions and playlists).
   A channel signed in before 3.38 still uploads; the dialog then says to **Sign in...** again to add captions and playlists. Seekframe keeps only a refresh token in `%USERPROFILE%\.shadow_youtube_tokens.json`.
4. Choose the channel, check the titles, press **Upload**. Privacy is **Private** by default. Double-click a finished row
   (or **Open in Studio**) to check it in YouTube Studio, then schedule or publish it there.
5. Checkboxes: **Altered or synthetic (AI) content** (set from `AI:` in metadata.txt), **Set thumbnail** and **Schedule**
   (the *Publish* column shows the `PUBLISH:` time in your PC's time zone; a time already past uploads without a schedule).
   A thumbnail YouTube refuses (custom thumbnails need a [verified channel](https://www.youtube.com/verify)) never stops the upload:
   the row says *no thumbnail* and why.
6. 3.38: **Upload captions** sends `<video>.srt` next to the mp4 (`<video>_shorts.srt` for the Short; Seekframe writes it
   with every narrated render) as **English** captions, and **Add to playlist** puts the video into the playlist named by
   `PLAYLIST:`. 3.40: `<video>.ar.srt` (`<video>_shorts.ar.srt` for the Short) goes up as a second, **Arabic** track
   (language `ar`) next to the English one; a missing file is skipped. The *Language / captions / playlist* column shows what each row will get. Neither ever stops the upload:
   a missing playlist or a refused caption shows on the row.

To remove Seekframe's access: [myaccount.google.com/permissions](https://myaccount.google.com/permissions) → Seekframe → Remove.

## metadata.txt

Put it next to the video or next to the scene. A `=== ... SHORT ... ===` section is used for `*_shorts.mp4`, any other
`=== ... ===` section (or a file without sections) for the normal video:

```
=== FULL VIDEO ===
TITLE: Don't Stop the Car – Synthwave Road Trip Song
DESCRIPTION:
Windows down, the night is ours.

0:00 Intro
0:16 Verse 1
TAGS: synthwave, road trip song, night drive music
AUDIENCE: Made for Kids = NO

=== SHORT ===
TITLE: Don't Stop the Car #shorts
DESCRIPTION:
The chorus - full song on the channel.
TAGS: synthwave, shorts
AUDIENCE: Made for Kids = NO
```

Optional fields:

| Field | What it does |
|---|---|
| `CATEGORY:` | music, education, science, entertainment, film or a number (default music) |
| `PRIVACY:` | private, unlisted or public |
| `AI: yes` / `AI: no` | YouTube's *altered or synthetic content* label (`status.containsSyntheticMedia`). Without it the dialog's checkbox decides (off by default) |
| `THUMBNAIL: cover.jpg` | the thumbnail image, relative to metadata.txt (JPG/PNG, up to 2 MB). It must be in the folder of metadata.txt or of the video (3.55). Without it Seekframe uses `<video>_thumb.jpg` next to the video (saved when the scene sets `window.THUMBNAIL_T`). Shorts get one only from this field |
| `CHANNEL: Bright Questions` | 3.39: the channel this episode is for. In the metadata.txt **next to the scene** it also decides where the render goes: `<Save to>\<channel>\<scene name>\` (instead of the Folder / Auto choice), the `-short` scene's Short lands in the same folder, and the scene's `<name>_thumb_v*.jpg` + this metadata.txt are copied next to the videos. The YouTube dialog and `shadow_upload` then choose that channel (matched by title to a signed-in one; a channel that is not signed in is named in a warning). Write it once at the top: the Short section takes it too |
| `LANGUAGE: ar` | the video's language and its audio language (`defaultLanguage` + `defaultAudioLanguage`; a code like `en`, `ar`, `en-US`). Default `en` |
| `PLAYLIST: Space Questions` | adds the video to the channel's playlist with that title (any case). The playlist must exist (create it in YouTube Studio); Seekframe never creates one |
| `PUBLISH:` | schedules the video when it holds a date **and** a time: `Thu 19 Nov 2026, 5:00 AM Sydney time`, `2026-11-25 05:00`, `2026-11-25T05:00+11:00`, `19 Nov 2026 9 pm UTC`. Zone words: Sydney, Melbourne, Baghdad, London, New York, UTC; none = this PC's zone. A Short's `PUBLISH: same time as the full video` takes the full video's time. Text without a date (`5:00 AM Sydney time`) is ignored, shown as *(not a date)* |

Without a metadata.txt the title is made from the file name.
YouTube's limits are applied: title 100 characters, description 5000 bytes, tags 500 characters.

## Schedule and upload warnings

3.59: Seekframe writes each upload to `%USERPROFILE%\.shadow_uploads.json` (file, video id, channel, title, publish time;
older uploads are read from `shadow.log` once). The dialog warns when the file was already uploaded, the title is already
on the channel, or the publish time is taken or has passed, and asks before uploading anyway. **Use the next free time**
takes the channel's next free slot for this upload only. The dialog (and the MCP upload preview) reads the channel first
when the last reading is over 10 minutes old.

The **Schedule** page reads your channels with `channels.list`, `playlistItems.list` and `videos.list` (1 unit each, a few
per channel) and keeps that reading in `%USERPROFILE%\.shadow_schedule.json` for at most 30 days.

## From Claude (MCP)

Claude can upload through Seekframe's MCP server ([MCP.md](MCP.md)): `shadow_upload_preview` shows what would be sent,
and `shadow_upload` uploads it after you say yes. In the Assistant panel the upload always asks for **Allow once**.

## Command line

```
python youtube.py signin
python youtube.py channels
python youtube.py upload "D:\Videos\Music\song\song.mp4" --meta metadata.txt --channel "Moon Shift" --privacy private
python youtube.py upload song.mp4 --ai yes --thumbnail cover.jpg --publish "2026-11-25 05:00 Sydney"
```

## The API audit (to upload public videos)

Apply with Google's [YouTube API Services audit and quota extension form](https://support.google.com/youtube/contact/yt_api_form),
with a short screen recording of the sign-in and an upload. Until it is approved, uploads stay Private - a scheduled video
then stays Private at its time too.

## Quota

The API has a free daily quota (10,000 units by default); an upload costs about 1,600 units, so roughly 6 uploads a day; setting a thumbnail costs 50 more.

## Privacy

What Seekframe stores and sends: [PRIVACY.md](PRIVACY.md).
