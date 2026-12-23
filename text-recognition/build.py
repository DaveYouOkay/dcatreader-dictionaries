#!/usr/bin/env python3
"""Builds the text-recognition model DcatReader offers for download.

Downloads manga-ocr-charspot-small (https://huggingface.co/muscgab/manga-ocr-charspot, Apache-2.0),
checks it, and stores its weights in 8 bits: 44 MB becomes 11 MB. The authors' own 8-bit files use
operators that the engine in the app (rten) can't run; this one only uses standard ONNX.

Writes dist/<id>.zip and ../text-recognition.json, which the app reads from the main branch.

Usage: pip install onnx numpy && ./build.py
"""
import hashlib
import json
import os
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper

ROOT = Path(__file__).resolve().parent
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "DaveYouOkay/dcatreader-dictionaries")
LIST_FORMAT = 1
# The id must stay the same: the app uses it to recognise updates, by a later version.
INFO = {
    "format": 1,  # what the model takes and returns; the app skips those it doesn't know
    "id": "ja-manga",
    "name": "Manga text recognition",
    "version": "2026-12-22",
    "attribution": "manga-ocr-charspot-small by muscgab (Apache-2.0), stored in 8 bits",
}
DESCRIPTION = "Japanese. Reads vertical text, handwriting and whole speech bubbles much better than the built-in one"
RELEASE = f"text-recognition-{INFO['version']}"

SOURCE = "https://huggingface.co/muscgab/manga-ocr-charspot/resolve/2727722459d7878ea17440ca8e47612179ba47cc/"
FILES = {
    "small/model.onnx": "14972b161001aa49eaa4923b611c298f57fb079eee031e1c28db2960d732a4f4",
    "small/vocab.json": "9f72fc7852b1432bcb61b3b94b2e4cd8abef52b01e9051550a6a3070e2b314d5",
    "small/NOTICE.md": "df570c570d38f1db402cfcf8ba4817d97b82997e88e2aed1013304e3a8179085",
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
}


def download(path: str) -> bytes:
    with urllib.request.urlopen(SOURCE + path) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != FILES[path]:
        raise SystemExit(f"{path} is not the expected file")
    return data


def in_8_bits(model: onnx.ModelProto) -> None:
    """Large weights become int8 with one scale per channel, turned back by DequantizeLinear."""
    graph = model.graph
    used_by = {}
    for node in graph.node:
        for name in node.input:
            used_by.setdefault(name, set()).add(node.op_type)
    weights, restore = [], []
    for tensor in graph.initializer:
        a = numpy_helper.to_array(tensor)
        if a.dtype != np.float32 or a.size < 2000 or a.ndim < 2:
            weights.append(tensor)
            continue
        axis = 0 if used_by.get(tensor.name, set()) & {"Conv", "Gather"} else a.ndim - 1
        largest = np.abs(a).max(axis=tuple(i for i in range(a.ndim) if i != axis), keepdims=True)
        largest[largest == 0] = 1
        scale = (largest / 127).astype(np.float32)
        names = [tensor.name + end for end in ("_q", "_scale", "_zero")]
        values = (np.clip(np.round(a / scale), -127, 127).astype(np.int8), scale.reshape(-1), np.zeros(scale.size, np.int8))
        weights += [numpy_helper.from_array(v, n) for v, n in zip(values, names)]
        restore.append(helper.make_node("DequantizeLinear", names, [tensor.name], axis=axis, name=tensor.name + "_dq"))
    nodes = restore + list(graph.node)
    del graph.initializer[:], graph.node[:]
    graph.initializer.extend(weights)
    graph.node.extend(nodes)


def main() -> None:
    model = onnx.load_from_string(download("small/model.onnx"))
    in_8_bits(model)
    onnx.checker.check_model(model)
    vocab = json.loads(download("small/vocab.json"))
    changes = "DcatReader: the weights in model.onnx were converted to 8 bits, and vocab.json was shortened.\n\n"
    files = {
        "info.json": json.dumps(INFO, ensure_ascii=False).encode(),
        "model.onnx": model.SerializeToString(deterministic=True),
        "vocab.json": json.dumps({"characters": vocab["characters"]}, ensure_ascii=False).encode(),
        "NOTICE.md": changes.encode() + download("small/NOTICE.md"),
        "LICENSE": download("LICENSE"),
    }
    package = ROOT / "dist" / f"{INFO['id']}.zip"
    package.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(package, "w") as z:
        for name, data in files.items():
            # A fixed date, so the same model gives the same file.
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED, 9)
    entry = {
        **INFO,
        "description": DESCRIPTION,
        "url": f"https://github.com/{REPOSITORY}/releases/download/{RELEASE}/{package.name}",
        "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
        "bytes": package.stat().st_size,
    }
    listing = {"format": LIST_FORMAT, "models": [entry]}
    (ROOT.parent / "text-recognition.json").write_text(json.dumps(listing, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"{package}: {entry['bytes'] / 1e6:.1f} MB, for release {RELEASE}")


if __name__ == "__main__":
    main()
