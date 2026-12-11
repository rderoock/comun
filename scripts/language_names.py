"""Add a name for every language Omnilingual covers to comun/languages.json.

The Oaxacan-region entries already there, with their Spanish names, are kept. The rest get their
ISO 639-3 name in English, used for Spanish too; a group can give its language its own name in
the charter (names:). Needs pycountry and the omnilingual_asr package:

    pip install pycountry && python3 scripts/language_names.py
"""

import json
from collections import Counter
from pathlib import Path

import pycountry
from omnilingual_asr.models.wav2vec2_llama.lang_ids import supported_langs

path = Path(__file__).resolve().parent.parent / "comun" / "languages.json"
names = json.loads(path.read_text(encoding="utf-8"))
scripts = Counter(code.split("_")[0] for code in supported_langs)

for code in supported_langs:
    if code in names:
        continue
    iso, script, *variety = code.split("_")      # a few carry a dialect: ell_Grek_cypr1249
    name = pycountry.languages.get(alpha_3=iso).name
    if scripts[iso] > 1:
        name += f" ({' '.join(variety) or pycountry.scripts.get(alpha_4=script).name})"
    names[code] = {"en": name, "es": name}

path.write_text(json.dumps(dict(sorted(names.items())), ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
print(f"{len(names)} languages in {path.name}")
