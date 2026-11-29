---
name: video-unbox
description: "Turn one product photo into a 15 to 18 second vertical unboxing video with real-looking hands, always in the same style. Triggers: 'make an unboxing video', 'unbox this jacket', 'product unboxing reel', 'make the same unboxing video for this product', 'video of hands opening this product'. Plans every image and clip with tested prompts, checks each take for the usual AI faults, and assembles the chosen takes on the music's beat with a logo intro and end card."
license: MIT
compatibility: "Requires Node 18 or newer and ffmpeg. The intro and end cards also need npx and Chrome. Needs a video tool that takes a first and a last frame, used through a browser or its own command line. Writes only to .unbox/ in the folder it runs from. Tested on macOS."
metadata:
  author: itqanlab
  version: 1.0.0
  category: media
  short: "Unboxing videos from one product photo, same style every time"
  starter: "make an unboxing video of this jacket"
---

# Video Unbox

From one product photo to a finished vertical unboxing film: the product comes out of a clear bag, is shaken open and laid flat, then close-ups, then a logo card. The style stays the same across products because the shot order, prompts, timing and cards are fixed. Only the product changes.

The script plans, checks and assembles. It does not generate anything. You make the images and clips in a video tool, by driving it or by handing the prompts to a person.

Run `sh scripts/setup-deps.sh --check` once. It reports what is missing.

## The one rule that makes this work

Each image is made from the one before it, and each clip runs between two of those images:

```
photo -> master -> folded -> bagged
                -> chest, cuff
                -> zip-closed -> zip-open

clip open:   bagged -> folded
clip unfold: folded -> master
clip zip:    zip-closed -> zip-open
clip cuff:   cuff -> cuff
clip chest, wide: first frame only
```

Never skip a link and never write a new prompt for one stage from scratch. Start and end frames that differ by one thing are what stop the product from changing shape.

## Steps

1. **Look at the photo.** Note the cut (`--type`), everything the product must keep (`--features`) and every logo with its side of the image (`--marks`).

   | `--type` | Use for |
   |---|---|
   | `hooded-zip` | Hooded jacket with a full zip |
   | `collar-zip` | Track jacket with a stand-up collar and a full zip |
   | `quarter-zip` | Training top with a short chest zip |
   | `pullover` | No zip. The zip shot is left out |

   Write `--marks` from what is really in the photo, in the image's left and right. Never invent a logo.

2. **Create the run.**

   ```
   node scripts/unbox.mjs init --slug zamalek --photo photo.jpg --type collar-zip \
     --title "white track jacket" \
     --features "white fabric, red collar, thin red stripes down both sleeves" \
     --marks "red and white club crest on the right of the image" \
     --brand brand.json
   node scripts/unbox.mjs plan zamalek
   ```

   `plan` writes `.unbox/<slug>/prompts.md`, with every image and clip in order. Follow the file. The brand file is optional and is described in `references/brand.md`. Without one, the film has no cards.

3. **Make the images.** Two of each, using only the named reference. Check each against `references/checks.md` before going on. A bad `master` ruins everything after it. Images are usually free, so redo them until they are right.

4. **Make the clips.** Two takes of each, 8 seconds, 9:16, with the first and last frames from the plan. A clip costs real credits, so say the total before starting. For how to drive a specific tool, see `references/generators.md`.

5. **Bring the takes in and check them.**

   ```
   node scripts/unbox.mjs ingest zamalek open download.zip
   node scripts/unbox.mjs sheet zamalek open
   ```

   Read every frame of every sheet against `references/checks.md`. Ask of every action: could real hands do this to real cloth? Look at frames as large as a viewer will see them. Small thumbnails hide most faults. Do not pick a take because the first frames look good.

6. **Pick the takes.** `--cut` keeps only the good seconds. Use it to remove a fault.

   ```
   node scripts/unbox.mjs pick zamalek open --take 2
   node scripts/unbox.mjs pick zamalek unfold --take 1 --cut 0.4-2,5.9-7.9
   node scripts/unbox.mjs pick zamalek wide --take 1 --hold unfold
   ```

   The film ends on the last second of `wide`. `--hold unfold` ends on the last second of `unfold` instead, for when `wide` ends badly.

7. **Make the music,** if you want it: a chant or beat-led track of at least 16 seconds, from any music tool the user has.

8. **Assemble.**

   ```
   node scripts/unbox.mjs assemble zamalek --music chant.mp3
   ```

   It writes `.unbox/<slug>/renders/final.mp4` and a frame sheet. Read the sheet before showing anyone.

9. **Tell the truth about it.** Say which takes you used, what you cut out, what you did not check (no agent can hear the mix), and that the footage is AI-generated, so the user can label it where a platform requires that.

## Never

- Show a part of the product you have no photo of, such as the back or the lining, as if it were real. Ask for a photo, or leave that shot out. The plan has no back shot for this reason.
- Copy a reference video's trick when it breaks physics. A bag pulled off a held product is believable. A bag that empties from one small snip is not.
- Add a move that makes hands manipulate cloth in detail. Models cannot do it. These failed in testing: a palm pressing on a bag while it slides away, scissors cutting plastic, pulling a sleeve out from behind, stretching a cuff.
- Send a video to a client without the user's say-so.

## Updates

This skill is versioned. Its version is `metadata.version` in the header of this file. `CHANGELOG.md` in this folder lists what changed in each version, newest first.

To check for a newer version, open the address on the `Latest:` line of `CHANGELOG.md` and compare its top version with the installed one. If the newer one is ahead, read every entry between the two and tell the user what changed before anything is updated. A `Breaking` section means the user has to do something. To update, reinstall the skill from its source repository, the same way it was installed.
