// Every recording the app has (`sounds.json`), as instruments to play: a name,
// a family to group it under, whether it has a pitch, and what the recordings
// reach.  Names come from the percussion list (`instruments.json`) where one of
// its instruments is that one recording; the rest are below.
//
// The description is the recording's own (`Recorded`: clips by level, pitch
// and whether they go on), so an instrument brought in later from a sample
// library (SFZ zones, SF2 presets) needs only to be made into the same shape.
import KITS_JSON from "./kits.json";
import { PERCUSSION } from "./percussion";
import type { Recordings } from "./samples";

export type Instrument = {
  key: string; name: string; family: string;
  /** Played by pitch (a keyboard), else struck (pads). */
  pitched: boolean;
  /** The lowest and highest notes the recordings reach (MIDI numbers), a few
   *  half tones past the outermost recording; unpitched: 0, 0. */
  low: number; high: number;
  /** Has recordings that go on as long as a key is held (bowed, blown, rolled). */
  held: boolean;
  /** How many loudness layers are recorded. */
  layers: number;
  /** Brought in from a sample library: the set's name, and on what is struck,
   *  a pad for each key that plays something of its own. */
  set?: string;
  pads?: { note: number; name: string }[];
  /** The loudness layers, by their level (0 to 127). */
  levels?: number[];
  /** Brought in and pitched: the lowest and highest recorded notes. */
  recorded?: [number, number];
};

/** A brought-in instrument (`sampler/`) as an instrument to play.  `drums`: a
 *  soundfont's drum bank, whose keys are named as General MIDI names them. */
export function fromKept(key: string, setName: string, inst: { name: string; pitched: boolean; zones: readonly { lokey: number; hikey: number; lovel: number; hivel: number; loop: string; key: number | null }[]; program?: [number, number] }): Instrument {
  const lows = inst.zones.map((z) => z.lokey), highs = inst.zones.map((z) => z.hikey);
  const drums = inst.program?.[0] === 128, levels = [...new Set(inst.zones.map((z) => z.hivel))].sort((a, b) => a - b);
  const out: Instrument = {
    key, name: inst.name, family: setName, set: setName, pitched: inst.pitched, held: inst.zones.some((z) => z.loop === "continuous" || z.loop === "sustain"),
    layers: levels.length, levels, low: inst.pitched ? Math.max(0, Math.min(...lows)) : 0, high: inst.pitched ? Math.min(127, Math.max(...highs)) : 0,
  };
  const centres = inst.zones.map((z) => z.key).filter((k): k is number => k !== null);
  if (inst.pitched && centres.length) out.recorded = [Math.min(...centres), Math.max(...centres)];
  if (!inst.pitched) {
    // a pad for each key a zone of its own begins on; a zone over every key is one pad
    const notes = [...new Set(inst.zones.map((z) => (z.hikey - z.lokey > 24 ? 60 : z.lokey)))].sort((a, b) => a - b).slice(0, 64);
    out.pads = notes.map((note) => ({ note, name: notes.length === 1 ? inst.name : drums ? GM_NAMES[note] ?? noteLabel(note) : noteLabel(note) }));
  }
  return out;
}

const PITCH = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
const noteLabel = (n: number) => `${PITCH[n % 12]}${Math.floor(n / 12) - 1}`;

/** The drum kit of General MIDI, played as one instrument. */
export const KIT = "kit:gm";

/** Whole kits beside it (`kits.json`, recordings by `tools/make_sounds.py`),
 *  each played by its own map of General MIDI's drum notes; a note a kit has
 *  nothing for plays the General MIDI kit's.  `also`: what the kit plays for
 *  a recording of that kit no note of General MIDI names ("halfhat"). */
export const KITS = KITS_JSON as Record<string, { name: string; notes: Record<string, string>; also: Record<string, string> }>;
export const isKit = (key: string): boolean => key === KIT || key in KITS;

const notesOf = new Map<string, Record<string, string>>();
/** A kit's notes to recordings: its own over the General MIDI kit's. */
export function kitNotes(kit: string, gm: Record<string, string>): Record<string, string> {
  if (!KITS[kit]) return gm;
  let got = notesOf.get(kit);
  if (!got) notesOf.set(kit, (got = { ...gm, ...KITS[kit].notes }));
  return got;
}

/** A recording of the General MIDI kit as another kit plays it (a part's kit
 *  changed for score playback): what that kit plays on the note that plays
 *  it, else the kit's own word for it, else the recording as it is. */
