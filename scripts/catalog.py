"""Tourism feed normalization and deduplication, adapted from Weekend Where V1.0."""

import concurrent.futures
import html
import io
import json
import math
import os
import shutil
import re
import subprocess
import tempfile
import unicodedata
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")
TAIWAN = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw"
SOURCES = {
    "national-event": ("交通部觀光署・活動", "https://data.gov.tw/dataset/7778", f"{TAIWAN}/Event-json.zip"),
    "national-spot": ("交通部觀光署・景點", "https://data.gov.tw/dataset/7777", f"{TAIWAN}/Attraction-json.zip"),
    "taoyuan-event": ("桃園市政府觀光旅遊局・行事曆",
                      "https://opendata.tycg.gov.tw/datalist/b7998dff-8c65-428a-b9b9-a2e9e13fdfb3",
                      "https://opendata.tycg.gov.tw/api/dataset/b7998dff-8c65-428a-b9b9-a2e9e13fdfb3/resource/5ae41ecf-1ea0-420d-acbf-90c59cedf999/download"),
    "taoyuan-spot": ("桃園市政府觀光旅遊局・熱門景點", "https://data.gov.tw/dataset/26352",
                     "https://opendata.tycg.gov.tw/api/dataset/bed8a800-be39-4750-89a6-324b71f5d5fa/resource/bd906b29-9006-40ed-8bd7-67597c2577fc/download"),
}
LIMIT = 32 * 1024 * 1024


def now():
    return datetime.now(TAIPEI).replace(microsecond=0)


def text(value):
    return html.unescape(value).strip() if isinstance(value, str) else ""


def date_time(value, *, end=False):
    value = text(value).replace("/", "-")
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        return None
    if end and len(value) == 10:
        result += timedelta(days=1, microseconds=-1000)
    return result.replace(tzinfo=result.tzinfo or TAIPEI).astimezone(TAIPEI)


def iso(value):
    return value.isoformat(timespec="milliseconds") if value else None


def objects(value):
    if isinstance(value, dict):
        return [value]
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def url(value, *, city=False):
    value = text(value)
    if city and value.startswith("travel.tycg.gov.tw/"):
        value = "https://" + value
    try:
        link = urlsplit(value)
        if link.scheme in ("https", "http") and link.hostname and not link.username:
            return value
    except ValueError:
        pass
    return None


def coordinates(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0):
        return [lat, lon]
    return None


def city_name(value):
    return text(value).replace("台", "臺")


def address(city, district, street):
    if not street:
        return None
    normalized = city_name(street)
    if city and normalized.startswith(city):
        return street
    return f"{city}{'' if district and normalized.startswith(district) else district}{street}"



def get_bytes(endpoint):
    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("curl is required")
    result = subprocess.run([curl, "--disable", "--fail", "--silent", "--show-error",
                             "--location", "--proto", "=https", "--proto-redir", "=https",
                             "--connect-timeout", "10", "--max-time", "45", "--max-filesize",
                             str(LIMIT), "--write-out", "\n%{http_code}", endpoint],
                            capture_output=True)
    data, _, status = result.stdout.rpartition(b"\n")
    if status != b"200" or result.returncode or not data or len(data) > LIMIT:
        raise OSError(f"HTTP {status.decode(errors='replace')} / curl {result.returncode}")
    return data


def zip_json(archive, name):
    if archive.getinfo(name).file_size > LIMIT:
        raise ValueError("JSON 檔案超過容量上限")
    return json.loads(archive.read(name))


def attraction_fees(archive):
    if "AttractionFeeList.json" not in archive.namelist():
        return {}
    fees = {}
    for row in zip_json(archive, "AttractionFeeList.json")["AttractionFees"]:
        entries = []
        for fee in objects(row.get("Fees")):
            name = text(fee.get("Name"))
            price = fee.get("Price")
            fee_description = text(fee.get("Description"))
            if isinstance(price, (int, float)) and not isinstance(price, bool):
                entries.append(f"{name} NT$ {price:g}".strip())
            elif fee_description:
                entries.append(" ".join(filter(None, [name, fee_description])))
        if entries:
            fees[row["AttractionID"]] = "；".join(entries)
    return fees


