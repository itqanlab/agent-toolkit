#!/usr/bin/env node
// unbox.mjs: plan, check and assemble a product unboxing video.
//
// It does not generate anything itself. It writes the images and clips to make,
// in order, with the prompts. A person or an agent makes them in a video tool.
// It then checks the takes and assembles the chosen ones on the music's beat.
//
//   unbox.mjs init --slug S --photo P --type T --title "..." --features "..." --marks "..." [--brand B] [--surface "..."]
//   unbox.mjs plan S
//   unbox.mjs ingest S <clip> <file.zip | a.mp4 [b.mp4]>
//   unbox.mjs sheet S <clip> [--fps 2]
//   unbox.mjs pick S <clip> --take N [--cut 0.5-2.6,4-6.5] [--hold unfold]
//   unbox.mjs status S
//   unbox.mjs assemble S [--music file]

import { execFileSync, spawnSync } from 'node:child_process';
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { inflateRawSync } from 'node:zlib';

const SKILL_ROOT = resolve(dirname(realpathSync(fileURLToPath(import.meta.url))), '..');
const HOME = process.env.UNBOX_HOME || '.unbox';
const FPS = 30;
const INTRO = 1.78;
const OUTRO = 2.6;

export const TYPES = {
  'hooded-zip': { top: 'hood', flat: 'the hood spread flat above the collar and fully visible', fold: 'hood laid flat and smooth above the collar with its natural rounded shape', neck: 'the opening of the hood at the top of the frame and the top of the center zip with its pull tab in the middle', zip: 'full', still: 'The hood stays still and attached.' },
  'collar-zip': { top: 'collar', flat: 'the stand-up collar neat and visible at the top', fold: 'stand-up collar neat at the top', neck: 'the stand-up collar at the top of the frame and the top of the center zip with its pull tab in the middle', zip: 'full', still: 'The collar stays in place.' },
  'quarter-zip': { top: 'collar', flat: 'the stand-up collar neat and visible at the top', fold: 'stand-up collar neat at the top', neck: 'the stand-up collar at the top of the frame and the short chest zip with its pull tab', zip: 'short', still: 'The collar stays in place.' },
  pullover: { top: 'neckline', flat: 'the neckline neat and visible at the top', fold: 'neckline neat at the top', neck: '', zip: 'none', still: '' },
};

// Slot lengths come from the first film made this way. Beat snapping adjusts them.
// Windows are the part of each 8 second take that usually works. Override with --cut after looking.
export const CLIPS = {
  open: { slot: 3.9, window: [[0, 7.3]], ambient: true },
  unfold: { slot: 2.73, window: [[0.4, 2.0], [5.9, 7.9]] },
  chest: { slot: 1.92, window: [[0.7, 3.6]] },
  zip: { slot: 1.81, window: [[2.6, 3.6], [7.25, 7.93]], needsZip: true },
  cuff: { slot: 1.31, window: [[4.4, 6.4]] },
  wide: { slot: 1.0, window: [[0.8, 2.2]] },
};
const PULSES = [[1.12, 0.41], [1.04, 0.41], [1.0, 0.42]];

const die = (m) => { console.error(`unbox: ${m}`); process.exit(1); };
const need = (bin, hint) => { if (spawnSync(bin, ['--version'], { stdio: 'ignore' }).error && spawnSync(bin, ['-version'], { stdio: 'ignore' }).error) die(`${bin} is not installed. ${hint}`); };
const dirOf = (slug) => join(HOME, slug);
const load = (slug) => { const f = join(dirOf(slug), 'run.json'); if (!existsSync(f)) die(`no run called "${slug}". Start with: unbox.mjs init --slug ${slug} ...`); return JSON.parse(readFileSync(f, 'utf8')); };
const save = (r) => writeFileSync(join(dirOf(r.slug), 'run.json'), `${JSON.stringify(r, null, 2)}\n`);
const ff = (args) => execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', ...args], { stdio: ['ignore', 'ignore', 'inherit'] });
const probe = (f) => Number(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f]).toString().trim());

