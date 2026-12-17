# LyricPop 🎤

AI that puts pop-up lyrics on your TikTok clips, running free on GitHub Actions.

**Demucs** splits the vocals from the beat → **Whisper** hears the words and their timing → **ffmpeg** burns big pop-up words into the video, one at a time.

## Set it up (once)

1. On github.com, create a new repository named `LyricPop`. It can be private.
2. Unzip `LyricPop.zip` on your Mac.
   The `.github` folder is hidden in Finder. Press **Cmd + Shift + .** (period) to show it.
3. In the repo, click **Add file → Upload files**. Drag in **everything** from the unzipped folder, `.github` included, then commit.

## Make a lyric video

1. Upload your clip into the `input/` folder (Add file → Upload files, then put `input/` in front of the name).
   - Uploading in the browser works for files up to **25 MB**. For bigger files (up to 100 MB), use GitHub Desktop.
2. Open the **Actions** tab. "Make lyric video" starts by itself. The first run takes about 10 minutes because it downloads the AI models. After that, it's faster.
3. When it shows a green tick, open the run and download **lyric-videos** at the bottom. Inside you'll find:
   - `yourclip_lyrics.mp4`: the finished video ✅
   - `yourclip.words.json`: every word with its timing
   - `yourclip.ass`: the subtitle file

## The AI misheard a word?

1. Open `yourclip.words.json` and fix the words. Only change the text between the quotes after `"word"`, and leave the times alone.
2. Upload it into `input/` with the same name as the video (`yourclip.words.json`).
3. The video renders again with your words, and the AI step is skipped.

**Tip:** to help the AI guess better, upload `input/yourclip.lyrics.txt` with the lyrics you know (rough is fine). Whisper uses it as a hint.

## Redo a video

Actions tab → Make lyric video → **Run workflow**. Type the video's file name, or leave the box empty to redo all of them.

## Change the look: `config.json`

| setting | what it does |
|---|---|
| `font_size` | word size as a share of the video height (0.11 = 11%) |
| `position_y` | how far down the screen (0.5 = middle, 0.62 = a bit lower) |
| `text_color` / `outline_color` | hex colours, e.g. `"#FFFFFF"` |
| `uppercase` | `true` = ALL CAPS |
| `pop_scale` | how big the bounce gets (1.18 = 18% overshoot) |
| `pop_in_ms` / `settle_ms` | speed of the pop and the settle |
| `max_hold` | how long (in seconds) a word stays on screen during a gap |
| `whisper_model` | `small` = faster, `medium` = default, `large-v3` = best but slow |
| `language` | `null` = auto, or `"en"` / `"nl"` to force a language |
| `separate_vocals` | `true` = split vocals from the beat first (better results on loud tracks) |

Changing `config.json` re-renders every video in `input/`.

To use a different font, put the `.ttf` file in `fonts/` and set `"font"` to the font's name.

Font: Anton (SIL Open Font License, see `fonts/OFL.txt`).
