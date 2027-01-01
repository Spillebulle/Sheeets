"""The percussion instruments there are, what they are called on a page, and
how they are played.

One list for everything that has to know: which words over a staff name an
instrument (`staff_text`, `scan_text`, `instrument_doubts`), what a staff
sounds like from there (`sounding`), and what a person can search among in the
app (`app/src/lib/instruments.json`, written by `tools/instruments.py`).

A name is looked for as words, not as a likeness: "S.D.", "S. Dr." and "Side
Drum" are the snare drum, and nothing is the snare drum by being nearly that.
Where several names could stand in the same place the longest has it ("Bass
Drum" is no bass).  Names that are two instruments to two publishers ("Bells",
"Tam.", "T.B.") are in `EITHER`: they are read as the first and asked about.

Pure, and imports nothing of Sheeets.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# What the families are called, in the order a list shows them.
FAMILIES = ("Drums", "Drum kit", "Cymbals and gongs", "Metal", "Wood and stone", "Shaken and scraped", "Skins played by hand",
            "Mallets", "Keyboards", "Effects", "Body")


@dataclass(frozen=True)
class Instrument:
    key: str                              # and the recording it is played with (`sounding`)
    name: str
    short: str                            # as a part abbreviates it
    family: str
    words: tuple[str, ...]                # what else it is called, plain (`plain`)
    written: int | None = None            # has a pitch: how many half tones higher it sounds than written
    clefs: tuple[str, ...] = ("percussion",)

    @property
    def pitched(self) -> bool:
        return self.written is not None


_LISTED = {
    "Drums": """
snare | Snare drum | S. Dr. | side drum, side dr, sn dr, snare dr, snare, s d, sd, sn, caisse claire, c cl, kleine trommel, kl tr, tamburo, t ro, tamburo piccolo, tamburo militare, tamb picc, lilletromme, lille tromme, skarptromme, skarptr, tarole, concert snare, military snare, orchestral snare
piccolosnare | Piccolo snare drum | Picc. Sn. | piccolo snare, picc snare, high snare, picc s d
field | Field drum | F. Dr. | military drum, parade drum, long drum, field snare, guards drum, militartrommel, ruhrtrommel, ruhrtr, rope drum, rope tension drum, f d, deep snare
marching | Marching snare | M. Sn. | marching snare drum, marching drum, pipe drum, basel drum, basler trommel
tenor | Tenor drum | T. Dr. | ten dr, ten drum, t d, tenors, tenortrommel, wirbeltrommel, caisse roulante, cassa rullante, tamburo rullante
tabor | Tabor | Tabor | tambourin provencal, tambour provencal, tambourin de provence, provencal drum, tabour
bass | Bass drum | B. Dr. | b d, bd, bass dr, bs dr, bs drum, concert bass drum, concert b d, grosse caisse, gr c, gr caisse, g c, gc, gran cassa, gr cassa, cassa, grosse trommel, gr tr, stortromme, stor tromme, large bass drum, orchestral bass drum
bigdrum | Large drum (taiko) | Taiko | taiko, odaiko, o daiko, daiko, nagado, thunder drum, surdo, large drum, big drum
timpani | Timpani | Timp. | timps, timpano, timbales d orchestre, timbales orchestre, pauken, pauke, pk, pauker, kettle drums, kettledrums, kettledrum, kettle drum
tom | Tom-toms | Toms | tom tom, tom toms, tomtom, tomtoms, tom, toms, t t toms, concert toms, concert tom, roto toms, rototoms, rototom, roto tom, melodic toms, tambam, 2 toms, 3 toms, 4 toms
framedrum | Frame drum | Frame Dr. | frame dr, bodhran, hand drum, tar, bendir, rammetromme, daff, daf, buffalo drum, hand dr
turtle | Log drum | Log Dr. | log dr, log drums, slit drum, slit drums, schlitztrommel, tongue drum, tongue drums, teponaztli
""",
    "Drum kit": """