function flags(argv) {
  const out = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) { out[argv[i].slice(2)] = argv[i + 1]; i++; } else out._.push(argv[i]);
  }
  return out;
}

export function activeClips(type) {
  return Object.keys(CLIPS).filter((c) => !(CLIPS[c].needsZip && TYPES[type].zip === 'none'));
}

// The chain matters: each image is made from the one before it, so shape and place match between clips.
export function stills(r) {
  const t = TYPES[r.type]; const keep = `${r.features}. ${r.marks}`;
  const list = [
    { id: 'master', from: 'the original product photo', ratio: '9:16', prompt: `Exact top-down overhead product photo, camera straight down. ${r.surface} fills the entire frame edge to edge, no table edge visible. The exact product from the reference image is laid out perfectly flat, front facing up, fully closed, ${t.flat}, both sleeves spread out and angled down at the sides, the whole product filling about 85 percent of the frame width and centered. Keep it identical to the reference: ${keep}. Remove any hang tag completely. At the very top edge, partly cropped: two small succulents in grey pots in the left corner and a beige ceramic ring vase in the right corner. Soft even bright daylight, realistic phone photo, sharp. Vertical 9:16. No hands, no people, no plastic, no added text.` },
    { id: 'folded', from: 'master', ratio: '9:16', prompt: `Same exact table, same props in the same places, same top-down camera and same light as the reference. The same exact product, neatly folded the way a shop folds it: front facing up, fully closed, ${t.fold}, and both sleeves folded straight behind the back so the body forms a clean flat rectangle, with a thin strip of the sleeves visible at each side. It is flat and thin, not padded. It keeps the same colors and details: ${keep}. Centered, filling about 70 percent of the frame width. No hands, no plastic, no added text.` },
    { id: 'bagged', from: 'folded', ratio: '9:16', prompt: `The same exact photo, same table, same props, same camera, and the same folded product in the same place with the same shape, colors and details. Only one change: the folded product is inside a thin crystal clear plastic shop bag that is open at the top. The mouth of the bag is open and unsealed, and the ${t.top} and the top of the shoulders stick out through the open top of the bag. The rest of the product is inside the clear plastic, which lies flat on it with a few fine soft wrinkles and small glossy reflections. The closed bottom edge and both side edges of the bag are visible around the product, with a little loose plastic below the bottom edge. The plastic is perfectly transparent so the colors stay rich and these stay sharp: ${r.marks}. No hands, no scissors, no added text.` },
    { id: 'chest', from: 'master', ratio: '9:16', prompt: `Extreme close-up of the same exact product lying flat, camera straight down, vertical 9:16. Only the chest fills the whole frame edge to edge, from just below the ${t.top} at the very top to the middle of the stomach at the bottom. Large, sharp, correct and identical to the reference: ${r.marks}. Crisp fabric texture with fine natural creases. Soft even daylight, realistic phone photo, no table visible. No hands, no added text.` },
    { id: 'cuff', from: 'master', ratio: '9:16', prompt: `Close-up of the same exact product lying flat, camera straight down, vertical 9:16. The frame is filled by one lower sleeve only, running from the top of the frame down to its elastic cuff in the lower third of the frame, identical to the reference in color and material. A little of the body at the right edge. Soft even daylight, realistic phone photo, sharp fabric detail, no table visible. No hands, no added text.` },
  ];
  if (t.zip !== 'none') {
    const stop = t.zip === 'full' ? 'in the middle of the frame, on the chest' : 'at the bottom end of the short zip';
    const closed = t.zip === 'full' ? 'Below the slider the zip is still fully closed in a straight line.' : 'The zip stops there, where the short zip ends.';
    list.splice(4, 0,
      { id: 'zip-closed', from: 'master', ratio: '9:16', prompt: `Close-up of the same exact product lying flat, camera straight down, vertical 9:16. The frame is filled by the top of it: ${t.neck}, fully zipped up to the neck. Identical to the reference: ${keep}. Soft even daylight, realistic phone photo, sharp, no table visible. No hands, no added text.` },
      { id: 'zip-open', from: 'zip-closed', ratio: '9:16', prompt: `The same exact photo, same framing, same camera, same product, same position of every logo. Only one change: the zip is now partly undone. The zip slider has moved down and now sits ${stop}. From the neck down to the slider the two sides are parted into a narrow V, with the zipper teeth clearly visible along both edges of the V, and a little plain inner lining visible inside the V. ${closed} The two sides lie naturally with soft folds. Realistic physics of a real zip. No hands, no added seams, no added text.` });
  }
  return list;
}

