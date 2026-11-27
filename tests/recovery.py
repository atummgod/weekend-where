"""Check rollback and failure behavior using a genuinely downloaded public snapshot."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import SOURCES, output_release, read_state, refresh


def fail(_):
    raise OSError("injected download failure")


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


if __name__ == "__main__":
    main(Path(sys.argv[1]))