kit | Drum kit | Dr. | drum set, drumset, drumkit, drums, kit, set, trommesett, schlagzeug, batteria, batterie, trap set, traps, d s, rock kit, jazz kit, dr set
kick | Kick drum | Kick | kick, kick dr, kit bass drum, foot bass drum, pedal bass drum, b d pedal
hat | Hi-hat | H.-H. | hi hats, hihat, hihats, high hat, hh, h h, h hat, h hats, hi hat closed, closed hi hat, closed hat, charleston, charley
openhat | Hi-hat, open | O. H.-H. | open hi hat, open hat, open hh, hi hat open, half open hi hat
pedal | Hi-hat, with the foot | Ped. H.-H. | pedal hi hat, foot hi hat, hi hat pedal, hi hat with foot, hh pedal
ride | Ride cymbal | Ride | ride cym, ride cymb, ride, r c
ridebell | Ride cymbal, the bell | Ride Bell | ride bell, bell of ride, bell of the ride, bell of cymbal, bell of cym
crash | Crash cymbal | Crash | crash cym, crash cymb, cr cym, cr, crash, kit crash
splash | Splash cymbal | Splash | splash cym, splash cymb, splash, spl cym
china | China cymbal | China | china cym, china cymb, china, chinese cymbal, chinese cym, china type, china type cymbal, swish, swish cymbal, becken chinesisch, chinesisches becken
stack | Clap stack | Stack | clap stack, stack, cymbal stack, cym stack, stacked cymbals, stacker, trash stack, hat stack, x hat, trash cymbal, trash cym, trash hat, clapstack
sizzle | Sizzle cymbal | Sizz. Cym. | sizzle cym, sizzle cymb, sizzle, sizz cym, rivet cymbal, nietenbecken, cinese con chiodi, cymbal with rivets
""",
    "Cymbals and gongs": """
clash | Crash cymbals (a pair) | C. Cym. | clash cymbals, crash cymbals, crash cyms, clash cyms, clash cymbal, clash cym, hand cymbals, hand cyms, cymbals a 2, cymbals a2, cymb a 2, cymb a2, cym a 2, cym a2, cymbals a due, piatti a 2, piatti a2, piatti a due, piatti, p ti, piatto a 2, cymbales, cymbales a 2, cymbales frappees, becken, beckenpaar, becken paarweise, cymbals, cymbs, cyms, cymb s, cr cyms, pair of cymbals, cymbal pair, cinelli, c c, cymbaler, bekken, a2 cymbals, plates
suspended | Suspended cymbal | Susp. Cym. | sus cym, sus cymb, susp cymb, susp cymbal, sus cymbal, suspended cym, susp, sus c, s cym, s c, hanging cymbal, piatto sospeso, piatto sosp, piatti sospesi, p sosp, cymbale suspendue, cymb susp, cym susp, hangebecken, becken hangend, becken frei, hengende cymbal, hengende bekken, cymbal, cymb, cym, piatto, cymbale, soft mallet cymbal, roll cymbal, l c, large cymbal, lg cym, loose cymbal, loose cym
fingercymbal | Finger cymbals | F. Cym. | finger cymbal, finger cym, finger cyms, fing cym, zills, zill, zil, antique cymbals, antique cymbal, ant cym, fingerzimbeln, ting, tingsha
tamtam | Tam-tam | T.-t. | tam tam, tam tams, tamtam, tamtams, t t, tt, tam t, large tam tam
gong | Gong | Gong | gongs, large gong, small gong, gong ageng, opera gong, peking opera gong, chinese gong, feng gong
windgong | Wind gong | W. Gong | wind gong, wind gongs, chau gong, feng luo
tunedgong | Tuned gongs | T. Gongs | tuned gongs, tuned gong, thai gongs, thai gong, button gongs, button gong, nipple gong, nipple gongs, bossed gongs, pitched gongs, kulintang, almglocken gongs, gamelan gongs | 0 | treble
""",
    "Metal": """