// Every action here is something real hands can do to real cloth. Moves that broke physics were removed:
// a palm on a bag while it slides away, sleeves pulled out from behind, a cuff stretched wide.
export const HANDS = 'adult male hands with light tan skin, short clean nails and short dark hair on bare forearms, no sleeves, no watch';

export function clips(r) {
  const t = TYPES[r.type]; const NO = 'Avoid: a third hand, extra fingers, sleeves on the arms, changing logos, morphing fabric, camera movement, text on screen.';
  const base = `Locked-off top-down camera, the camera never moves. A real unboxing filmed on a phone, every step physically possible. Exactly two ${HANDS}.`;
  const all = {
    open: { start: 'bagged', end: 'folded', prompt: `${base} The product starts in a clear plastic bag that is open at the top, with its ${t.top} sticking out of the open top. One hand enters from the top of the frame and pinches the ${t.top}, holding the product still on the table. The other hand enters from the bottom, grips the bottom edge of the bag and pulls the bag straight down toward the bottom of the frame in one smooth steady movement. The plastic stays in one piece and slides down off the product from the top downward, and the bag leaves the frame at the bottom. The product stays in the same place and folded the same way the whole time. No hand ever presses on top of the plastic. Then both hands leave and the shot ends exactly on the final frame. Natural realistic motion, five fingers on each hand. Audio: only plastic crinkling, no music, no voice. ${NO} Avoid scissors, plastic vanishing or passing through a hand, and the product changing shape.` },
    unfold: { start: 'folded', end: 'master', prompt: `${base} The hands enter from the sides, grip the folded product by its two shoulders and lift it straight up off the table toward the camera. As it rises the folds fall open and both sleeves drop down on their own at the same time. The hands give it one quick firm shake so the whole product hangs open, then lower it and lay it down flat on the table with both sleeves spread out at the sides. The hands let go and leave the frame, and the shot ends exactly on the final frame. Fast, natural, confident motion. Five fingers on each hand. Audio: only one fabric whoosh and soft fabric sounds, no music, no voice. ${NO} Avoid one sleeve pulled across the chest, sleeves appearing from nowhere, and the product inflating or changing size.` },
    chest: { start: 'chest', end: '', prompt: `Locked-off top-down camera, the camera never moves. A real unboxing filmed on a phone. One of the ${HANDS}. The hand enters from the bottom and smooths the chest with an open palm, sliding slowly over the fabric, brushing just under the logos and pressing the fabric flat, then a second pass near the bottom edge. The hand never covers a logo for long. Every logo stays sharp, correct and unchanged. Natural realistic motion, five fingers. Audio: only soft fabric rustle, no music, no voice. ${NO}` },
    zip: { start: 'zip-closed', end: 'zip-open', prompt: `${base} One hand holds the top still at the neck. The other enters from the bottom, pinches the small zip pull between thumb and index finger and pulls it straight down in one smooth continuous movement. The zipper teeth separate only above the slider as it travels, and the two sides part into a narrow V. Below the slider the zip stays closed the whole time. The slider only moves downward, never back up. Then both hands leave the frame and the shot ends exactly on the final frame. ${t.still} Every logo stays in place and unchanged. Natural realistic motion, five fingers on each hand. Audio: only one clean zipper sound, no music, no voice. ${NO} Avoid the product flying open, a lining that changes color, and new seams.` },
    cuff: { start: 'cuff', end: 'cuff', prompt: `Locked-off top-down close-up, the camera never moves. A real product video filmed on a phone. One of the ${HANDS}. The hand enters from the bottom. The thumb rests on the ribbed cuff and slides slowly from one side of the cuff to the other, pressing lightly on the ribbing, to show the knit. The cuff stays flat on the table and keeps exactly its shape and width the whole time. It is never stretched, lifted, opened or pulled. Then the hand leaves the frame and the shot ends exactly on the final frame. Natural realistic motion, five fingers. Audio: only a very soft fabric sound, no music, no voice. Avoid: stretching, a second hand, extra fingers, sleeves on the arm, the cuff changing shape, morphing fabric, camera movement, text on screen.` },
    wide: { start: 'master', end: '', prompt: `${base} The whole product lies flat on the table. The hands enter from the bottom, grip the hem and gently tug it straight, smooth the two sleeves with quick light strokes, then leave the frame completely. It rests perfectly still for the last second. Every color and logo stays correct. Natural realistic motion, five fingers on each hand. Audio: only soft fabric, no music, no voice. ${NO} Avoid any face or body entering the frame.` },
  };
  return activeClips(r.type).map((id) => ({ id, ...all[id] }));
}