def national_feed(data, kind):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        body = zip_json(archive, f"{kind}List.json")
        fees = attraction_fees(archive) if kind == "Attraction" else {}
    rows = body[kind + "s"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("全國資料清單為空或格式有誤")
    return rows, body["UpdateTime"], fees


def normalize(row, source, fees):
    is_city = source.startswith("taoyuan")
    event = source.endswith("event")
    kind = "Event" if event else "Attraction"
    source_id = text(row["Id" if is_city else kind + "ID"])
    name = text(row["Name" if is_city else kind + "Name"])
    if not source_id or not name:
        raise ValueError("官方資料缺少識別碼或名稱")
    postal = row.get("PostalAddress") or {}
    city = "桃園市" if is_city else city_name(postal.get("City"))
    district = text(row.get("District") if is_city else postal.get("Town"))
    street = text(row.get("Address") if is_city else postal.get("StreetAddress"))
    cities = list(dict.fromkeys(filter(None, [city, *(city_name(a.get("City"))
                          for a in objects(row.get("LocatedCities")))])))
    image_group = row.get("Images")
    if is_city:
        image_group = (image_group or {}).get("Image")
    pics = [{"url": link, "caption": text(pic.get("Subject" if is_city else "Name")),
             "credit": text(pic.get("Description")), "source": source}
            for pic in objects(image_group)
            if (link := url(pic.get("Src" if is_city else "URL")))]
    website = url(row.get("TYWebsite" if is_city else "WebsiteURL"), city=is_city)
    status = text(row.get("EventStatus")) if event else row.get("ServiceStatus")
    if is_city and event and str(row.get("Pending")).lower() == "true":
        status = "Pending"
    main_fee = text(row.get("Ticket" if is_city else "FeeInfo"))
    if not main_fee and not is_city:
        main_fee = fees.get(source_id) or ("免費" if row.get("IsAccessibleForFree") == 1 else "")
    coords = coordinates(row.get("North-Latitude" if is_city else "PositionLat"),
                         row.get("East-Longitude" if is_city else "PositionLon"))
    start = date_time(row.get("Start" if is_city else "StartDateTime")) if event else None
    end = date_time(row.get("End" if is_city else "EndDateTime"), end=True) if event else None
    return {
        "key": f"{source}:{source_id}", "kind": "event" if event else "spot", "name": name,
        "description": text(row.get("Description")), "city": city or next(iter(cities), None),
        "cities": cities, "district": district or None, "address": address(city, district, street),
        "coords": coords, "pictures": pics[:4], "url": website, "fee": main_fee or None,
        "parking": text(row.get("Parking" if is_city else "ParkingInfo")) or None,
        "hours": text(row.get("Open-Time" if is_city else "ServiceTimeInfo")) or None,
        "start": iso(start), "end": iso(end), "status": status,
        "onlyHoliday": is_city and event and str(row.get("OnlyHoliday")).lower() == "true",
        "categories": categories(row, kind, name),
        "updated": iso(date_time(row.get("Modified" if is_city else "UpdateTime"))),
        "sources": [{"source": source, "id": source_id, "url": website}],
    }


def categories(row, kind, name):
    title = name + " " + " ".join(text(item) for item in (row.get("Tags") or []))
    codes = row.get(kind + "Classes") or []
    city_classes = (row.get("Classes") or {}).get("Class", [])
    title += " " + " ".join(map(str, city_classes if isinstance(city_classes, list) else [city_classes]))
    labels = []
    if re.search(r"市集|夜市|漁市|跳蚤市場|農夫市場|農民市場", title):
        labels.append("市集")
    if re.search(r"藝文|文化展|美術|博物館|音樂|舞蹈|展覽|影展|文創|藝術|戲劇|演出|特展|畫廊|個展|聯展", title) or (
        kind == "Event" and (2 in codes or 105 in codes or any(201 <= c <= 215 for c in codes))
    ) or (kind == "Attraction" and {5, 25}.intersection(codes)):
        labels.append("藝文")
    if re.search(r"攝影|拍照|網美|看夕陽|觀景|打卡|日出|夜景|觀星|沙丘", title):
        labels.append("攝影")
    if re.search(r"自然|生態|森林|步道|濕地|瀑布|沙丘|湖畔|海岸|花海|水岸|陂塘|健走", title) or (
        kind == "Attraction" and {2, 7, 8, 11, 16, 17, 18, 24, 26}.intersection(codes)
    ) or (kind == "Event" and 106 in codes):
        labels.append("自然")
    if re.search(r"花季|賞花|螢火蟲|賞楓|桐花|燈會|花火|跨年|聖誕|耶誕|春節|端午|元宵|中秋|溫泉季|燈節|燈花季", title):
        labels.append("季節活動")
    return labels or ["其他"]


def match_name(value):
    normalized = unicodedata.normalize("NFKC", value).casefold().replace("台", "臺")
    return "".join(c for c in normalized if c.isalnum())


def km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742.0176 * math.asin(min(1, math.sqrt(h)))


def same_place(a, b):
    if a["kind"] == "event":
        left = (a["start"], a["end"])
        right = (b["start"], b["end"])
        # Compare local calendar days because the two feeds can publish different times.
        if not all((*left, *right)):
            return False
        exact = all(x[:10] == y[:10] for x, y in zip(left, right))
        separation = km(a["coords"], b["coords"]) if a["coords"] and b["coords"] else None
        if exact:
            return separation is None or separation <= 1
        # Two publishers in the national feed may represent midnight differently.
        same_feed = a["sources"][0]["source"] == b["sources"][0]["source"] == "national-event"
        return (same_feed and separation is not None and separation <= 5
                and max(left[0], right[0]) <= min(left[1], right[1])
                and all(abs((datetime.fromisoformat(x).date() - datetime.fromisoformat(y).date()).days) <= 1
                        for x, y in zip(left, right)))
    if a["coords"] and b["coords"]:
        return km(a["coords"], b["coords"]) <= 0.6
    return bool(a["address"] and b["address"] and match_name(a["address"]) == match_name(b["address"]))


def publisher(ref):
    if ref["source"] == "national-event":
        parts = ref["id"].split("_")
        if len(parts) == 3:
            return ref["source"], parts[1]
    return (ref["source"],)


def combine(feeds):
    groups, merged = {}, []
    for source in SOURCES:
        for record in feeds.get(source, {}).get("records", []):
            index = (record["kind"], record["city"], match_name(record["name"]))
            bucket = groups.setdefault(index, [])
            found = next((other for other in bucket if record["city"] and
                          all(publisher(ref) != publisher(record["sources"][0]) for ref in other["sources"])
                          and same_place(other, record)), None)
            if found is None:
                found = dict(record)
                bucket.append(found)
                merged.append(found)
                continue
            found["sources"] = [*found["sources"], *record["sources"]]
            for field in ("address", "coords", "url", "fee", "parking", "hours", "description", "pictures"):
                if not found[field]:
                    found[field] = record[field]
            if record["status"] in ("EventCancelled", "EventPostponed", "Pending"):
                found["status"] = record["status"]
            found["onlyHoliday"] = found["onlyHoliday"] or record["onlyHoliday"]
            found["cities"] = list(dict.fromkeys([*found["cities"], *record["cities"]]))
            labels = [*found["categories"], *record["categories"]]
            found["categories"] = list(dict.fromkeys(c for c in labels if c != "其他")) or ["其他"]
    return merged


def save_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