triangle | Triangle | Tri. | triang, trgl, trg, tri, tria, triangel, triangolo, trgl high, triangles
trianglehigh | Triangle, small | Sm. Tri. | small triangle, small tri, high triangle, high tri, sm triangle, sm tri
tambourinebare | Tambourine without a skin | Tamb. (no skin) | headless tambourine, jingle ring, jingle stick, tambourine without skin, tambourine no skin, tambourine without head, tambourine no head, rock tambourine, pop tambourine, hi hat tambourine, hi hat jingle, tambourine ring, headless tamb, jingles
cowbell | Cowbell | C. Bell | cow bell, cow bells, cowbells, c bell, cbell, cencerro, cencerros, mambo bell, cha cha bell, kubjelle, kuhglocke, herdenglocken, almglocken, alm glocken, sonnailles, campanaccio, campanacci, campana
agogo | Agogo bells | Agogo | agogo, agogos, agogo bell, gankogui
anvil | Anvil | Anvil | amboss, enclume, incudine, ambolt, anvils, metal plate, metal pipe, metal pipes, rail
brake | Brake drum | Br. Dr. | brake dr, brake drums, brakedrum, brake, car brake, hubcap
belltree | Bell tree | Bell Tr. | belltree, bell tr, glockenbaum
marktree | Mark tree | Mk. Tree | marktree, mark tr, mk tr, wind chimes, wind ch, windchimes, bar chimes, bar chime, chime tree, chimes tree, w ch, w chimes, metal wind chimes, metal chimes, chime bars
windchimes | Wind chimes of glass, wood or bamboo | Glass Ch. | glass wind chimes, glass chimes, bamboo wind chimes, bamboo chimes, bamboo windchimes, wood chimes, wooden wind chimes, shell chimes, shell wind chimes, wood wind chimes
sleigh | Sleigh bells | Sl. Bells | sleighbells, sleigh bell, sl bells, slgh bells, sleigh b, jingle bells, schellen, schellenband, grelots, sonagli, bjeller, dombjeller, sleigh
flexatone | Flexatone | Flex. | flexaton, flex, flexatono
thunder | Thunder sheet | Th. Sheet | thundersheet, thunder sheet, donnerblech, thunder, metal sheet, steel sheet, lastra, tole
steelpan | Steel pan | St. Pan | steel pans, steel drum, steel drums, steelpan, steelpans, steeldrum, pans | 0 | treble
""",
    "Wood and stone": """
wood | Wood block | W. Bl. | wood blocks, woodblock, woodblocks, wood bl, wd bl, w block, w blocks, w b, wb, wbl, holzblock, holzblocke, hzbl, bloc de bois, wood bloc, treblokk, treblokker, blocco di legno, high wood block, low wood block
temple | Temple blocks | T. Bl. | temple block, temple bl, templeblocks, templeblock, t blocks, t block, t bl, tbl, tempelblock, tempelblocke, tempelblocks, blocs chinois, mokugyo, muyu, granite temple blocks, tempelblokker, skulls, dragon mouths
stone | Stones (granite blocks) | Stones | granite blocks, granite block, stone blocks, stones, stone, lithophone, river stones
saucer | Saucer (china) | Saucer | saucers, china saucer, teacup, tea cup, teacups, cup and saucer, crockery, porcelain, untertasse, underkopp
claves | Claves | Clv. | clave, klaves, schlagstabe, clv
castanets | Castanets | Cast. | castanet, cast, castagnettes, castagnette, castagnetten, castagnetta, nacchere, kastanjetter, kastagnetten, castanet machine
whip | Whip | Whip | slapstick, slap stick, slapsticks, frusta, fouet, peitsche, peitsch, pisk, wood clap, clapper
sticks | Sticks, struck together | Sticks | stick clicks, stick click, sticks together, click sticks, sticks clicked
""",
    "Shaken and scraped": """
