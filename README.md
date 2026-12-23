# DcatReader dictionaries

Builds the dictionaries that [DcatReader](https://github.com/DaveYouOkay/DcatReader) offers for download.

The app reads [`catalog.json`](catalog.json) from the `main` branch. It lists every dictionary with its size, checksum and download address. The files themselves are in the [releases](../../releases). A [GitHub job](.github/workflows/dictionaries.yml) rebuilds and publishes everything on the 3rd of each month, and whenever a recipe or the builder changes on `main`.

## Add a dictionary

1. Copy a file in [`recipes/`](recipes). Its name becomes the dictionary's id (`ja-en-full`), so don't rename it later: the app uses the id to recognise updates.
2. Fill in the name, languages, credit and licence, and a few words to check. Only use data whose licence allows sharing a converted copy.
3. Choose the converter for the source's format:

   | Converter | Source | Settings |
   |---|---|---|
   | `jmdict` | JMdict and KANJIDIC2 | `max_rank`: keep only words at least this common |

4. Run `./build.py <id>`, then push to `main`. The app shows the new dictionary without an update.

For another source format, add `converters/<name>.py` with a function `convert(source, fetch, out)`. It gets the recipe's `[source]` table, calls `fetch(url)` for each file, fills `out` and returns the date of the data. [`dictfile.py`](dictfile.py) describes the entries.

A new **source language** (`source_lang`) also needs an app update, because the app has to recognise and split its text. Japanese (`ja`) is the only one so far. The language of the meanings (`target_lang`) can be any.

To withdraw a dictionary, delete its recipe. Copies already installed keep working.

## Build

Python 3.11 or later is enough; there is nothing to install.

```bash
./build.py                             # everything, into dist/
python3 -m unittest discover tests     # tests
```

Source files are kept in `cache/`. Delete that folder to download newer ones.

A build stops, and nothing is published, when a word in a recipe's `[check]` list is missing or a dictionary has lost more than 10% of its words since the last release.

## Text recognition

The app also offers a model that reads manga text better than its built-in text recognition. [`text-recognition.json`](text-recognition.json) lists it, separately from the dictionaries, and its file is in a release of its own. The monthly job doesn't touch either.

To publish a new version, change `version` in [`text-recognition/build.py`](text-recognition/build.py), then:

```bash
pip install onnx numpy
./text-recognition/build.py
gh release create text-recognition-<version> text-recognition/dist/ja-manga.zip --latest=false
```

Push `text-recognition.json` last: apps read it from `main`, and the address in it must already work.

## Licences

The code is under the [MIT License](LICENSE). The dictionaries have the licences of their sources:

| Dictionary | Source | Licence |
|---|---|---|
| `ja-en-full`, `ja-en-common` | [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project) and [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project), property of the [Electronic Dictionary Research and Development Group](https://www.edrdg.org/), used in conformance with the Group's [licence](https://www.edrdg.org/edrdg/licence.html) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), also for the converted files |
| `ja-manga` (text recognition) | [manga-ocr-charspot-small](https://huggingface.co/muscgab/manga-ocr-charspot) by muscgab, with its weights converted to 8 bits. Its `NOTICE.md`, in the file, describes the training data | [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) |