export function inKit(kit: string, what: string, gm: Record<string, string>): string {
  const own = KITS[kit];
  if (!own) return what;
  if (own.also[what]) return own.also[what];
  for (const [note, was] of Object.entries(gm)) if (was === what && own.notes[note]) return own.notes[note];
  return what;
}

/** The kits as instruments to choose. */
export const KIT_ENTRIES: Instrument[] = [KIT, ...Object.keys(KITS)].map((key) => ({
  key, name: key === KIT ? "Drum kit (General MIDI)" : KITS[key].name, family: "Drum kit", pitched: false, low: 0, high: 0, held: false, layers: 0,
}));

// A kit's own pieces, each an instrument too: named by the piece, grouped by the kit.
const PIECES: [string, string, string][] = [["drsbrush", "Drum kit: DRSKit, brushes", "DRSKit brushes"], ["drs", "Drum kit: DRSKit", "DRSKit"],
  ["unruly", "Drum kit: Unruly", "Unruly"], ["naked", "Drum kit: Naked Drums", "Naked Drums"]];
const PIECE: Record<string, string> = {
  kick: "Kick drum", snare: "Snare drum", "": "Snare drum", snare2: "Second snare drum", rim: "Snare drum, rim click", cross: "Snare drum, cross stick",
  swirl: "Snare drum, swirl", tom: "Tom (14-inch snare drum)", tom1: "Tom 1", tom2: "Tom 2", tom3: "Tom 3", tom4: "Tom 4", tom5: "Tom 5", tomlow: "Tom, low (22-inch snare drum)",
  tomhigh: "Tom, high (13-inch snare drum)", hat: "Hi-hat, closed", hattight: "Hi-hat, tight", halfhat: "Hi-hat, half open", openhat: "Hi-hat, open",
  pedal: "Hi-hat, pedal", hatsplash: "Hi-hat, foot splash", ride: "Ride cymbal", ridebell: "Ride cymbal, the bell", crash: "Crash cymbal",
  crash2: "Crash cymbal 2", splash: "Splash cymbal", splash2: "Splash cymbal 2", china: "China cymbal", china2: "China cymbal 2",
  wood: "Wood block, high", woodlow: "Wood block, low",
};
function piece(key: string): [string, string] | null {
  const kit = PIECES.find(([p]) => key.startsWith(p));
  const rest = kit ? key.slice(kit[0].length) : null;
  return kit && rest !== null && rest in PIECE ? [`${PIECE[rest]} (${kit[2]})`, kit[1]] : null;
}