tambourine | Tambourine | Tamb. | tambourines, tambo, tamb, tambn, tambour de basque, t de b, tamburin, tamburino, tamburello, tamburo basco, schellentrommel, pandereta, pandeiro, riq, skin tambourine, tambourine with skin, tambourine with head, tmb
shaker | Shaker | Shkr. | shakers, shk, shkr, large shaker, caxixi, ganza, chocalho, chocallo, afoxe shaker, tubo, sand shaker
shakersmall | Shaker, small | Sm. Shkr. | small shaker, sm shaker, high shaker, light shaker
eggshaker | Egg shaker | Egg | egg shakers, egg, eggs, shaker egg, shaker eggs, egg maraca
maracas | Maracas | Mrcs. | maraca, marac, rumbakugeln, maraccas, rumba balls
cabasa | Cabasa | Cab. | cabaza, cabaca, afuche, afuche cabasa, cabassa, afoxe, cab
guiro | Guiro | Guiro | guiros, reco reco, rasp, raspador, rape guiro, scraper, gourd
ratchet | Ratchet | Ratch. | ratsche, rassel, raganella, crecelle, cog rattle, rattle, knarre, skralle, ratch
vibraslap | Vibraslap | Vbslp. | vibra slap, vibslap, vibra slp, v slap, vslap, quijada, jawbone
rainstick | Rainstick | Rain St. | rain stick, rainsticks, regnstokk, regenstab, regenmacher, rain tree
""",
    "Skins played by hand": """
bongo | Bongos | Bgo. | bongo, bongoes, bongo drums, bng, bgo, bongotrommer
conga | Congas | Cga. | conga, conga drums, conga drum, tumba, tumbas, tumbadora, quinto, cga
timbale | Timbales | Timb. | timbale, timbalitos, creole timbales, latin timbales, timb
djembe | Djembe | Djembe | djembes, jembe, djembe drum
darbuka | Darbuka | Darb. | darbouka, darabuka, darabukka, dumbek, doumbek, derbakke, tabla egyptian, goblet drum
cajon | Cajon | Cajon | cajons, kajon, cajon box
cuica | Cuica | Cuica | quica, friction drum, lion s roar, lions roar, string drum, lowengebrull, tambour a corde, rugghio di leone
""",
    "Mallets": """
glockenspiel | Glockenspiel | Glock. | glock, glockensp, glocken, glk, glsp, gl sp, gl spiel, gspl, glockspl, orchestra bells, orch bells, bells, bls, song bells, campanelli, campanette, cmplli, jeu de timbres, j de t, stahlspiel, klokkespill, kl spill, keyed glockenspiel, bell lyre | 24 | treble
xylophone | Xylophone | Xyl. | xylo, xyl, xylofon, xylophon, xilofono, silofono, xyloph, piccolo xylophone | 12 | treble
vibraphone | Vibraphone | Vib. | vibes, vib, vibe, vibr, vbf, vibraharp, vibrafon, vibraphon, vibrafono, vbph | 0 | treble
marimba | Marimba | Mar. | mar, mba, mrb, marimbas, bass marimba, marimbafon, marimbaphone, marb | 0 | treble bass
chimes | Tubular bells | T. Bells | tub bells, tub b, tubular b, tubular chimes, tubular bell, tubular, chimes, chime, t bells, orchestral chimes, campane, campana tubolare, campane tubolari, cloches, cloches tubulaires, glocken rohren, rohrenglocken, rohrengl, rorklokker, rorkl, church bells, church bell, kirkeklokker, concert chimes, t b | 0 | treble
crotales | Crotales | Crot. | crotale, crot, crtl, crotali, cymbales antiques, cymb ant, zimbeln, antike zimbeln, cimbalini, tuned antique cymbals | 24 | treble
handchimes | Hand bells or hand chimes | H. Bells | hand bells, handbells, hand bell, handbell, hand chimes, handchimes, handglocken, handklokker, choir chimes | 12 | treble
balafon | Balafon | Bal. | balaphone, gyil, amadinda, african xylophone | 0 | treble
kalimba | Kalimba | Kal. | mbira, thumb piano, sansa, marimbula | 0 | treble
glasses | Glasses, bowed or rubbed | Glasses | glass harmonica, glass harp, wine glasses, crystal glasses, tuned glasses, water glasses, singing glasses, crystal goblets, glassharmonika, singing bowl, singing bowls, temple bowls, temple bells | 0 | treble
""",
    "Effects": """
