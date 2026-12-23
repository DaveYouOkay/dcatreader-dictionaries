"""JMdict and KANJIDIC2 (EDRDG) -> Japanese-English dictionary.

Recipe settings (`[source]`):
  max_rank   keep only words at least this common (see `priority_rank`); all words if left out
"""

import gzip
import re
import xml.etree.ElementTree as ET

JMDICT_URL = "https://www.edrdg.org/pub/Nihongo/JMdict_e.gz"
KANJIDIC_URL = "https://www.edrdg.org/kanjidic/kanjidic2.xml.gz"

XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}
ENTITY_DECL = re.compile(r'<!ENTITY\s+([\w-]+)\s+"([^"]*)">')
ENTITY_REF = re.compile(r"&([\w-]+);")


def raw_entity_events(path, tags):
    """Parses a JMdict-style file, keeping entity references as their *names*
    (`&v5k;` -> `v5k`) instead of expanding them. Fills `tags` with name -> description.
    Yields (event, element) from an XMLPullParser."""
    parser = ET.XMLPullParser(events=("end",))
    created = None
    in_dtd = True
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if in_dtd:
                m = ENTITY_DECL.search(line)
                if m:
                    tags[m.group(1)] = m.group(2)
                if line.startswith("]>"):
                    in_dtd = False
                continue
            if created is None and "created:" in line:
                created = line.split("created:", 1)[1].strip(" ->\n")
            line = ENTITY_REF.sub(lambda m: m.group(0) if m.group(1) in XML_ENTITIES else m.group(1), line)
            parser.feed(line)
            yield from parser.read_events()
    parser.close()
    yield ("created", created)


def priority_rank(pris):
    """Lower is more common. nfNN (news frequency band, 1..48) wins when present."""
    rank = 1000
    for p in pris:
        if p.startswith("nf"):
            rank = min(rank, int(p[2:]))
        elif p in ("news1", "ichi1", "spec1", "gai1"):
            rank = min(rank, 50)
        elif p in ("news2", "ichi2", "spec2", "gai2"):
            rank = min(rank, 100)
    return rank


def entry_json(e):
    """Compact entry:
    {"k": [{"t": text, "c": common?, "i": [info]}],
     "r": [{"t": text, "c": common?, "i": [info], "n": no-kanji?, "x": [kanji it applies to]}],
     "s": [{"p": [pos], "g": [glosses], "m": [misc], "f": [field], "d": [dialect],
            "i": "info", "x": [see also], "k": [only for kanji], "r": [only for readings]}]}
    Empty fields are left out."""
    kanji, readings, senses = [], [], []
    forms = []  # (text, rank)
    for k in e.findall("k_ele"):
        t = k.findtext("keb")
        rank = priority_rank([p.text for p in k.findall("ke_pri")])
        item = {"t": t}
        if rank <= 100:
            item["c"] = 1
        info = [i.text for i in k.findall("ke_inf")]
        if info:
            item["i"] = info
        kanji.append(item)
        forms.append((t, rank))
    for r in e.findall("r_ele"):
        t = r.findtext("reb")
        rank = priority_rank([p.text for p in r.findall("re_pri")])
        item = {"t": t}
        if rank <= 100:
            item["c"] = 1
        info = [i.text for i in r.findall("re_inf")]
        if info:
            item["i"] = info
        if r.find("re_nokanji") is not None:
            item["n"] = 1
        restr = [x.text for x in r.findall("re_restr")]
        if restr:
            item["x"] = restr
        readings.append(item)
        forms.append((t, rank))
    pos = []
    for s in e.findall("sense"):
        new_pos = [p.text for p in s.findall("pos")]
        if new_pos:
            pos = new_pos  # JMdict: a sense without <pos> keeps the previous sense's
        glosses = [g.text for g in s.findall("gloss") if g.text]
        if not glosses:
            continue
        item = {"p": pos, "g": glosses}
        for key, tag in (("m", "misc"), ("f", "field"), ("d", "dial"), ("x", "xref"), ("k", "stagk"), ("r", "stagr")):
            vals = [x.text for x in s.findall(tag) if x.text]
            if vals:
                item[key] = vals
        info = "; ".join(x.text for x in s.findall("s_inf") if x.text)
        if info:
            item["i"] = info
        senses.append(item)
    d = {"k": kanji, "r": readings, "s": senses}
    if not kanji:
        del d["k"]
    return d, forms


def kanji_json(c):
    """{"s": strokes, "g": grade, "j": old JLPT level, "f": frequency rank,
        "on": [...], "kun": [...], "na": [nanori], "m": [English meanings]}"""
    misc = c.find("misc")
    d = {}
    for key, tag in (("s", "stroke_count"), ("g", "grade"), ("j", "jlpt"), ("f", "freq")):
        v = misc.findtext(tag) if misc is not None else None
        if v:
            d[key] = int(v)
    rm = c.find("reading_meaning")
    if rm is not None:
        on, kun, meanings = [], [], []
        for g in rm.findall("rmgroup"):
            for r in g.findall("reading"):
                if r.get("r_type") == "ja_on":
                    on.append(r.text)
                elif r.get("r_type") == "ja_kun":
                    kun.append(r.text)
            meanings += [m.text for m in g.findall("meaning") if m.get("m_lang") is None and m.text]
        nanori = [n.text for n in rm.findall("nanori") if n.text]
        for key, vals in (("on", on), ("kun", kun), ("na", nanori), ("m", meanings)):
            if vals:
                d[key] = vals
    return d


def convert(source, fetch, out):
    """Fills `out` (a `dictfile.Writer`) and returns the date of the data."""
    max_rank = source.get("max_rank")
    tags = {}
    created = None
    for event, el in raw_entity_events(fetch(JMDICT_URL), tags):
        if event == "created":
            created = el
            continue
        if el.tag != "entry":
            continue
        seq = int(el.findtext("ent_seq"))
        d, forms = entry_json(el)
        el.clear()
        rank = min((r for _, r in forms), default=1000)
        if d["s"] and (max_rank is None or rank <= max_rank):
            out.entry(seq, rank, d, forms)
    for name, desc in tags.items():
        out.tag(name, desc)
    for _, el in ET.iterparse(gzip.open(fetch(KANJIDIC_URL)), events=("end",)):
        if el.tag == "character":
            out.kanji(el.findtext("literal"), kanji_json(el))
            el.clear()
    return created