// Read the zip directly. Video tools put characters in file names that unzip cannot write to disk.
export function mp4sInZip(file) {
  const z = readFileSync(file); let e = z.length - 22;
  while (e >= 0 && z.readUInt32LE(e) !== 0x06054b50) e--;
  if (e < 0) die(`not a zip file: ${file}`);
  const count = z.readUInt16LE(e + 10); let p = z.readUInt32LE(e + 16); const out = [];
  for (let i = 0; i < count; i++) {
    if (z.readUInt32LE(p) !== 0x02014b50) die(`damaged zip file: ${file}`);
    const method = z.readUInt16LE(p + 10); const size = z.readUInt32LE(p + 20); const nameLen = z.readUInt16LE(p + 28); const extra = z.readUInt16LE(p + 30); const note = z.readUInt16LE(p + 32); const head = z.readUInt32LE(p + 42);
    const name = z.subarray(p + 46, p + 46 + nameLen).toString('latin1');
    if (name.toLowerCase().endsWith('.mp4')) {
      const start = head + 30 + z.readUInt16LE(head + 26) + z.readUInt16LE(head + 28); const body = z.subarray(start, start + size);
      out.push({ name, data: method === 0 ? Buffer.from(body) : inflateRawSync(body) });
    }
    p += 46 + nameLen + extra + note;
  }
  return out.sort((x, y) => (x.name < y.name ? -1 : 1)).map((x) => x.data);
}

function cmdInit(a) {
  for (const k of ['slug', 'photo', 'type', 'title', 'features', 'marks']) if (!a[k]) die(`init needs --${k}`);
  if (!TYPES[a.type]) die(`--type must be one of: ${Object.keys(TYPES).join(', ')}`);
  if (!existsSync(a.photo)) die(`photo not found: ${a.photo}`);
  const dir = dirOf(a.slug);
  for (const d of ['refs', 'clips', 'sheets', 'renders', 'cards']) mkdirSync(join(dir, d), { recursive: true });
  const photo = `refs/product${extname(a.photo).toLowerCase()}`; copyFileSync(a.photo, join(dir, photo));
  const brand = { logo: '', slogan: [], accent: '#A3161D', background: '#FFFFFF', ink: '#000000', qr: '' };
  if (a.brand) {
    if (!existsSync(a.brand)) die(`brand file not found: ${a.brand}`);
    const b = JSON.parse(readFileSync(a.brand, 'utf8')); Object.assign(brand, b);
    for (const k of ['logo', 'qr']) if (b[k]) {
      const src = resolve(dirname(a.brand), b[k]); if (!existsSync(src)) die(`brand ${k} not found: ${src}`);
      brand[k] = `refs/${k}${extname(src).toLowerCase()}`; copyFileSync(src, join(dir, brand[k]));
    }
  }
  save({ slug: a.slug, title: a.title, type: a.type, features: a.features, marks: a.marks, surface: a.surface || 'A flat matte warm light-grey tabletop', photo, brand, takes: {}, picks: {} });
  console.log(`run created: ${dir}\nnext: unbox.mjs plan ${a.slug}`);
}

