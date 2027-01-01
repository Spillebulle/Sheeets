"""The made-up parts of `seed_some.py` and a long one, in a fresh data folder.   python seed.py <several-parts checkout> <data folder>"""
import os, pathlib, runpy, sys
from xml.etree import ElementTree as ET
tree, data = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
data.mkdir(parents=True, exist_ok=True); os.chdir(tree); sys.argv = ["seed_some.py", str(data)]
had = runpy.run_path(str(tree / "app/tools/seed_some.py"))
long = had["part"](*(had["many"] * 6)); ET.indent(long); long.write(data / "long.musicxml", encoding="UTF-8", xml_declaration=True)
print(len(had["many"]) * 6, "bars in the long one")
