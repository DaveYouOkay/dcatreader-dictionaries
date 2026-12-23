"""python3 -m unittest discover tests"""

import gzip
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402

JMDICT = """<?xml version="1.0"?>
<!DOCTYPE JMdict [
<!ENTITY v1 "Ichidan verb">
<!ENTITY n "noun">
]>
<!-- JMdict created: 2026-01-02 -->
<JMdict>
<entry><ent_seq>1</ent_seq><k_ele><keb>食べる</keb><ke_pri>nf05</ke_pri></k_ele><r_ele><reb>たべる</reb></r_ele>
<sense><pos>&v1;</pos><gloss>to eat</gloss></sense></entry>
<entry><ent_seq>2</ent_seq><r_ele><reb>まれ</reb></r_ele><sense><pos>&n;</pos><gloss>rare thing</gloss></sense></entry>
</JMdict>
"""
KANJIDIC = """<kanjidic2><character><literal>食</literal><misc><stroke_count>9</stroke_count></misc>
<reading_meaning><rmgroup><meaning>eat</meaning></rmgroup></reading_meaning></character></kanjidic2>"""


class Build(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, text in (("JMdict_e.gz", JMDICT), ("kanjidic2.xml.gz", KANJIDIC)):
            (self.dir / name).write_bytes(gzip.compress(text.encode()))
        self.recipe = build.load_recipe(build.ROOT / "recipes" / "ja-en-full.toml")
        self.recipe["check"] = {"たべる": "to eat"}

    def build(self):
        return build.build(self.recipe, self.dir, "r1", fetch=lambda url: self.dir / url.rsplit("/", 1)[1])

    def test_file_and_catalog_entry_agree(self):
        entry = self.build()
        packed = self.dir / "ja-en-full.db.gz"
        self.assertEqual(entry["sha256"], hashlib.sha256(packed.read_bytes()).hexdigest())
        self.assertTrue(entry["url"].endswith("/releases/download/r1/ja-en-full.db.gz"))
        self.assertEqual((entry["entries"], entry["kanji"], entry["version"]), (2, 1, "2026-01-02"))

        data = gzip.decompress(packed.read_bytes())
        self.assertEqual((entry["download_bytes"], entry["installed_bytes"]), (packed.stat().st_size, len(data)))
        (self.dir / "x.db").write_bytes(data)
        db = sqlite3.connect(self.dir / "x.db")
        self.addCleanup(db.close)
        meta = dict(db.execute("SELECT key, value FROM meta"))
        self.assertEqual((meta["format"], meta["id"], meta["source_lang"], meta["entries"]), ("2", "ja-en-full", "ja", "2"))
        self.assertEqual(json.loads(db.execute("SELECT d FROM entry WHERE id = 1").fetchone()[0])["s"], [{"p": ["v1"], "g": ["to eat"]}])
        self.assertEqual(self.build(), entry, "same input, same file")

    def test_max_rank_keeps_common_words(self):
        self.recipe["source"]["max_rank"] = 100
        self.assertEqual(self.build()["entries"], 1)

    def test_wrong_content_is_not_released(self):
        self.recipe["check"] = {"たべる": "to drink"}
        with self.assertRaisesRegex(build.BuildError, "to drink"):
            self.build()
        new = [{"id": "a", "entries": 80}]
        with self.assertRaisesRegex(build.BuildError, "only 80 words"):
            build.check_against({"dictionaries": [{"id": "a", "entries": 100}]}, new)
        build.check_against({"dictionaries": [{"id": "a", "entries": 85}, {"id": "retired", "entries": 9}]}, new)

    def test_every_recipe_is_complete(self):
        for path in (build.ROOT / "recipes").glob("*.toml"):
            recipe = build.load_recipe(path)
            self.assertTrue((build.ROOT / "converters" / f"{recipe['source']['converter']}.py").exists(), path.name)


if __name__ == "__main__":
    unittest.main()