function cmdPlan(slug) {
  const r = load(slug); const S = stills(r); const C = clips(r);
  let md = `# ${r.title}: what to make\n\nMake everything in this order. Each image uses the named image as its only reference.\n\n## Images (free in most tools)\n`;
  S.forEach((s, i) => { md += `\n### ${i + 1}. ${s.id}\nReference: ${s.from}. Ratio ${s.ratio}. Make two, keep the better.\n\n${s.prompt}\n`; });
  md += '\n## Clips (8 seconds, 9:16, two takes each)\n';
  C.forEach((c, i) => { md += `\n### ${i + 1}. ${c.id}\nFirst frame: ${c.start}. Last frame: ${c.end || 'none'}.\n\n${c.prompt}\n\nThen: unbox.mjs ingest ${slug} ${c.id} <zip or mp4s>\n`; });
  md += `\n## Music\nOptional. A stadium or street chant, or any beat-led track, at least 16 seconds. Pass it to assemble with --music.\n`;
  const f = join(dirOf(slug), 'prompts.md'); writeFileSync(f, md);
  console.log(`${S.length} images and ${C.length} clips (${C.length * 2} takes).\nprompts: ${f}`);
}

function cmdIngest(slug, clip, files) {
  const r = load(slug); if (!activeClips(r.type).includes(clip)) die(`clip must be one of: ${activeClips(r.type).join(', ')}`);
  if (!files.length) die('give a zip or one or more mp4 files');
  const dir = dirOf(slug); r.takes[clip] ||= []; const found = [];
  for (const f of files) {
    if (!existsSync(f)) die(`not found: ${f}`);
    if (extname(f).toLowerCase() === '.zip') {
      for (const data of mp4sInZip(f)) { const n = `clips/${clip}-${r.takes[clip].length + found.length + 1}.mp4`; writeFileSync(join(dir, n), data); found.push(n); }
    } else { const n = `clips/${clip}-${r.takes[clip].length + found.length + 1}.mp4`; copyFileSync(f, join(dir, n)); found.push(n); }
  }
  if (!found.length) die('no mp4 found in what you gave');
  r.takes[clip].push(...found); save(r);
  console.log(`${found.length} take(s) added to ${clip}. Now check them: unbox.mjs sheet ${slug} ${clip}`);
}

function cmdSheet(slug, clip, a) {
  need('ffmpeg', 'macOS: brew install ffmpeg. Debian or Ubuntu: apt install ffmpeg');
  const r = load(slug); const takes = r.takes[clip]; if (!takes?.length) die(`no takes for ${clip}`);
  const fps = Number(a.fps || 2); const dir = dirOf(slug); const perRow = Math.ceil(8 * fps);
  takes.forEach((t, i) => {
    const out = join(dir, 'sheets', `${clip}-${i + 1}.jpg`);
    ff(['-i', join(dir, t), '-vf', `fps=${fps},scale=320:-1,tile=${Math.min(perRow, 8)}x${Math.ceil(perRow / Math.min(perRow, 8))}`, '-frames:v', '1', out]);
    console.log(`take ${i + 1}: ${out}`);
  });
  console.log(`Look at every frame against references/checks.md, then: unbox.mjs pick ${slug} ${clip} --take N [--cut a-b,c-d]`);
}