const NAMES: Record<string, [string, string]> = {
  snareoff: ["Snare drum, snares off", "Drums"], cross: ["Snare drum, cross stick", "Drums"], rim: ["Snare drum, rim shot", "Drums"],
  tomlow: ["Concert tom, low", "Drums"], tomhigh: ["Concert tom, high", "Drums"], fieldhigh: ["Field drum, high", "Drums"], tenorhigh: ["Tenor drum, high", "Drums"],
  brush: ["Snare drum, brushes", "Drums"], softsnare: ["Snare drum, soft sticks", "Drums"], softtomlow: ["Concert tom, low, soft sticks", "Drums"],
  softtomhigh: ["Concert tom, high, soft sticks", "Drums"], framesmall: ["Frame drum, small", "Drums"], frameshut: ["Frame drum, damped", "Drums"],
  bassshut: ["Bass drum, damped", "Drums"], slit1: ["Log drum 1", "Drums"], slit3: ["Log drum 2", "Drums"], slit5: ["Log drum 3", "Drums"], slit7: ["Log drum 4", "Drums"],
  kick: ["Kick drum", "Drum kit"], kitsnare: ["Kit snare", "Drum kit"], kitcross: ["Kit snare, cross stick", "Drum kit"], kitrim: ["Kit snare, rim shot", "Drum kit"],
  kitlow: ["Kit tom, low", "Drum kit"], kithigh: ["Kit tom, high", "Drum kit"], hat: ["Hi-hat, closed", "Drum kit"], halfhat: ["Hi-hat, half open", "Drum kit"],
  stackmid: ["Clap stack, middle", "Drum kit"], softcrash: ["Crash cymbal, soft", "Drum kit"], brushcrash: ["Crash cymbal, brush", "Drum kit"],
  hatsplash: ["Hi-hat, splash", "Drum kit"],
  cymbalstick: ["Suspended cymbal, stick", "Cymbals and gongs"], cymbalbell: ["Suspended cymbal, the bell", "Cymbals and gongs"],
  cymbalscrape: ["Suspended cymbal, scraped", "Cymbals and gongs"], cymbalbow: ["Suspended cymbal, bowed", "Cymbals and gongs"],
  cymbalshut: ["Suspended cymbal, choked", "Cymbals and gongs"], clashshut: ["Crash cymbals, choked", "Cymbals and gongs"],
  tamtambow: ["Tam-tam, bowed", "Cymbals and gongs"], tamtamscrape: ["Tam-tam, scraped", "Cymbals and gongs"],
  triangleshut: ["Triangle, damped", "Metal"], agogohigh: ["Agogo bell, high", "Metal"], agogolow: ["Agogo bell, low", "Metal"],
  sleighlarge: ["Sleigh bells, large", "Metal"], tambourineedge: ["Tambourine, edge", "Shaken and scraped"], tambourineshake: ["Tambourine, shaken", "Shaken and scraped"],
  tambourinethumb: ["Tambourine, thumb roll", "Shaken and scraped"],
  wood: ["Wood block, high", "Wood and stone"], woodlow: ["Wood block, low", "Wood and stone"], logdrum: ["Slit drum", "Wood and stone"],
  temple1: ["Temple block 1", "Wood and stone"], temple2: ["Temple block 2", "Wood and stone"], temple3: ["Temple block 3", "Wood and stone"],
  temple4: ["Temple block 4", "Wood and stone"], temple5: ["Temple block 5", "Wood and stone"],
  block1: ["Wood block 1", "Wood and stone"], block2: ["Wood block 2", "Wood and stone"], block3: ["Wood block 3", "Wood and stone"],
  block4: ["Wood block 4", "Wood and stone"], block5: ["Wood block 5", "Wood and stone"],
  stone1: ["Stone 1", "Wood and stone"], stone2: ["Stone 2", "Wood and stone"], stone3: ["Stone 3", "Wood and stone"], stone4: ["Stone 4", "Wood and stone"], stone5: ["Stone 5", "Wood and stone"],
  cabasahit: ["Cabasa, struck", "Shaken and scraped"],
  bongohigh: ["Bongo, high", "Skins played by hand"], bongolow: ["Bongo, low", "Skins played by hand"], bongoshut: ["Bongo, slapped", "Skins played by hand"],
  congahigh: ["Conga, high", "Skins played by hand"], congalow: ["Conga, low", "Skins played by hand"], congashut: ["Conga, slapped", "Skins played by hand"],
  timbalehigh: ["Timbale, high", "Skins played by hand"], timbalelow: ["Timbale, low", "Skins played by hand"],
  darbukalow: ["Darbuka, low", "Skins played by hand"], darbukahigh: ["Darbuka, high", "Skins played by hand"],
  soloclap: ["Hand clap, one person", "Body"],
  glockenspiel: ["Glockenspiel", "Mallets"], crotalesbow: ["Crotales, bowed", "Mallets"],
  vibraphonebow: ["Vibraphone, bowed", "Mallets"], vibraphonehard: ["Vibraphone, hard mallets", "Mallets"],
  vibraphoneshut: ["Vibraphone, dead strokes", "Mallets"], marimbasoft: ["Marimba, soft mallets", "Mallets"],
  marimbahard: ["Marimba, hard mallets", "Mallets"], marimbadead: ["Marimba, dead strokes", "Mallets"],
  xylophonesoft: ["Xylophone, soft mallets", "Mallets"], xylophonemedium: ["Xylophone, medium mallets", "Mallets"],
  glockenspielbrass: ["Glockenspiel, brass mallets", "Mallets"], glockenspielbow: ["Glockenspiel, bowed", "Mallets"],
  harp: ["Harp", "Strings"], violins: ["Violins", "Strings"], cellos: ["Cellos", "Strings"], contrabass: ["Double basses", "Strings"],
  trumpet: ["Trumpet", "Brass"], horn: ["Horn", "Brass"], trombone: ["Trombone", "Brass"], tuba: ["Tuba", "Brass"],
  flute: ["Flute", "Woodwind"], oboe: ["Oboe", "Woodwind"], clarinet: ["Clarinet", "Woodwind"], bassoon: ["Bassoon", "Woodwind"], saxophone: ["Tenor saxophone", "Woodwind"],
  // The recordings added in 0.8.0 (`tools/make_sounds.py`)
  organ: ["Organ", "Keyboards"], organquiet: ["Organ, quiet stops", "Keyboards"], organrenaissance: ["Organ, Renaissance, full", "Keyboards"],
  harpsichord: ["Harpsichord", "Keyboards"], accordion: ["Accordion", "Keyboards"],
  glockenspielhard: ["Glockenspiel, plastic mallets", "Mallets"], marimbamedium: ["Marimba, medium mallets", "Mallets"],
  glockenspielglissup: ["Glockenspiel, glissando up", "Mallets"], glockenspielglissdown: ["Glockenspiel, glissando down", "Mallets"],
  kitbuzz: ["Kit snare, buzz", "Drum kit"], bassrub: ["Bass drum, rubbed", "Drums"], timpanisuperball: ["Timpani, superball", "Drums"],
  chinastick: ["China cymbal, sticks", "Cymbals and gongs"], windgongbow: ["Wind gong, bowed", "Cymbals and gongs"],
  brakebow: ["Brake drum, bowed", "Metal"], brakesoft: ["Brake drum, yarn mallets", "Metal"], cowbellshut: ["Cowbell, damped", "Metal"],
  violinspizz: ["Violins, pizzicato", "Strings"], violinstrem: ["Violins, tremolo", "Strings"], violas: ["Violas", "Strings"],
  violaspizz: ["Violas, pizzicato", "Strings"], violastrem: ["Violas, tremolo", "Strings"], cellosolo: ["Cello, solo", "Strings"],
  cellospizz: ["Cellos, pizzicato", "Strings"], cellostrem: ["Cellos, tremolo", "Strings"], contrabasspizz: ["Double basses, pizzicato", "Strings"],
  contrabasstrem: ["Double basses, tremolo", "Strings"], guitar: ["Guitar", "Strings"],
  trumpetmute: ["Trumpet, muted", "Brass"], hornmute: ["Horn, muted", "Brass"],
  piccolo: ["Piccolo", "Woodwind"], clarinetbass: ["Bass clarinet", "Woodwind"], saxophonealto: ["Alto saxophone", "Woodwind"],
  saxophonebaritone: ["Baritone saxophone", "Woodwind"],
  // Notes once put between other sounds' own, now sounds of their own (one recording session to a sound)
  xylophonesecond: ["Xylophone, second set", "Mallets"], hornsecond: ["Horn, second set (loud)", "Brass"],
  trombonesecond: ["Trombone, second set (loud)", "Brass"], bassoonsecond: ["Bassoon, second set (dry)", "Woodwind"],
  // A library's other strokes, ways or mallets: sounds of their own, so that touch is only how loud (2026-12-21)
  glockenspielsoftstroke: ["Glockenspiel, soft stroke", "Mallets"], glockenspielloudstroke: ["Glockenspiel, loud stroke", "Mallets"],
  marimbasoftstroke: ["Marimba, soft stroke", "Mallets"], marimbaloudstroke: ["Marimba, loud stroke", "Mallets"],
  vibraphonesoftstroke: ["Vibraphone, soft stroke", "Mallets"], xylophonehardrubber: ["Xylophone, hard rubber mallets", "Mallets"],
  darbukapa: ["Darbuka, pa", "Skins played by hand"], marktreeup: ["Mark tree, upwards", "Metal"],
  eggshakersoft: ["Egg shaker, soft", "Shaken and scraped"], eggshakerfast: ["Egg shaker, fast", "Shaken and scraped"],
  // Keyboards, their own family (2026-12-22): every piano, stop, manual and pedal state a sound of its own
  piano: ["Piano", "Keyboards"], celesta: ["Celesta", "Keyboards"],
  pianogrand: ["Grand piano, Yamaha C5", "Keyboards"], pianobright: ["Grand piano, Yamaha C3", "Keyboards"],
  pianosoft: ["Grand piano, soft (Yamaha C2)", "Keyboards"], pianoupright: ["Upright piano", "Keyboards"],
  pianouprighthome: ["Upright piano, in a living room", "Keyboards"], pianohonkytonk: ["Honky-tonk piano", "Keyboards"],
  pianorhodes: ["Electric piano, Rhodes", "Keyboards"], pianopianet: ["Electric piano, Pianet", "Keyboards"],
  harpsichordflemish: ["Harpsichord, Flemish", "Keyboards"], harpsichordflemishhigh: ["Harpsichord, Flemish, high register", "Keyboards"],
  harpsichordenglish: ["Harpsichord, English", "Keyboards"], harpsichordlute: ["Harpsichord, English, lute stop", "Keyboards"],
  harpsichordchromatic: ["Harpsichord, every key recorded", "Keyboards"], harpsichorditalian: ["Harpsichord, Italian", "Keyboards"],
  organrenaissance4: ["Organ, Renaissance, 4 foot", "Keyboards"],
  accordionconcert: ["Accordion, concert", "Keyboards"],
  // Solo strings and guitars (2026-12-22): a way of playing, a pickup or a mute is a sound of its own
  violinsolo: ["Violin, solo", "Strings"], violinsolopizz: ["Violin, solo, pizzicato", "Strings"],
  violinsolotrem: ["Violin, solo, tremolo", "Strings"], violinsolospiccato: ["Violin, solo, spiccato", "Strings"],
  violinsolopizzsecond: ["Violin, solo, pizzicato (second set)", "Strings"],
  violasolo: ["Viola, solo", "Strings"], violasolopizz: ["Viola, solo, pizzicato", "Strings"],
  cellosolostaccato: ["Cello, solo, staccato", "Strings"], cellosolopizz: ["Cello, solo, pizzicato", "Strings"],
  contrabasssolo: ["Double bass, solo", "Strings"], contrabasssolopizz: ["Double bass, solo, pizzicato", "Strings"],
  contrabassfinger: ["Double bass, quiet, finger", "Strings"], contrabasspluck: ["Double bass, quiet, plucked", "Strings"],
  contrabassmute: ["Double bass, quiet, damped", "Strings"],
  guitarelectric: ["Electric guitar, clean", "Strings"], guitararchtop: ["Archtop guitar", "Strings"],
  guitararchtoppickup: ["Archtop guitar, pickup", "Strings"], guitarbass: ["Bass guitar", "Strings"],
  guitarbanjo: ["Banjo (six-string)", "Strings"], ukulele: ["Ukulele", "Strings"],
  // Brass (2026-12-22): one instrument, one way of playing and one room to a sound
  trumpetsecond: ["Trumpet, second set", "Brass"], trumpetvibrato: ["Trumpet, second set, vibrato", "Brass"], trumpetthird: ["Trumpet, third set", "Brass"],
  trumpetharmon: ["Trumpet, harmon mute", "Brass"], trombonebass: ["Bass trombone", "Brass"], tromboneold: ["Trombone, old instrument", "Brass"],
  trombonefall: ["Trombone, falls", "Brass"], trombonebuzz: ["Trombone, buzzed", "Brass"], tubasecond: ["Tuba, second set", "Brass"],
  tubastreet: ["Tuba, street band", "Brass"],
  // Winds of 2026-12-22 (`tools/sound_winds.py`): another set is another recording of the instrument; "dry" is Iowa's
  // anechoic room, "takes" a set with two or three takes of every note
  flutealto: ["Alto flute", "Woodwind"], flutebass: ["Bass flute", "Woodwind"], clarineteb: ["E♭ clarinet", "Woodwind"],
  saxophonesoprano: ["Soprano saxophone", "Woodwind"], saxophonesopranovib: ["Soprano saxophone, vibrato", "Woodwind"],
  flutesecond: ["Flute, second set (dry)", "Woodwind"], oboesecond: ["Oboe, second set (dry)", "Woodwind"], clarinetsecond: ["Clarinet, second set (dry)", "Woodwind"],
  saxophonealtothird: ["Alto saxophone, third set (takes)", "Woodwind"], clarinetthird: ["Clarinet, third set", "Woodwind"],
  saxophonesopranosecond: ["Soprano saxophone, second set (takes)", "Woodwind"], oboethird: ["Oboe, third set (takes)", "Woodwind"],
  saxophonealtosecond: ["Alto saxophone, second set (takes)", "Woodwind"], saxophonetenorsecond: ["Tenor saxophone, second set", "Woodwind"],
  recordersoprano: ["Recorder, soprano", "Woodwind"], recorder: ["Recorder, alto", "Woodwind"], recordertenor: ["Recorder, tenor", "Woodwind"],
  recorderbass: ["Recorder, bass", "Woodwind"],
  // Mallets are a family of their own (the owner, 2026-12-22), and the sounds added that day
  xylophone: ["Xylophone", "Mallets"], marimba: ["Marimba", "Mallets"], vibraphone: ["Vibraphone", "Mallets"], crotales: ["Crotales", "Mallets"],
  chimes: ["Tubular bells", "Mallets"], handchimes: ["Hand bells or hand chimes", "Mallets"], balafon: ["Balafon", "Mallets"], kalimba: ["Kalimba", "Mallets"],
  glasses: ["Glasses, bowed or rubbed", "Mallets"], tunedgong: ["Tuned gongs", "Mallets"], steelpan: ["Steel pan, double seconds", "Mallets"],
  steelpantenor: ["Steel pan, tenor", "Mallets"],
  suspended2: ["Suspended cymbal 2", "Cymbals and gongs"], cymbal2stick: ["Suspended cymbal 2, stick", "Cymbals and gongs"],
  clash2: ["Crash cymbals 2", "Cymbals and gongs"], clashturkish: ["Crash cymbals, 15\" Band-Turka", "Cymbals and gongs"],
  clashmediumheavy: ["Crash cymbals, 17\" medium heavy", "Cymbals and gongs"], clashfrench: ["Crash cymbals, 18\" French", "Cymbals and gongs"],
  clashgerman: ["Crash cymbals, 18\" German", "Cymbals and gongs"], clashviennese: ["Crash cymbals, 18\" Viennese", "Cymbals and gongs"],
  triangle3: ["Triangle 2", "Metal"], triangle6: ["Triangle 3", "Metal"], triangle8: ["Triangle, 8\"", "Metal"],
  tambourine2: ["Tambourine 2", "Shaken and scraped"], bass2: ["Bass drum 2", "Drums"], bass2shut: ["Bass drum 2, damped", "Drums"],
  snare2: ["Snare drum 2", "Drums"], snare2off: ["Snare drum 2, snares off", "Drums"],
  logdrum1: ["Log drum, tongue 1", "Wood and stone"], logdrum2: ["Log drum, tongue 2", "Wood and stone"],
  logdrum3: ["Log drum, tongue 3", "Wood and stone"], logdrum4: ["Log drum, tongue 4", "Wood and stone"],
  // Freesound originals (2026-12-22): quartertone's snares, pjcohen's drums and cymbals, more bells
  snaredeep: ["Snare drum, 14×8", "Drums"], snaredeepedge: ["Snare drum, 14×8, near the edge", "Drums"], snaredeeprimshot: ["Snare drum, 14×8, rim shot", "Drums"],
  snaredeeprim: ["Snare drum, 14×8, on the rim", "Drums"], snaredeepcross: ["Snare drum, 14×8, cross stick", "Drums"], snaredeepoff: ["Snare drum, 14×8, snares off", "Drums"],
  snaredeeploose: ["Snare drum, 14×8, loose snares", "Drums"], snaredeeplow: ["Snare drum, 14×8, tuned low", "Drums"],
  snarepiccolo: ["Piccolo snare drum, 13×3", "Drums"], snarepiccolorimshot: ["Piccolo snare drum, 13×3, rim shot", "Drums"],
  snarepiccolooff: ["Piccolo snare drum, 13×3, snares off", "Drums"],
  bassconcert: ["Bass drum, 40-inch", "Drums"], tamtam28: ["Tam-tam, 28-inch", "Cymbals and gongs"], clashmarching: ["Crash cymbals, marching", "Cymbals and gongs"],
  handbells: ["Hand bells", "Mallets"], glockenspieltoy: ["Glockenspiel, toy", "Mallets"], chimessoftstroke: ["Tubular bells, soft stroke", "Mallets"],
  cabasaback: ["Cabasa, turned back", "Shaken and scraped"],
  // pjcohen's udu (2026-12-23): its four strokes
  udulow: ["Udu, low", "Skins played by hand"], uduhigh: ["Udu, high", "Skins played by hand"], udubend: ["Udu, bent", "Skins played by hand"],
  udushell: ["Udu, on the shell", "Skins played by hand"],
  // Strokes or rolls of another session, once under a sound's own: sounds of their own (2026-12-22)
  timpanisecond: ["Timpani, second set", "Drums"], crashstick: ["Crash cymbal 18\", sticks", "Cymbals and gongs"],
  sleighsecond: ["Sleigh bells, second set", "Metal"], shakerup: ["Shaker, upward stroke", "Shaken and scraped"],
  shakersmallup: ["Shaker, small, upward stroke", "Shaken and scraped"],
};

