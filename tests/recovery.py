"""Check rollback and failure behavior using a genuinely downloaded public snapshot."""

import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import EVENT_SOURCES, MIN_ROWS, SEED, SOURCES, capture, date_time, output_release, read_state, refresh


def fail(_):
    raise OSError("injected download failure")


def replay(previous, next_feeds, rejected=()):
    actual, failures = refresh(previous, capture_source=lambda key: next_feeds.get(key, previous[key]))
    assert failures == set(rejected), (failures, rejected)
    assert actual == {key: previous[key] if key in failures else next_feeds.get(key, previous[key]) for key in SOURCES}
    return actual


def pruned_activity(previous, timestamp):
    cutoff = date_time(timestamp)
    candidates = {}
    for key in EVENT_SOURCES:
        kept = [row for row in previous[key]["records"] if date_time(row["end"]) >= cutoff]
        published = timestamp if key == "national-event" else max(row["updated"] for row in kept)
        candidates[key] = dict(previous[key], success=timestamp, published=published, records=kept)
    return candidates


def verify_activity_refresh():
    # Pin the replay to the bundled, real 2026-11-28 releases so this test remains repeatable.
    previous = read_state(gzip.decompress(SEED.read_bytes()))
    candidates = pruned_activity(previous, "2026-11-28T08:00:00+08:00")
    national, city = candidates["national-event"], candidates["taoyuan-event"]
    assert (len(national["records"]), len(city["records"])) == (138, 12)
    assert city["published"] == previous["taoyuan-event"]["published"]
    assert all(len(candidate["records"]) < .55 * len(previous[key]["records"])
               for key, candidate in candidates.items())
    replay(previous, candidates)

    for key, candidate in candidates.items():
        # Well-formed subset losing a still-current ID, and a missing publication timestamp.
        replay(previous, {key: dict(candidate, records=candidate["records"][1:])}, {key})
        replay(previous, {key: dict(candidate, published=None)}, {key})
        # A retained record must not revert to an earlier revision.
        reverted = dict(candidate["records"][0], updated="2000-01-01T00:00:00+08:00")
        replay(previous, {key: dict(candidate, records=[reverted, *candidate["records"][1:]])}, {key})

    key = "national-event"
    for timestamp in (previous[key]["published"], "2026-11-27T02:00:00+08:00", "2026-11-28T09:00:00+08:00"):
        replay(previous, {key: dict(national, published=timestamp)}, {key})
    kept_keys = {row["key"] for row in national["records"]}
    omitted = next(row for row in previous[key]["records"] if row["key"] not in kept_keys)
    for end in (None, national["published"]):
        prior_rows = [dict(row, end=end) if row is omitted else row for row in previous[key]["records"]]
        replay(dict(previous, **{key: dict(previous[key], records=prior_rows)}), {key: national}, {key})

    # Deleting the expired city record with the highest Changetime can make the maximum older.
    key = "taoyuan-event"
    kept_keys = {row["key"] for row in city["records"]}
    omitted = next(row for row in previous[key]["records"] if row["key"] not in kept_keys)
    timestamp = "2026-11-27T18:30:00.000+08:00"
    prior_rows = [dict(row, updated=timestamp) if row is omitted else row for row in previous[key]["records"]]
    city_previous = dict(previous, **{key: dict(previous[key], published=timestamp, records=prior_rows)})
    replay(city_previous, {key: city})
    amended = dict(city["records"][0], name=city["records"][0]["name"] + "測試")
    replay(city_previous, {key: dict(city, records=[amended, *city["records"][1:]])}, {key})

    tiny = pruned_activity(previous, "2027-01-02T00:00:00+08:00")
    assert all(0 < len(feed["records"]) < MIN_ROWS[key] for key, feed in tiny.items())
    approved = replay(previous, tiny)
    replay(approved, tiny)
    with TemporaryDirectory() as folder:
        output_release(Path(folder), approved, set())
        assert read_state((Path(folder) / "data/state.json").read_bytes()) == approved
    try:
        refresh({key: previous[key] for key in SOURCES if key not in EVENT_SOURCES},
                capture_source=lambda key: tiny.get(key, previous[key]))
    except RuntimeError:
        pass
    else:
        raise AssertionError("small initial activity feed needs an existing snapshot")

    for key, data in (("national-event", b"not a ZIP"), ("taoyuan-event", b"<Infos><Info>"),
                      ("taoyuan-event", b"<Infos/>"), ("taoyuan-event", b"<Infos><Error/></Infos>")):
        actual, failures = refresh(previous, capture_source=lambda source: (
            capture(source, get=lambda _: data) if source == key else previous[source]))
        assert actual == previous and failures == {key}
    key = "national-spot"
    spot = previous[key]
    replay(previous, {key: dict(spot, records=spot["records"][:1500])}, {key})
    print("Activity expiry replays, partial files, timestamp checks and spot guard verified.")


def main(site):
    previous = read_state((site / "data/state.json").read_bytes())
    retained, rejected = refresh(previous, capture_source=fail)
    assert retained == previous and rejected == set(SOURCES)
    with TemporaryDirectory() as folder:
        outcome = output_release(Path(folder), retained, rejected)
        assert outcome["feeds"] == previous
        assert (Path(folder) / "data/catalog.json").read_text("utf-8").count("官方下載失敗，保留上次成功資料") == 4
    try:
        refresh({}, capture_source=fail)
    except RuntimeError:
        pass
    else:
        raise AssertionError("release without any previous state must fail")
    print("Recovery verified with four failed downloads and a genuine official snapshot.")
    verify_activity_refresh()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
