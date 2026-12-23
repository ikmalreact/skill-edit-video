---
name: edit-video
description: Edit a talking-head phone video into a finished 9:16 TikTok or Reels video. Cuts pauses and bad takes, adds captions, a title and stickers, then exports. Use whenever the user mentions a video in this folder, says "edit video", "potong pause", "letak caption", "tukar caption", or asks for a change to an edit.
---

# Edit a talking-head video

The user is a beginner and may write in Malay, English or both. Reply in their language, in short plain sentences. Never show them code or JSON. Run every command yourself, from this project folder.

Everything goes through one script: `uv run kit/kit.py <command>`. Don't write your own ffmpeg commands or install other tools.

## First time on a laptop

Run `uv --version`. If it is missing, tell the user you need to install one free tool called uv, and after they agree:

- Mac: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

If `uv` is still not found after that, use the full path: `~/.local/bin/uv` (Windows: `$env:USERPROFILE\.local\bin\uv.exe`).

Then run `uv run kit/kit.py check`, with your command tool's time limit set to 10 minutes, or in the background: the first run downloads about 2 GB. It ends with `READY`.

## Steps for every video

1. **Find the video** in `video/`. If there are several and the user did not name one, ask which. Read `gaya-saya.md` for their saved style.
2. **Listen:** `uv run kit/kit.py start "video/NAME.mov"`. It takes about as long as the video itself, more on a slow laptop. Read the transcript it prints and look at `work/NAME/look.jpg`.
3. **Edit `work/NAME/edit.json`** (fields below):
   - Product or shirt text reads backwards in the picture? Set `flip` to true.
   - Same line said twice? Put the worse take in `drop`. Usually the last complete take is the good one. Also drop false starts and "eh salah".
   - Correct every caption. The speech tool mishears brand names and Malay/English mixes, so fix names from the product in the picture and from `gaya-saya.md`. If you can't read the name, ask the user. Captions must match what is said: never shorten, swap or remove the speaker's words ("cumanya" stays "cumanya"), only fix spelling. If a Malay word is just the English word respelled, use English: click, check, hormone, office.
   - 3 to 5 words for each caption, 44 letters at most. Two lines is fine. Don't end one on half a thought. If you split or join captions, take the times from `work/NAME/words.json` (start, end, word).
   - Write one title for the hook, 2 to 6 words. While the title is up there are no captions: delete the ones in that time and let the title say it, or end the title where the first caption starts.
   - Choose `caption_y` from the picture: 1190 (chest) if hands are empty there, about 420 (above the head) if a product is held at chest height.
4. **Storyboard:** `uv run kit/kit.py storyboard work/NAME/edit.json`, then look at every picture it names (`storyboard1.jpg`, `storyboard2.jpg`) yourself. There is one picture for each caption, in order. Too small to judge? `uv run kit/kit.py frame work/NAME/edit.json 12.5` makes one full-size picture of second 12.5. Fix and repeat until: no words on the face or the product, nothing important in the red areas (app buttons), spelling right, "Checks: all good". The checks cannot see faces or products, only you can.
5. **Show the user** the storyboard, say in two or three lines what you cut and changed, and ask if it is OK. **Never render before they say OK.**
6. **Render:** `uv run kit/kit.py render work/NAME/edit.json` (allow 10 minutes). It saves a new version in `siap/` and never overwrites an old one.
7. **Verify:** `uv run kit/kit.py verify "siap/NAME v1.mp4"`. Loudness and Ending must say PASS, and no sentence may be missing or repeated. The speech tool may still mishear names here, that is not a fault in the video. Then tell the user the file is ready and where it is.

## When they ask for a change

Change only what they asked for and keep everything else. Small text change: edit, storyboard, OK, render. If they like something new ("caption besar macam ni cantik"), offer to save it in `gaya-saya.md` so the next video starts with it.

## edit.json

All times are seconds in the **raw** video, the same times as in the transcript. The script works out the cuts and the speed.

| Field | Meaning |
|---|---|
| `flip` | true mirrors the picture |
| `speed` | 1.1 is normal. 1.0 to 1.2 |
| `light` | 0 is off, 0.05 to 0.15 brightens a dark video |
| `style` | `clean`, `bold`, `cute` or `elegant` (caption in a coloured box) |
| `color` | the brand colour, used for boxes and highlighted words |
| `caption_y` | height of all captions, 310 to 1340 (the screen is 1080 x 1920) |
| `drop` | `[[start, end, "why"]]` takes to remove |
| `titles` | `{"s", "e", "big", "small", "hi", "y", "size"}`; only `s`, `e`, `big` are needed. `small` is a label above it. `y` is the TOP of the title in pixels (normal 260, not under 200), `size` is the letter height (normal 84 to 112). If it reaches the face, make `size` smaller or use fewer words |
| `captions` | `{"s", "e", "text", "hi", "y"}`; `hi` is the word to colour, `y` moves one caption only |
| `stickers` | `{"s", "e", "file", "x", "y", "w", "tilt"}`; a picture from `gambar/`, x and y are its middle. PNG with no background looks best |
| `keep` | made by the script from the sound. Leave it alone, unless a word is cut short: then make that part 0.1 longer |

## What this kit does not do

Cutting the person out of the background, words behind the head, video clips on top (b-roll), music and animated scenes. Say so plainly, and don't try to build them in class.

## If something goes wrong

- `PROBLEM: ...` says what is wrong. Fix that and run again.
- Slow laptop or failed download: add `--model small` to `check`, `start` and `verify`. It is a smaller download but mishears more, so read the captions more carefully.
- `start` says the edit already exists: keep it. Use `--again` only if the user wants to start over, because it replaces their edit.
- Video mostly in English: add `--lang en` to `start` and `verify`.

## Honesty

Don't add claims the speaker did not make, especially health claims. If the speaker makes a health or price claim, remind the user once to check that it is allowed.