function cmdPick(slug, clip, a) {
  const r = load(slug); const n = Number(a.take); if (!r.takes[clip]?.[n - 1]) die(`${clip} has no take ${a.take}`);
  let cut = CLIPS[clip].window;
  if (a.cut) cut = a.cut.split(',').map((p) => { const [x, y] = p.split('-').map(Number); if (!(y > x)) die(`bad range: ${p}`); return [x, y]; });
  if (a.hold && !r.picks[a.hold] && a.hold !== clip) die(`pick ${a.hold} first, so it can be held on`);
  r.picks[clip] = { take: n, cut, ...(a.hold ? { hold: a.hold } : {}) }; save(r);
  console.log(`${clip}: take ${n}, seconds ${cut.map((c) => c.join('-')).join(', ')}`);
}

function cmdStatus(slug) {
  const r = load(slug);
  for (const c of activeClips(r.type)) console.log(`${c.padEnd(7)} takes ${r.takes[c]?.length || 0}  picked ${r.picks[c] ? `take ${r.picks[c].take}` : 'no'}`);
}

// Energy onsets, so cuts land on hits instead of a fixed grid.
export function onsetsOf(file) {
  const raw = execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-i', file, '-ac', '1', '-ar', '8000', '-f', 'f32le', '-'], { maxBuffer: 1 << 28 });
  const x = new Float32Array(raw.buffer, raw.byteOffset, Math.floor(raw.length / 4));
  const e = []; for (let i = 0; i + 160 < x.length; i += 80) { let s = 0; for (let j = i; j < i + 160; j++) s += x[j] * x[j]; e.push(Math.sqrt(s / 160)); }
  const d = e.map((v, i) => (i ? Math.max(v - e[i - 1], 0) : 0));
  const mean = d.reduce((a, b) => a + b, 0) / d.length; const sd = Math.sqrt(d.reduce((a, b) => a + (b - mean) ** 2, 0) / d.length);
  const out = []; for (let i = 2; i < d.length - 2; i++) { const w = d.slice(Math.max(0, i - 20), i + 20); if (d[i] > mean + 1.5 * sd && d[i] === Math.max(...w)) out.push(i / 100); }
  return out;
}

export function snapSlots(slots, onsets, reach = 0.25) {
  const res = []; let t = 0; let prev = 0;
  for (const s of slots) { t += s; const near = onsets.reduce((b, o) => (Math.abs(o - t) < Math.abs(b - t) ? o : b), Infinity); const edge = Math.abs(near - t) <= reach ? near : t; res.push(Number((edge - prev).toFixed(3))); prev = edge; }
  return res;
}

function renderCards(r) {
  const dir = dirOf(r.slug); const out = join(dir, 'cards');
  cpSync(join(SKILL_ROOT, 'assets', 'cards'), out, { recursive: true });
  mkdirSync(join(out, 'renders'), { recursive: true });
  const [l1 = '', l2 = ''] = r.brand.slogan; const longest = Math.max(l1.length, l2.length, 1); const oneLine = `${l1} ${l2}`.trim().length || 1;
  if (r.brand.logo) copyFileSync(join(dir, r.brand.logo), join(out, 'assets', `logo${extname(r.brand.logo)}`));
  if (r.brand.qr) copyFileSync(join(dir, r.brand.qr), join(out, 'assets', `qr${extname(r.brand.qr)}`));
  const vars = { '{{BG}}': r.brand.background, '{{INK}}': r.brand.ink, '{{ACCENT}}': r.brand.accent, '{{L1}}': l1, '{{L2}}': l2, '{{LOGO}}': r.brand.logo ? `assets/logo${extname(r.brand.logo)}` : '', '{{QR}}': r.brand.qr ? `assets/qr${extname(r.brand.qr)}` : '', '{{ENDSIZE}}': String(Math.floor(Math.min(112, 960 / (longest * 0.72)))), '{{INTROSIZE}}': String(Math.floor(Math.min(74, 960 / (oneLine * 0.72)))), '{{QRDISPLAY}}': r.brand.qr ? 'block' : 'none', '{{LOGODISPLAY}}': r.brand.logo ? 'block' : 'none' };
  let html = readFileSync(join(out, 'index.html'), 'utf8'); for (const [k, v] of Object.entries(vars)) html = html.split(k).join(v); writeFileSync(join(out, 'index.html'), html);
  const res = spawnSync('npx', ['hyperframes', 'render', '-o', 'renders/cards.mp4', '--quiet'], { cwd: out, stdio: ['ignore', 'ignore', 'inherit'] });
  if (res.status !== 0) die('the intro and end cards failed to render. Check that npx and Chrome work, then run assemble again');
  return join(out, 'renders', 'cards.mp4');
}

