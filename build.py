#!/usr/bin/env python3
"""Builds the dictionaries described in recipes/ and the catalog DcatReader reads.

  ./build.py                   all of them
  ./build.py ja-en-common      only these; the catalog then lists only these

Writes dist/<id>.db.gz and dist/catalog.json. Source files are downloaded once and kept in
cache/; delete that folder to get newer ones. Needs only Python 3.11 or later.
"""

import argparse
import datetime
import gzip
import hashlib
import importlib
import json
import os
import re
import shutil
import sys
import tomllib
import urllib.request
from pathlib import Path

import dictfile

ROOT = Path(__file__).resolve().parent
CATALOG_FORMAT = 1
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "DaveYouOkay/dcatreader-dictionaries")
RECIPE_KEYS = (*dictfile.META, "description", "check", "source")
# A dictionary that loses more of its words than this since the last release is a broken build.
MAX_LOSS = 0.1


class BuildError(Exception):
    pass


def load_recipe(path):
    recipe = tomllib.loads(path.read_text("utf-8"))
    recipe["id"] = path.stem
    if missing := [k for k in RECIPE_KEYS if not recipe.get(k)]:
        raise BuildError(f"{path.name}: missing {', '.join(missing)}")
    if not re.fullmatch(r"[a-z0-9-]+", path.stem):
        raise BuildError(f"{path.name}: use only a-z, 0-9 and - in the name")
    return recipe


def fetch(url):
    """The file at `url`, downloaded into cache/ if it isn't there yet."""
    path = ROOT / "cache" / url.rsplit("/", 1)[1]
    if not path.exists():
        print(f"downloading {url}", file=sys.stderr)
        path.parent.mkdir(exist_ok=True)
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        part.replace(path)
    return path


def compress(path):
    """Writes `path`.gz, the same bytes each time, and returns it."""
    out = path.with_name(path.name + ".gz")
    with open(path, "rb") as f, open(out, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as z:
        shutil.copyfileobj(f, z)
    return out


def build(recipe, dist, release, fetch=fetch):
    """Builds and checks one dictionary; returns its catalog entry."""
    source = recipe["source"]
    converter = importlib.import_module(f"converters.{source['converter']}")
    db = dist / f"{recipe['id']}.db"
    writer = dictfile.Writer(db)
    version = converter.convert(source, fetch, writer)
    if not version:
        raise BuildError(f"{recipe['id']}: the source doesn't say its date")
    meta = writer.finish(recipe, version)
    if found := dictfile.problems(db, recipe["check"]):
        raise BuildError(f"{recipe['id']}: " + "; ".join(found))
    packed = compress(db)
    entry = {
        **{key: meta[key] for key in ("id", "name", "source_lang", "target_lang", "version", "format", "entries", "kanji")},
        "description": recipe["description"],
        "attribution": recipe["attribution"],
        "license": recipe["license"],
        "url": f"https://github.com/{REPOSITORY}/releases/download/{release}/{packed.name}",
        "sha256": hashlib.sha256(packed.read_bytes()).hexdigest(),
        "download_bytes": packed.stat().st_size,
        "installed_bytes": db.stat().st_size,
    }
    db.unlink()
    print(f"{entry['id']}: {entry['entries']:,} words, {entry['download_bytes'] / 1e6:.1f} MB download, {entry['installed_bytes'] / 1e6:.1f} MB installed")
    return entry


def check_against(previous, dictionaries):
    """Stops a release that would take many words away from users."""
    now = {d["id"]: d["entries"] for d in dictionaries}
    for old in previous["dictionaries"]:
        if old["id"] in now and now[old["id"]] < old["entries"] * (1 - MAX_LOSS):
            raise BuildError(f"{old['id']}: only {now[old['id']]:,} words, was {old['entries']:,}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*", metavar="ID")
    ap.add_argument("--release", default="local", help="tag of the GitHub release the files will be in")
    ap.add_argument("--previous", type=Path, help="catalog.json of the last release, to compare with")
    args = ap.parse_args()

    recipes = [load_recipe(p) for p in sorted((ROOT / "recipes").glob("*.toml"))]
    if unknown := set(args.ids) - {r["id"] for r in recipes}:
        raise BuildError(f"no recipe for {', '.join(sorted(unknown))}")
    dist = ROOT / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    dist.mkdir()
    built = [build(r, dist, args.release) for r in recipes if not args.ids or r["id"] in args.ids]
    if args.previous and args.previous.exists():
        check_against(json.loads(args.previous.read_text("utf-8")), built)
    built.sort(key=lambda d: (d["source_lang"], d["target_lang"], -d["entries"]))
    catalog = {"format": CATALOG_FORMAT, "generated": datetime.date.today().isoformat(), "dictionaries": built}
    (dist / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    try:
        main()
    except BuildError as e:
        sys.exit(f"error: {e}")
