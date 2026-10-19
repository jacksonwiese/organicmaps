#!/usr/bin/env python3
"""Builds data/places_wiki.bin with English Wikipedia intros for countries, capitals and big cities.

The app shows them when a selected place has no Wikipedia description in its map file,
e.g. on the World map before the country is downloaded (see descriptions/places_wiki.hpp).

Sources: OSM via Overpass (place and wikipedia tags), Wikidata (population, English titles), Wikipedia (intros).

File format, integers are varints and strings are a varint size + bytes (see coding/read_write_utils.hpp):
  version
  entries count, then for each entry: zlib-compressed HTML string
  keys count, then for each key: "lang:Title" string (OSM wikipedia tag format), entry index
"""

import argparse
import csv
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

USER_AGENT = "OrganicMapsPlacesWiki/1.0 (https://github.com/organicmaps/organicmaps)"
# QLever answers in seconds, query.wikidata.org often hits its 60 seconds limit on this query.
SPARQL_URL = "https://qlever.cs.uni-freiburg.de/api/wikidata"
SPARQL_JSON = "application/sparql-results+json"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
FORMAT_VERSION = 1
# Wikipedia API returns at most 20 intro extracts per request.
EXTRACTS_BATCH = 20

# Sovereign states and their capitals (?always), and anything with a big enough population.
# OSM place tags filter out regions and other non-cities from the latter.
PLACES_QUERY = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX schema: <http://schema.org/>
SELECT DISTINCT ?item ?title ?always WHERE {{
  {{ ?item wdt:P31 wd:Q3624078 . BIND(true AS ?always) }}
  UNION {{ ?country wdt:P31 wd:Q3624078; wdt:P36 ?item . BIND(true AS ?always) }}
  UNION {{ ?item wdt:P1082 ?population . FILTER(?population >= {min_population}) }}
  FILTER NOT EXISTS {{ ?item wdt:P576 ?dissolved . }}
  ?article schema:about ?item; schema:isPartOf <https://en.wikipedia.org/>; schema:name ?title .
}}
"""

OSM_TAGS_QUERY = """
[out:csv(wikidata, wikipedia; false)][timeout:900];
(
  nwr[place=country][wikidata][wikipedia];
  nwr[place=city][wikidata][wikipedia];
  nwr[place=town][wikidata][wikipedia];
);
out;
"""


def fetch(url, data=None, accept="*/*", retries=5):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Accept": accept})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=1000) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt + 1 == retries:
                raise
        except urllib.error.URLError:
            if attempt + 1 == retries:
                raise
        time.sleep(10 * (attempt + 1))


def load_places(min_population):
    """Returns Wikidata id -> English Wikipedia title, and ids of places to keep without OSM tags."""
    query = PLACES_QUERY.format(min_population=min_population)
    response = fetch(SPARQL_URL + "?" + urllib.parse.urlencode({"query": query}), accept=SPARQL_JSON)
    places, always = {}, set()
    for r in json.loads(response)["results"]["bindings"]:
        wikidata = r["item"]["value"].rsplit("/", 1)[1]
        places[wikidata] = r["title"]["value"]
        if "always" in r:
            always.add(wikidata)
    return places, always


def normalize_wikipedia_tag(v):
    """Same as ValidateAndFormat_wikipedia in generator/osm2meta.cpp."""
    v = v.strip()
    base = ".wikipedia.org/wiki/"
    i = v.find(base)
    if i >= 0:
        slash = v.rfind("/", 0, i)
        title = v[i + len(base) :]
        if slash < 0 or slash + 1 == i or not title:
            return None
        return v[slash + 1 : i] + ":" + urllib.parse.unquote(title).replace("_", " ")
    colon = v.find(":")
    if colon < 2 or colon + 2 > len(v) or "//" in v or ".org" in v:
        return None
    return v[:colon] + v[colon:].replace("_", " ")


def load_osm_wikipedia_tags(wikidata_ids):
    data = urllib.parse.urlencode({"data": OSM_TAGS_QUERY}).encode()
    tags = {}
    rows = csv.reader(io.StringIO(fetch(OVERPASS_URL, data)), delimiter="\t", quoting=csv.QUOTE_NONE)
    for wikidata, wikipedia in rows:
        tag = normalize_wikipedia_tag(wikipedia)
        if wikidata in wikidata_ids and tag:
            tags.setdefault(wikidata, set()).add(tag)
    return tags


def clean_html(html):
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    html = re.sub(r'<p class="mw-empty-elt">\s*</p>', "", html)
    return html.strip()


def load_intros(titles):
    """Returns English Wikipedia title -> intro HTML."""
    intros = {}
    for start in range(0, len(titles), EXTRACTS_BATCH):
        batch = titles[start : start + EXTRACTS_BATCH]
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "extracts",
            "exintro": "1",
            "exlimit": "max",
            "redirects": "1",
            "titles": "|".join(batch),
        }
        pages = {}
        resolved = {t: t for t in batch}
        while True:
            response = json.loads(fetch(WIKIPEDIA_API_URL + "?" + urllib.parse.urlencode(params)))
            query = response.get("query", {})
            for kind in ("normalized", "redirects"):
                renames = {r["from"]: r["to"] for r in query.get(kind, [])}
                resolved = {t: renames.get(r, r) for t, r in resolved.items()}
            for page in query.get("pages", []):
                if page.get("extract"):
                    pages[page["title"]] = page["extract"]
            if "continue" not in response:
                break
            params.update(response["continue"])
        for title, final in resolved.items():
            html = clean_html(pages.get(final, ""))
            if html:
                intros[title] = html
        print(f"Intros: {min(start + EXTRACTS_BATCH, len(titles))}/{len(titles)}", end="\r", flush=True)
    print()
    return intros


def write_varuint(out, value):
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)


def write_string(out, s):
    write_varuint(out, len(s))
    out += s


def main():
    default_output = Path(__file__).resolve().parents[2] / "data" / "places_wiki.bin"
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--min-population", type=int, default=100000, help="Smallest city to include.")
    parser.add_argument("--output", type=Path, default=default_output)
    args = parser.parse_args()

    places, always = load_places(args.min_population)
    print("Places from Wikidata:", len(places))
    osm_tags = load_osm_wikipedia_tags(places.keys())
    places = {wikidata: title for wikidata, title in places.items() if wikidata in osm_tags or wikidata in always}
    print("Places with OSM place and wikipedia tags:", len(places))
    intros = load_intros(sorted(set(places.values())))
    print("Places with intros:", len(intros))

    entries = sorted(intros)
    entry_index = {title: i for i, title in enumerate(entries)}
    keys = {}
    for wikidata, title in places.items():
        if title not in entry_index:
            continue
        for key in {"en:" + title} | osm_tags.get(wikidata, set()):
            keys.setdefault(key, entry_index[title])

    out = bytearray()
    write_varuint(out, FORMAT_VERSION)
    write_varuint(out, len(entries))
    for title in entries:
        write_string(out, zlib.compress(intros[title].encode("utf-8"), 9))
    write_varuint(out, len(keys))
    for key in sorted(keys):
        write_string(out, key.encode("utf-8"))
        write_varuint(out, keys[key])
    args.output.write_bytes(out)
    print(f"Wrote {args.output}: {len(entries)} articles, {len(keys)} keys, {len(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
