import csv

import pytest

from scripts.spotify_importer.validation import REQUIRED_COLUMNS


@pytest.fixture
def make_csv(tmp_path):
    def write(rows, name="dataset.csv"):
        path = tmp_path / name
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=REQUIRED_COLUMNS)
            writer.writeheader()
            for overrides in rows:
                values = dict.fromkeys(REQUIRED_COLUMNS, "0")
                values.update(
                    track_id="A" * 22,
                    artists="Alice;Bob",
                    track_name="Track",
                    album_name="Album",
                    explicit="false",
                    track_genre="pop",
                    duration_ms="120000",
                    time_signature="4",
                    popularity="85",
                    energy="0.9",
                    danceability="0.9",
                )
                writer.writerow({**values, **overrides})
        return path

    return write