/** The order families are shown in: what a percussionist plays most first. */
export const FAMILIES = ["Mallets", "Keyboards", "Drum kit", "Drum kit: DRSKit", "Drum kit: DRSKit, brushes", "Drum kit: Naked Drums", "Drum kit: Unruly", "Drums", "Cymbals and gongs", "Metal", "Wood and stone", "Skins played by hand",
  "Shaken and scraped", "Body", "Effects", "Strings", "Brass", "Woodwind", "Other"];

/** Of the `like` names (another recording, some half tones off), the ones worth
 *  playing as instruments of their own. */
const LIKED = ["glockenspielbow"];

function own(key: string): [string, string] {
  if (NAMES[key]) return NAMES[key];
  const kit = piece(key);
  if (kit) return kit;
  const one = PERCUSSION.find((p) => p.heard.length === 1 && p.heard[0] === key) ?? PERCUSSION.find((p) => p.key === key);
  return one ? [one.name, one.family] : [key.charAt(0).toUpperCase() + key.slice(1), "Other"];
}

/** What a recording is called. */
export const soundName = (key: string): string => own(key)[0];

/** Every recording as an instrument, grouped in `FAMILIES` order, by name within. */
export function catalogue(all: Recordings): Instrument[] {
  const out: Instrument[] = [];
  const add = (key: string, recorded: string, off: number) => {
    const is = all.sounds[recorded];
    if (!is) return;
    const pitches = is.clips.map((c) => c[4]).filter((p): p is number => p !== null).map((p) => p - off);
    const [name, family] = own(key);
    out.push({
      key, name, family, pitched: pitches.length > 0, held: is.clips.some((c) => c[3] === 1), layers: new Set(is.clips.map((c) => c[2])).size,
      levels: [...new Set(is.clips.map((c) => c[2]))].sort((x, y) => x - y),
      low: pitches.length ? Math.max(0, Math.floor(Math.min(...pitches)) - 3) : 0, high: pitches.length ? Math.min(127, Math.ceil(Math.max(...pitches)) + 3) : 0,
    });
  };
  for (const key of Object.keys(all.sounds)) add(key, key, 0);
  for (const key of LIKED) if (all.like[key]) add(key, all.like[key][0], all.like[key][1]);
  const rank = (f: string) => { const k = FAMILIES.indexOf(f); return k < 0 ? FAMILIES.length : k; };
  return out.sort((a, b) => rank(a.family) - rank(b.family) || a.name.localeCompare(b.name));
}

