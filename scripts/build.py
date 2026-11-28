"""Build a static, attribution-preserving Pages release from four official resources."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree
from zipfile import BadZipFile

from catalog import SOURCES, combine, date_time, get_bytes, iso, national_feed, normalize, now, save_atomic
from photos import REGISTRY, picture_for, verified_photos

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "seed" / "official.json.gz"
MIN_ROWS = {"national-event": 100, "national-spot": 1000, "taoyuan-event": 10, "taoyuan-spot": 100}
EVENT_SOURCES = {"national-event", "taoyuan-event"}
CITY_DISTRICTS = r"^(?:桃園市)?(桃園|中壢|平鎮|八德|楊梅|大溪|蘆竹|大園|龜山|新屋|觀音|復興|龍潭)區"
OFFICIAL_HOSTS = {"newtaipei.travel", "www.newtaipei.travel", "travel.taipei", "www.travel.taipei", "kinmen.travel"}
PUBLIC_TEXT = ("name", "city", "district", "address", "fee", "parking", "hours")
CONTACT = re.compile(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)(?:\+886\s*[- ]?|0)(?:\s*\(?\d\)?[- .]?){8,10}(?!\d)")
REJECT = re.compile(r"(?i)(?:file://|\b[A-Z]:[\\/](?:Users|AI|Windows)\b|(?:ghp_|github_pat_|sk-)[A-Za-z0-9_]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:127\.0\.0\.1|192\.168\.\d+\.\d+)\b)")


def official_url(value):
    if not value:
        return None
    try:
        link = urlsplit(value)
        host = link.hostname or ""
        if link.scheme != "https" or link.username or link.password or link.port not in (None, 443):
            return None
    except ValueError:
        return None
    if not (host.endswith(".gov.tw") or host in OFFICIAL_HOSTS) or REJECT.search(link.path):
        return None
    return urlunsplit(("https", host, link.path, "", ""))


def public_record(item, *, pictures=()):
    # Free-form descriptions, raw media, contacts, and private configuration never reach the release.
    result = {key: item[key] for key in ("key", "kind", "cities", "coords", "start", "end",
                                       "status", "onlyHoliday", "categories", "updated")}
    for key in PUBLIC_TEXT:
        value = item[key]
        result[key] = value if value and len(value) <= 1200 and not CONTACT.search(value) and not REJECT.search(value) else None
    result.update(pictures=list(pictures), url=official_url(item["url"]), sources=[
        {"source": ref["source"], "id": ref["id"], "url": official_url(ref["url"])}
        for ref in item["sources"]
    ])
    if not result["name"]:
        return None
    return result


def city_xml(data, *, event=False):
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("unexpected XML declaration")
    root = ElementTree.fromstring(data)
    if root.tag != "Infos" or (event and any(item.tag != "Info" for item in root)):
        raise ValueError("unexpected city resource root")
    required = {"InfoId", "Name", "TYWebsite", "Px", "Py", "Changetime"}
    if event:
        required.update(("Start", "End"))
    rows = []
    for item in root.findall("Info"):
        values = {child.tag: child.text or "" for child in item}
        if not required.issubset(values):
            raise ValueError("missing city fields")
        raw_address = re.sub(r"^\d{3,6}[\s　]+", "", values.get("Add", "").strip())
        district = re.match(CITY_DISTRICTS, raw_address)
        rows.append({
            "Id": values["InfoId"], "Name": values["Name"], "TYWebsite": values["TYWebsite"],
            "Address": raw_address, "District": district[1] + "區" if district else "",
            "North-Latitude": values["Py"], "East-Longitude": values["Px"],
            "Start": values.get("Start"), "End": values.get("End"),
            "OnlyHoliday": values.get("OnlyHoliday"), "Modified": values["Changetime"],
            "Open-Time": values.get("Opentime"), "Ticket": values.get("Ticketinfo"),
            "Parking": values.get("Parkinginfo"),
        })
    updated = max(filter(None, (date_time(row["Modified"]) for row in rows)), default=None)
    return rows, iso(updated)


def safe_feed(source, content):
    if not isinstance(content, dict) or not date_time(content["success"]):
        raise ValueError("invalid successful snapshot")
    items = content["records"]
    # A nonempty activity snapshot may already have passed expiry validation in refresh().
    if not isinstance(items, list) or len(items) < (1 if source in EVENT_SOURCES else MIN_ROWS[source]):
        raise ValueError("feed is unexpectedly small")
    ids = set()
    for item in items:
        ref, = item["sources"]
        ident = ref["id"]
        pattern = r"(?:Event|Attraction)_[A-Za-z0-9]+_[A-Za-z0-9_-]+" if source.startswith("national-") else r"\d+"
        if (ref["source"] != source or not re.fullmatch(pattern, ident) or len(ident) > 100 or
            item["key"] != source + ":" + ident or ident in ids or item != public_record(item)):
            raise ValueError("invalid public record")
        coords = item["coords"]
        if coords and (len(coords) != 2 or not 20 < coords[0] < 27 or not 117 < coords[1] < 124):
            raise ValueError("coordinates outside the public catalog")
        ids.add(ident)
    return content


def capture(source, *, get=get_bytes):
    _, _, endpoint = SOURCES[source]
    data = get(endpoint)
    if source.startswith("national"):
        kind = "Event" if source.endswith("event") else "Attraction"
        rows, published, fees = national_feed(data, kind)
    else:
        rows, published = city_xml(data, event=source == "taoyuan-event")
        fees = {}
    records = []
    for row in rows:
        item = normalize(row, source, fees)
        # The existing deduplicator uses this key internally. Do not emit free-form copy.
        clean = public_record(item)
        if clean:
            coords = clean["coords"]
            if coords and (not 20 < coords[0] < 27 or not 117 < coords[1] < 124):
                clean["coords"] = None
            records.append(clean)
    return safe_feed(source, {"success": iso(now()), "published": published, "records": records})


def validate_event_update(source, prior, current):
    published = date_time(current["published"])
    observed = date_time(current["success"])
    if published is None or published > observed:
        raise ValueError("invalid activity publication time")
    if prior is None:
        if len(current["records"]) < MIN_ROWS[source]:
            raise ValueError("initial activity snapshot is unexpectedly small")
        return

    previous_publication = date_time(prior["published"])
    older = previous_publication is not None and published < previous_publication
    if source == "national-event" and older:
        raise ValueError("activity file publication regressed")
    floor = max(MIN_ROWS[source], .55 * len(prior["records"]))
    if len(current["records"]) >= floor and not older:
        return

    previous = {item["key"]: item for item in prior["records"]}
    received = {item["key"]: item for item in current["records"]}
    if previous_publication is None:
        raise ValueError("cannot verify the prior activity publication")
    if source == "national-event":
        if published == previous_publication and received != previous:
            raise ValueError("changed activity file has no newer publication time")
        cutoff = published
    else:
        # The city's Changetime is per record. Dropping expired rows can lower its maximum.
        if published <= previous_publication and any(previous.get(key) != item for key, item in received.items()):
            raise ValueError("city activity contents changed without a later Changetime")
        cutoff = observed

    for key in previous.keys() - received.keys():
        item = previous[key]
        start, end = date_time(item["start"]), date_time(item["end"])
        if start is None or end is None or start > end or end >= cutoff:
            raise ValueError("smaller activity snapshot omitted an unexpired or undated record")
    for key in previous.keys() & received.keys():
        before, after = date_time(previous[key]["updated"]), date_time(received[key]["updated"])
        if before is not None and (after is None or after < before):
            raise ValueError("smaller activity snapshot regressed a retained record")


def refresh(baseline, *, capture_source=capture):
    def refresh_source(source):
        prior = baseline.get(source)
        try:
            current = capture_source(source)
            if source in EVENT_SOURCES:
                validate_event_update(source, prior, current)
            elif prior and (len(current["records"]) < .55 * len(prior["records"]) or
                            (prior.get("published") and current.get("published") and
                             date_time(current["published"]) < date_time(prior["published"]))):
                raise ValueError("source unexpectedly regressed")
            return source, current, False
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, ElementTree.ParseError) as error:
            # Keep logs free of excerpts or user-supplied free text.
            print(f"{source}: update failed ({type(error).__name__})", flush=True)
            if not prior:
                raise RuntimeError(f"{source}: no valid backup")
            return source, prior, True

    with ThreadPoolExecutor(max_workers=4) as jobs:
        results = list(jobs.map(refresh_source, SOURCES))
    return {key: feed for key, feed, _ in results}, {key for key, _, failed in results if failed}


def read_state(payload):
    state = json.loads(payload)
    if state["version"] != 1 or set(state["feeds"]) != set(SOURCES):
        raise ValueError("invalid previous release")
    return {key: safe_feed(key, feed) for key, feed in state["feeds"].items()}


def previous_site(base):
    link = urlsplit(base)
    if link.scheme != "https" or not (link.hostname or "").endswith(".github.io") or link.username:
        raise ValueError("previous release URL must be the GitHub Pages site")
    try:
        return read_state(get_bytes(base.rstrip("/") + "/data/state.json"))
    except OSError as error:
        if str(error).startswith("HTTP 404 "):
            return None
        raise


def output_release(destination, feeds, failed):
    for key, feed in feeds.items():
        safe_feed(key, feed)
    # Reuse V1.0's merging rules. It accepts the blank descriptions during combining only.
    merged = combine({key: {"records": [dict(item, description="") for item in feed["records"]]}
                      for key, feed in feeds.items()})
    photos, _ = verified_photos(ROOT / "site")
    records = [public_record(item, pictures=picture_for(item, photos)) for item in merged]
    statuses = [
        {"id": key, "name": name, "page": page, "success": feeds[key]["success"],
         "published": feeds[key]["published"], "stale": key in failed,
         "error": "官方下載失敗，保留上次成功資料" if key in failed else None}
        for key, (name, page, _) in SOURCES.items()
    ]
    media_revision = hashlib.sha256((ROOT / "site" / REGISTRY).read_bytes()).hexdigest()[:12]
    catalog = {"updatedAt": max(feed["success"] for feed in feeds.values()),
               "mediaRevision": media_revision, "sources": statuses, "records": records}
    payload = {"version": 1, "feeds": feeds}
    for data in (catalog, payload):
        if REJECT.search(json.dumps(data, ensure_ascii=False)):
            raise ValueError("release includes a restricted value")
    shutil.copytree(ROOT / "site", destination, dirs_exist_ok=True)
    save_atomic(destination / "data" / "state.json", payload)
    save_atomic(destination / "data" / "catalog.json", catalog)
    save_atomic(destination / "data" / "status.json", {key: catalog[key] for key in ("updatedAt", "mediaRevision", "sources")})
    print(json.dumps({"counts": {key: len(feed["records"]) for key, feed in feeds.items()},
                      "merged": len(records), "illustrated": sum(bool(row["pictures"]) for row in records),
                      "retained": sorted(failed)}))
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--previous-url")
    parser.add_argument("--write-seed", action="store_true")
    args = parser.parse_args()
    if args.previous_url:
        baseline = previous_site(args.previous_url)
    else:
        baseline = None
    if baseline is None and SEED.is_file() and not args.write_seed:
        baseline = read_state(gzip.decompress(SEED.read_bytes()))
    feeds, failed = refresh(baseline or {})
    if args.write_seed and failed:
        raise RuntimeError("initial seed requires four successful live feeds")
    payload = output_release(args.out, feeds, failed)
    if args.write_seed:
        SEED.write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
