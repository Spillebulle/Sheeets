"""Which file is which stroke of Wilkinson Audio's Naked Drums: `tools/sounds.naked.json`.

    python tools/naked_map.py <cache folder>

The SFZ port (sfzinstruments/WilkinsonAudio.NakedDrums, kinwie) names its
samples as the Kontakt original's monolith did: the drum is not in the name,
and one drum's microphones carry unrelated four-letter codes
("-TopOne_Black_D2_10_one-NDOX.flac" is a stroke of the snare's first top
microphone).  Its `Data` folder says which is which: a group file per drum
and microphone (`group/snare_top1.txt`), each key's `file/<code>.txt`
(microphone, articulation, velocity names, codes) and `region/v<n>.txt`
(the velocity layers and the ten round robins).  This reads them at the
commit `make_sounds.SOURCES["NK"]` names and writes, for each drum and key,
each microphone's files by layer (soft to loud) and take, as the sample
names the port's own SFZ plays.  `make_sounds.naked` builds sounds from it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_sounds import HERE, SOURCES, Library, _get  # noqa: E402

DATA = "Wilkinson Audio/Naked Drums/Data"
# the microphones kept: each drum's own (direct) and the overheads, as `naked` mixes them
MICS = ("di", "in", "sub", "top1", "top2", "bot", "oh")


def main() -> None:
    cache = Path(sys.argv[1])
    repo, commit = SOURCES["NK"]
    have = {p.rsplit("/", 1)[-1] for p in Library("NK", cache).files}
    keep = cache / "NK" / "data"
    keep.mkdir(parents=True, exist_ok=True)

    def text(path: str) -> str:
        here = keep / path.replace("/", "_")
        if not here.exists():
            here.write_bytes(_get(f"https://raw.githubusercontent.com/{repo}/{commit}/{DATA}/{path}".replace(" ", "%20")))
        return here.read_text(encoding="utf8")

    keys = dict(re.findall(r"#define \$(KEY_\w+) (\d+)", text("keymap.txt")))
    tree = json.loads((cache / "NK" / "tree.json").read_text(encoding="utf8"))["tree"]
    groups = sorted(e["path"].rsplit("/", 1)[1][:-4] for e in tree if e["path"].startswith(f"{DATA}/group/"))
    out: dict = {}
    for group in groups:
        drum, mic = group.split("_", 1)
        if mic not in MICS:
            continue
        for part in text(f"group/{group}.txt").split("<group>")[1:]:
            key = re.search(r"key=\$(\w+)", part)[1]
            names = dict(re.findall(r"#define \$(\w+) (\S+)", text(f"file/{re.search(r'file/(\w+)[.]txt', part)[1]}.txt")))
            layers: dict = {}
            rr = None
            for line in text(f"region/{re.search(r'region/(\w+)[.]txt', part)[1]}.txt").splitlines():
                if m := re.match(r"#define \$RR (\w+)", line):
                    rr = m[1]
                elif (m := re.search(r"sample=\$MIC_\$ART_\$VEL(\d)_\$RR-\$CODE_(\d+)", line)) and f"CODE_{m[2]}" in names:
                    name = f"{names['MIC']}_{names['ART']}_{names['VEL' + m[1]]}_{rr}-{names['CODE_' + m[2]]}.flac"
                    name = name if name in have else "-" + name
                    if name not in have:
                        raise SystemExit(f"{group} {key}: no {name}")
                    layers.setdefault(int(m[1]), []).append(name)
            # a key's first group is its stroke; a later one on the same key is its choke
            out.setdefault(f"{drum} {keys[key]}", {}).setdefault(mic, [layers[k] for k in sorted(layers)])
    (HERE / "sounds.naked.json").write_text(json.dumps(out, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")
    print(len(out), "drums and keys")


if __name__ == "__main__":
    main()