/** The General MIDI drum map (`sounding._MIDI`, held equal by
 *  `tests/test_instruments.py`): note number to the recording it plays. */
export { default as GM_DRUMS } from "./gmdrums.json";

/** Names for the drum map's notes, as General MIDI calls them. */
export const GM_NAMES: Record<number, string> = {
  35: "Kick 2", 36: "Kick", 37: "Cross stick", 38: "Snare", 39: "Hand clap", 40: "Snare rim", 41: "Low floor tom", 42: "Hi-hat closed", 43: "High floor tom",
  44: "Hi-hat pedal", 45: "Low tom", 46: "Hi-hat open", 47: "Low middle tom", 48: "High middle tom", 49: "Crash", 50: "High tom", 51: "Ride", 52: "China",
  53: "Ride bell", 54: "Tambourine", 55: "Splash", 56: "Cowbell", 57: "Crash 2", 58: "Vibraslap", 59: "Ride 2", 60: "High bongo", 61: "Low bongo",
  62: "Conga slap", 63: "High conga", 64: "Low conga", 65: "High timbale", 66: "Low timbale", 67: "High agogo", 68: "Low agogo", 69: "Cabasa", 70: "Maracas",
  71: "Whistle", 72: "Long whistle", 73: "Guiro", 74: "Long guiro", 75: "Claves", 76: "High wood block", 77: "Low wood block", 80: "Triangle, damped",
  81: "Triangle", 82: "Shaker", 83: "Sleigh bells", 84: "Mark tree", 85: "Castanets", 86: "Bass drum", 87: "Bass drum 2",
};

/** What a key plays on an unpitched instrument: on a kit its drum (nothing
 *  where it has none); on one sound, that sound. */
export function drumOf(instrument: string, note: number, gm: Record<string, string>): string | null {
  return isKit(instrument) ? kitNotes(instrument, gm)[String(note)] ?? null : instrument;
}