function cmdAssemble(slug, a) {
  need('ffmpeg', 'macOS: brew install ffmpeg. Debian or Ubuntu: apt install ffmpeg');
  const r = load(slug); const dir = dirOf(slug); const order = activeClips(r.type);
  const missing = order.filter((c) => !r.picks[c]); if (missing.length) die(`pick a take first for: ${missing.join(', ')}`);
  const pulseLen = PULSES.reduce((x, p) => x + p[1], 0);
  let slots = [...order.map((c) => CLIPS[c].slot), pulseLen];
  if (a.music) { if (!existsSync(a.music)) die(`music not found: ${a.music}`); const need16 = probe(a.music); if (need16 < 15) die('music must be at least 15 seconds long'); slots = snapSlots(slots, onsetsOf(a.music)); }
  const hasCards = Boolean(r.brand.logo || r.brand.slogan.length);
  const body = slots.reduce((x, y) => x + y, 0);
  const inputs = []; const addInput = (f) => { const i = inputs.indexOf(f); if (i >= 0) return i; inputs.push(f); return inputs.length - 1; };
  let fc = ''; const labels = []; let segN = 0;
  order.forEach((c, ci) => {
    const p = r.picks[c]; const file = join(dir, r.takes[c][p.take - 1]); const inp = addInput(file);
    const total = p.cut.reduce((x, [s, e]) => x + e - s, 0);
    p.cut.forEach(([s, e]) => {
      const share = slots[ci] * ((e - s) / total); const speed = (e - s) / share; const L = `v${segN++}`;
      fc += `[${inp}:v]trim=${s}:${e},setpts=(PTS-STARTPTS)/${speed.toFixed(4)},fps=${FPS},scale=1080:1920:flags=lanczos,setsar=1,trim=duration=${share.toFixed(3)},setpts=PTS-STARTPTS[${L}];`; labels.push(L);
    });
  });
  const holdClip = r.picks.wide.hold || 'wide';
  const wideInp = addInput(join(dir, r.takes[holdClip][r.picks[holdClip].take - 1]));
  const scale = slots[slots.length - 1] / pulseLen;
  // The zoom jumps hold the clip's very last frame, so hands still leaving are never replayed.
  const wideLen = probe(join(dir, r.takes[holdClip][r.picks[holdClip].take - 1]));
  PULSES.forEach(([z, d]) => { const L = `v${segN++}`; const dur = (d * scale).toFixed(3); fc += `[${wideInp}:v]trim=start=${(wideLen - 0.12).toFixed(3)},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=2,crop=iw/${z}:ih/${z},scale=1080:1920:flags=lanczos,fps=${FPS},setsar=1,trim=duration=${dur},setpts=PTS-STARTPTS[${L}];`; labels.push(L); });
  let cardsInp = -1;
  if (hasCards) { cardsInp = addInput(renderCards(r)); fc += `[${cardsInp}:v]trim=0:${INTRO},setpts=PTS-STARTPTS,fps=${FPS},setsar=1[in];[${cardsInp}:v]trim=${INTRO}:${INTRO + OUTRO},setpts=PTS-STARTPTS,fps=${FPS},setsar=1[out];`; }
  const vs = hasCards ? ['in', ...labels, 'out'] : labels;
  fc += `${vs.map((v) => `[${v}]`).join('')}concat=n=${vs.length}:v=1:a=0,format=yuv420p[v];`;
  const cutPick = r.picks.open; const [cs, ce] = [cutPick.cut[0][0], cutPick.cut[cutPick.cut.length - 1][1]]; const cutSpeed = (ce - cs) / slots[0]; const cutInp = addInput(join(dir, r.takes.open[cutPick.take - 1]));
  if (a.music) {
    const m = addInput(resolve(a.music)); const mdur = probe(a.music);
    fc += `[${m}:a]atrim=0:${body.toFixed(3)},asetpts=PTS-STARTPTS,aresample=48000[ch];[${cutInp}:a]atrim=${cs}:${ce},asetpts=PTS-STARTPTS,atempo=${cutSpeed.toFixed(4)},volume=1.1,aresample=48000[fx];[ch][fx]amix=inputs=2:duration=first:normalize=0[mid];`;
    if (hasCards) fc += `[${m}:a]atrim=${(mdur - 3.48).toFixed(3)}:${(mdur - 1.7).toFixed(3)},asetpts=PTS-STARTPTS,aresample=48000[ai];[${m}:a]atrim=4.0:${(4.0 + OUTRO + 0.06).toFixed(3)},asetpts=PTS-STARTPTS,aresample=48000,afade=t=out:st=${OUTRO - 0.85}:d=0.9[ao];[ai][mid]acrossfade=d=0.03:c1=tri:c2=tri[x];[x][ao]acrossfade=d=0.03:c1=tri:c2=tri,`;
    else fc += `[mid]afade=t=out:st=${(body - 0.45).toFixed(3)}:d=0.45,`;
  } else {
    fc += `[${cutInp}:a]atrim=${cs}:${ce},asetpts=PTS-STARTPTS,atempo=${cutSpeed.toFixed(4)},aresample=48000${hasCards ? `,adelay=${Math.round(INTRO * 1000)}:all=1` : ''},apad,`;
  }
  fc += `loudnorm=I=-14:TP=-1.0:LRA=11,aresample=48000[a]`;
  const total = body + (hasCards ? INTRO + OUTRO : 0); const out = join(dir, 'renders', 'final.mp4');
  ff([...inputs.flatMap((f) => ['-i', f]), '-filter_complex', fc, '-map', '[v]', '-map', '[a]', '-t', total.toFixed(3), '-c:v', 'libx264', '-preset', 'slow', '-crf', '19', '-maxrate', '6000k', '-bufsize', '12000k', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', out]);
  const sheet = join(dir, 'renders', 'final-sheet.jpg'); ff(['-i', out, '-vf', 'fps=2,scale=170:-1,tile=10x4', '-frames:v', '1', sheet]);
  console.log(`video: ${out} (${probe(out).toFixed(1)} s)\nsheet: ${sheet}${a.music ? '' : '\nno music was given, so only the sound of the first clip is in it'}`);
}

const isMain = process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
if (isMain) {
  const [cmd, ...rest] = process.argv.slice(2); const a = flags(rest); const [x, y, ...z] = a._;
  switch (cmd) {
    case 'init': cmdInit(a); break;
    case 'plan': cmdPlan(x); break;
    case 'ingest': cmdIngest(x, y, z); break;
    case 'sheet': cmdSheet(x, y, a); break;
    case 'pick': cmdPick(x, y, a); break;
    case 'status': cmdStatus(x); break;
    case 'assemble': cmdAssemble(x, a); break;
    default: console.log('usage: unbox.mjs init | plan | ingest | sheet | pick | status | assemble. See SKILL.md'); process.exit(cmd ? 1 : 0);
  }
}
