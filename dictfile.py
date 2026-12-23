"""Writes and checks dictionary files: SQLite databases that DcatReader opens.

Format 2:
  meta(key, value)      id, name, source_lang, target_lang, version, attribution, license,
                        format, entries, kanji
  tag(name, desc)       codes used in entries (v5k, uk, ...) -> descriptions
  entry(id, rank, d)    d = compact JSON, below
  form(text, id, rank)  every spelling that finds an entry -> entry id
  kanji(c, d)           d = compact JSON, see converters/jmdict.py

`rank` is lower for more common words: 1-100 for common ones, 1000 when unknown.

An entry, with empty fields left out:
  {"k": [{"t": text, "c": common?, "i": [info]}],             spellings
   "r": [{"t": text, "c": common?, "i": [info],               readings
          "n": not for a spelling?, "x": [spellings it applies to]}],
   "s": [{"p": [part of speech], "g": [meanings],             senses
          "m": [misc], "f": [field], "d": [dialect], "i": "info"}]}

If the format changes, change FORMAT here and FORMAT_VERSION in DcatReader's
rust-core/src/dictionary/mod.rs. Apps that are already installed can't read a newer format.
"""

import json
import os
import sqlite3

FORMAT = 2
META = ("id", "name", "source_lang", "target_lang", "attribution", "license")

SCHEMA = """
PRAGMA journal_mode = OFF;
PRAGMA synchronous = OFF;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tag (name TEXT PRIMARY KEY, desc TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE entry (id INTEGER PRIMARY KEY, rank INTEGER NOT NULL, d TEXT NOT NULL);
CREATE TABLE form (text TEXT NOT NULL, id INTEGER NOT NULL, rank INTEGER NOT NULL,
                   PRIMARY KEY (text, id)) WITHOUT ROWID;
CREATE TABLE kanji (c TEXT PRIMARY KEY, d TEXT NOT NULL) WITHOUT ROWID;
"""


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Writer:
    """What a converter fills."""

    def __init__(self, path):
        if os.path.exists(path):
            os.remove(path)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def entry(self, id, rank, data, forms):
        """`forms`: (spelling, rank) pairs that find this entry."""
        self.db.execute("INSERT INTO entry VALUES (?, ?, ?)", (id, rank, compact(data)))
        self.db.executemany("INSERT OR IGNORE INTO form VALUES (?, ?, ?)", [(t, id, r) for t, r in forms])

    def tag(self, name, desc):
        self.db.execute("INSERT INTO tag VALUES (?, ?)", (name, desc))

    def kanji(self, literal, data):
        self.db.execute("INSERT INTO kanji VALUES (?, ?)", (literal, compact(data)))

    def finish(self, recipe, version):
        count = lambda table: self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        meta = {key: recipe[key] for key in META}
        meta |= {"format": FORMAT, "version": version, "entries": count("entry"), "kanji": count("kanji")}
        self.db.executemany("INSERT INTO meta VALUES (?, ?)", [(k, str(v)) for k, v in meta.items()])
        self.db.commit()
        self.db.execute("VACUUM")
        self.db.close()
        return meta


def problems(path, words):
    """What is wrong with a finished file, as a list of sentences. `words`: spelling -> a
    meaning it must have."""
    db = sqlite3.connect(path)
    found = []
    if (state := db.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
        found.append(f"damaged database: {state}")
    for word, meaning in words.items():
        rows = db.execute("SELECT e.d FROM form f JOIN entry e ON e.id = f.id WHERE f.text = ?", (word,))
        if not any(meaning in s["g"] for (d,) in rows for s in json.loads(d)["s"]):
            found.append(f"{word} doesn't mean “{meaning}”")
    db.close()
    return found