ocean | Ocean drum | Ocean Dr. | ocean dr, wave drum, sea drum, geophone, havtromme
windmachine | Wind machine | Wind M. | wind mach, aeoliphone, eoliphone, windmaschine, macchina del vento, eolifono, vindmaskin, machine a vent
whistle | Whistle | Whis. | police whistle, samba whistle, referee whistle, pea whistle, fischietto, sifflet, trillerpfeife, floyte signal, whistles, apito, acme whistle
slidewhistle | Slide whistle | Sl. Whis. | slide wh, swanee whistle, swannee whistle, swanee, lotosflote, flute a coulisse, flauto a culisse, piston flute
siren | Siren | Siren | sirene, sirena, hand siren, mouth siren, siren whistle, sirens
""",
    "Body": """
clap | Hand clap | Clap | hand claps, handclap, handclaps, clap, claps, clapping, clap hands, klapp, handeklatschen, palmas
fingersnap | Finger snap | Snap | finger snaps, finger click, finger clicks, snaps, snap, snap fingers, knips
stomp | Foot stomp | Stomp | stomp, stomps, foot stamp, stamp, foot stomps, stamp foot, feet, tramp
thigh | Body slap | Slap | thigh slap, body slap, body percussion, pat, pats, thighs, lap, patsch, patschen, chest
""",
}
# The two that are played by percussionists and are no percussion.
_KEYBOARDS = """
piano | Piano | Pno. | pno, pf, pianoforte, klavier, flygel, upright piano, grand piano, toy piano | 0 | treble bass
celesta | Celesta | Cel. | celeste, cel, music box, spieldose | 12 | treble bass
"""


def plain(text: str) -> str:
    """Small letters and figures with one space between: "S.Dr.", "S. Dr." and
    "s dr" are the same."""
    text = text.casefold().replace("ø", "o").replace("æ", "ae").replace("ł", "l").replace("&", " and ").replace("+", " and ")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _rows(block: str, family: str):
    for line in block.strip().splitlines():
        key, name, short, words, *more = [cell.strip() for cell in line.split("|")]
        said = tuple(dict.fromkeys([plain(name), plain(short), *(plain(w) for w in words.split(","))]))
        yield Instrument(key, name, short, family, tuple(w for w in said if w),
                         int(more[0]) if more else None, tuple(more[1].split()) if more else ("percussion",))


ALL: tuple[Instrument, ...] = tuple(one for family, block in _LISTED.items() for one in _rows(block, family)) + tuple(_rows(_KEYBOARDS, "Keyboards"))
BY_KEY = {one.key: one for one in ALL}

# What is said of how it is played: what comes after it is played that way
# until something else is said or another instrument is asked for.
_WAYS = {
    "snaresoff": "snares off, snare off, without snares, no snares, senza corde, senza corda, sans timbre, sans timbres, ohne schnarrsaiten, ohne schnarr, uten seider, uten snares, snares released",
    "snareson": "snares on, snare on, with snares, con corde, avec timbre, avec timbres, mit schnarrsaiten, med seider",
    "brush": "with brushes, brushes, w brushes, brush, with brush, wire brushes, wire brush, con spazzole, spazzole, balais, avec balais, mit besen, besen, med visper, visper",
    "soft": "soft st, soft mallets, soft mallet, with soft mallets, w soft mallets, soft sticks, with soft sticks, w soft sticks, soft beaters, soft beater, with soft beaters, yarn mallets, with yarn mallets, yarn, felt mallets, "
            "with felt mallets, felt sticks, timp mallets, timpani mallets, with timp mallets, with timpani mallets, timpani sticks, with timp sticks, with timpani sticks, sponge sticks, sponge mallets, sponge stick, bacchette morbide, bacch morbide, "
            "bacchette di spugna, bacch di spugna, baguettes d eponge, baguettes douces, baguette d eponge, mailloche, schwammschlagel, schwammschl, weiche schlagel, myke koller, myke kolle, med myke koller, soft, with mallets, w mallets, mallets",
    "medium": "medium st, medium hard st, med hard st, medium mallets, med mallets, with medium mallets, cord mallets, medium rubber mallets, med hard mallets, medium sticks, med sticks, medium hard mallets",
    "hard": "hard st, hard mallets, hard mallet, with hard mallets, w hard mallets, hard sticks, with hard sticks, rubber mallets, hard rubber mallets, plastic mallets, acrylic mallets, hard plastic mallets, wooden mallets, wood mallets, "
            "harte schlagel, harde koller, bacchette dure, baguettes dures",
    "brass": "brass mallets, metal mallets, with brass mallets, with metal mallets, brass beaters, brass, metal beaters, metal beater",
    "sticks": "with sticks, w sticks, snare sticks, with snare sticks, w snare sticks, s d sticks, wooden sticks, wood sticks, with wooden sticks, with wood sticks, with stick, w stick, drum sticks, drumsticks, with drum sticks, side drum sticks, with side drum sticks, stick, "
              "bacchette di legno, baguettes de bois, baguette de bois, mit holzschlagel, holzschlagel, holzschl, mit schlagel, med stikker, trestikker, sticks, with s d sticks, wood stick",
    "bow": "bowed, with bow, w bow, with a bow, bow, arco, con arco, coll arco, col arco, avec archet, archet, l archet, mit bogen, mit dem bogen, gestrichen, med bue, strykes, with double bass bow, with bass bow, with cello bow",
    "rim": "on rim, on the rim, rim, rims, on rims, rim click, rim clicks, cross stick, cross sticks, x stick, side stick, sidestick, crossstick, rim knock, sul bordo, sul cerchio, auf dem rand, sur le bord, sur le cercle, pa kanten",
    "rimshot": "rim shot, rim shots, rimshot, rimshots, r s, rand schlag, gun shot",
    "bell": "on the bell, on bell, on dome, on the dome, bell, dome, sulla cupola, on the cup, kuppel, sur le dome, pa klokken",
    "edge": "edge, on the edge, at the edge, near the edge, at edge, near edge, with fingers, w fingers, with fingertips, fingertips, fingers, finger, on the jingles, fingers on edge, hit on edge, hit on the edge",
    "scrape": "scrape, scraped, scrape with coin, scrape with metal, with coin, scrape with triangle beater, scrape with tri beater, with triangle beater, coin, scraping, gratter, kratzen, raschiare, skrap",
    "shut": "choke, choked, damp, damped, dampened, dampen, muffled, muted, mute, stopped, secco, sec, dry, etouffe, etouffer, gedampft, abgedampft, coperto, coperti, dempet, demp, muffle, staccato, con sord, con sordino, con sordini, mit dampfer, avec sourdine, avec sourdines",
    "superball": "superball, superballs, with superball, w superball, superball mallet, superball mallets, friction mallet, friction mallets, rubber ball",
    "pizz": "pizz, pizzicato, pizzicati",
    "trem": "trem, tremolo, tremolando, tremoli",
    "open": "l v, lv, let ring, let vibrate, laissez vibrer, laisser vibrer, lasciar vibrare, lasc vibr, klingen lassen, open, klinge, laissez, unmuffled, undamped, la klinge, senza sord, senza sordino, senza sordini, ohne dampfer, sans sourdine, sans sourdines",
    "shake": "shake, shaken, shaking, shake roll, with shake, agite, scuotere, schutteln, rist",
    "thumb": "thumb roll, thumb rolls, thumb, with thumb, thumbroll, finger roll, rub, rubbed, rub with thumb, friction roll, strusciato, frotte, frottez, daumenwirbel, tommelvirvel",
    "dead": "dead stroke, dead strokes, dead sticks, dead stick, deadstroke, dead stroked, press into bar, pressed",
    "motor": "motor on, with motor, w motor, con motore, avec moteur, mit motor, slow motor, fast motor, medium motor, motor slow, motor fast, vibrato on, with vibrato, w vib, motor",
    "nomotor": "motor off, no motor, without motor, senza motore, sans moteur, ohne motor, senza vibrato, no vib, no vibrato",
    "plain": "ord, ordinario, nat, naturale, normal, norm, normale, as before, come prima, regular, modo ord, modo ordinario, ordinary, naturel, gewohnlich, vanlig, skin, on the skin, on skin, head, on head, on the head, centre, in the centre, center, in the center, snares, non rim, no rim, not rim, off rim, off the rim",
}

# What joins names on a line and names nothing.
_JOIN = frozenset("""to take change muta in and or then with on off the a an of from back now also same only solo soli tutti player players play plays
1 2 3 4 5 6 7 8 9 one two three four five six high low large small medium med lg sm big higher lower highest lowest hi lo mid deep dark bright light heavy thin thick
i ii iii iv as before for both each all set pair mounted opt optional if available ad lib new other same w over under il la le les un une di da en et und mit auf zu nach prendre prendete prende
prend nehmen nimmt til ta bytt skift og med opt inch inches pitched unpitched indefinite tuned concert orchestral poss possible""".split())

# One name, two instruments: it is taken as the first of them and asked about.
EITHER = {"bells": ("glockenspiel", "chimes"), "bls": ("glockenspiel", "chimes"), "t b": ("chimes", "temple"), "tam": ("tamtam", "tambourine"), "blocks": ("wood", "temple"),
          "block": ("wood", "temple"), "bl": ("wood", "temple"), "glocken": ("glockenspiel", "chimes"), "t t": ("tamtam", "tom"), "tt": ("tamtam", "tom"), "cymbal": ("suspended", "crash"),
          "timb": ("timbale", "timpani"), "s c": ("suspended", "clash"), "campana": ("chimes", "cowbell"), "rattle": ("ratchet", "maracas"), "c c": ("clash", "crash"),
          "mallets": ("marimba", "vibraphone", "xylophone", "glockenspiel"), "drum": ("snare", "bass", "tom")}
# of those, the ones that are nearly always the first: played so and not asked about
_USUAL = frozenset(("t t", "tt", "cymbal", "s c", "c c", "mallets"))

_PLURAL = r"(?:s|es|er|e)?"


def _pattern(words: str) -> str:
    """Single letters may stand together ("SD") and a long word in the plural."""
    parts = words.split()
    out = parts[0]
    for before, after in zip(parts, parts[1:]):
        out += (" ?" if len(before) == 1 or len(after) == 1 and before.isalpha() and len(before) < 4 else " ") + after
    return out + (_PLURAL if len(parts[-1]) >= 4 else "")


@dataclass(frozen=True)
class Named:
    what: str                             # an instrument's key or a way's
    way: bool
    start: int                            # in `plain(text)`
    end: int
    word: str


@lru_cache(maxsize=1)
def _compiled():
    held: dict[str, list[tuple[str, bool, str]]] = {}
    for one in ALL:
        for words in one.words:
            held.setdefault(words, []).append((one.key, False, words))
    for words, either in EITHER.items():
        held[words] = [(either[0], False, words)]
    for key, said in _WAYS.items():
        for words in (w.strip() for w in said.split(",")):
            held.setdefault(words, []).append((key, True, words))
    out = []
    for words, meant in held.items():
        out.append((re.compile(rf"(?<![a-z0-9]){_pattern(words)}(?![a-z0-9])"), meant[0]))
    return out


@lru_cache(maxsize=4096)
def named(text: str) -> tuple[Named, ...]:
    """Every instrument and way of playing in a line of text, in its order;
    where names lie over each other the longest is meant, and one that is
    called just that before one in the plural ("Crash Cymbals")."""
    said = plain(text)
    found = []
    for pattern, (what, way, words) in _compiled():
        for at in pattern.finditer(said):
            found.append(Named(what, way, at.start(), at.end(), words))
    # a way of playing is only one where nothing is called that
    found.sort(key=lambda n: (n.start - n.end, n.way, -len(n.word), n.start))
    taken: list[Named] = []
    for one in found:
        if all(one.end <= other.start or one.start >= other.end for other in taken):
            taken.append(one)
    return tuple(sorted(taken, key=lambda n: n.start))


def in_text(text: str) -> tuple[str, ...]:
    """The instruments a line names, each once."""
    return tuple(dict.fromkeys(n.what for n in named(text) if not n.way))


def ways_in(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(n.what for n in named(text) if n.way))


def rest_of(text: str) -> list[str]:
    """The words of a line that are no instrument's, no way of playing and do
    not join those."""
    said = plain(text)
    for one in reversed(named(text)):
        said = said[:one.start] + " " + said[one.end:]
    return [word for word in said.split() if word not in _JOIN]


_CHANGE = re.compile(r"^(to|take|muta in|muta|change to|switch to|prendre|prenez|nehmen|nimm|zu|til|ta|bytt til|skift til|back to|move to)\s+(?=\w)")


def is_change(text: str) -> bool:
    """A line that says which instrument to play and nothing else ("To Xylo.",
    "+ Sus. Cym. with sticks"), known or not where it says "to"."""
    return bool(in_text(text)) and not rest_of(text)


def asks_for(text: str) -> str | None:
    """What a line that says "To ..." asks for, as printed."""
    found = re.match(r"^\W*(to|take|muta(?:\s+in)?|change to|switch to|prendre|prenez|nehmen|til|ta|bytt til|skift til)\s+(?=[^\W\d_])", text, re.IGNORECASE)
    return text[found.end():].strip(" .:()[]") if found else None


_ANY = re.compile(r"^(perc|percussion|percussione|percussions|slagverk|schlagzeug|schlagwerk|batterie|batteria|set|setup|multi|multiperc|multi percussion)(\s+(i|ii|iii|\d))?$")


def is_any(text: str) -> bool:
    """ "To Perc.": back to the staff whose places are the instruments."""
    return _ANY.match(plain(asks_for(text) or text)) is not None


# How much like a name a word that was read off a page has to be to offer it.
ALIKE = 0.72


# And for the whole line to be asked about as one, where nothing says it is.
# On 26 names misread by one letter or two and 50 other lines of a part, looking
# at parts of a line too asked about "Dark waters" and "like a clock".
A_NAME = 0.75


def like(text: str, most: int = 5, whole: bool = False) -> list[str]:
    """The instruments a text that names none reads nearest to, best first: to
    be offered to a person, never taken.  `whole`: the line is nothing but the
    name (`A_NAME`)."""
    said = plain(asks_for(text) or text)
    if not said:
        return []
    best: dict[str, float] = {}
    for one in ALL:
        for words in one.words:
            if len(words) < 3:
                continue
            ratio = difflib.SequenceMatcher(None, said, words, autojunk=False).ratio()
            # a short name in a longer line
            if not whole and len(words) >= 4 and len(said) > len(words) + 2:
                for k in range(len(said.split())):
                    piece = " ".join(said.split()[k:k + len(words.split())])
                    ratio = max(ratio, 0.97 * difflib.SequenceMatcher(None, piece, words, autojunk=False).ratio())
            best[one.key] = max(best.get(one.key, 0.0), ratio)
    return [key for key in sorted(best, key=lambda k: -best[k]) if best[key] >= (A_NAME if whole else ALIKE)][:most]


def unsure(text: str) -> tuple[str, ...]:
    """The instruments a line could mean where its name is two instruments'."""
    out: list[str] = []
    for one in named(text):
        if not one.way and one.word in EITHER and one.word not in _USUAL:
            out += EITHER[one.word]
    return tuple(dict.fromkeys(out))


def lexicon(shortest: int) -> tuple[frozenset[str], frozenset[str]]:
    """The words there are in the names, and in the ways of playing, of so
    many letters or more."""
    return (frozenset(word for one in ALL for said in one.words for word in said.split() if len(word) >= shortest),
            frozenset(word for said in _WAYS.values() for word in re.split(r"[,\s]+", said) if len(word) >= shortest))


def listed() -> list[dict]:
    """The list as the app has it."""
    return [{"key": one.key, "name": one.name, "short": one.short, "family": one.family,
             "words": [w for w in one.words if w not in (plain(one.name), plain(one.short))],
             **({"written": one.written} if one.pitched else {}), "clefs": list(one.clefs)} for one in ALL]
