"""The corpus tests are written against the full Wartsilli corpus (137 files, every planted defect), while the app's
workspace reads the smaller demo corpus (config/settings.yaml). Point the tests at the full corpus unless the
environment already chooses one."""

import os
from pathlib import Path

_FULL = Path(__file__).resolve().parent.parent.parent / "wartsilli-corpus" / "corpus"
os.environ.setdefault("STORYTELLER_CORPUS_WARTSILLI", str(_FULL))
