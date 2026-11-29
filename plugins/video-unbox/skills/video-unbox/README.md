# video-unbox

Turn one product photo into a vertical unboxing film with real-looking hands, in the same style every time.

The film runs: logo card, clear bag pulled off the product, product shaken open and laid flat, close-up on the logos, zip, cuff, wide shot, logo card. It lasts 15 to 18 seconds and cuts on the music's beat.

## What it does and does not do

The script plans the work, checks takes and assembles the film. It does not generate images or video. You or your agent make those in a tool that accepts a first and a last frame, such as Google Flow.

## Requirements

Node 18 or newer and ffmpeg. The logo cards also need npx and Chrome. Run `sh scripts/setup-deps.sh --check`.

## Usage

```
node scripts/unbox.mjs init --slug shirt --photo shirt.jpg --type collar-zip \
  --title "track jacket" --features "white fabric, red collar" \
  --marks "club crest on the right of the image" --brand brand.json
node scripts/unbox.mjs plan shirt
# make the images and clips listed in .unbox/shirt/prompts.md
node scripts/unbox.mjs ingest shirt open download.zip
node scripts/unbox.mjs sheet shirt open
node scripts/unbox.mjs pick shirt open --take 2
node scripts/unbox.mjs assemble shirt --music chant.mp3
```

Six clips with two takes each cost 240 credits on Google Flow's Veo 3.1 Fast at the time of writing.

## Limits

Only garments are supported today. It has no shot of the back, because a model would invent one. AI video needs checking: expect to throw away some takes, and to listen to the final mix yourself.

The card font is Archivo, under the SIL Open Font License.
