import csv
import json
import sys

import pytest

from scripts.spotify_importer.__main__ import main
from scripts.spotify_importer.inspection import (
    REQUIRED_COLUMNS,
    inspect_csv,
    split_artists,
)
from scripts.spotify_importer.source import download_dataset, sha256_file


def row(track_id="A" * 22, **overrides):
    values = dict.fromkeys(REQUIRED_COLUMNS, "0")
    values.update(
        track_id=track_id,
        artists="Alice;Bob;Carol",
        album_name="Album",
        track_name="Song,\nsecond line",
        track_genre="pop",
        popularity="85",
        duration_ms="120000",
        explicit="False",
        energy="0.9",
        danceability="0.8",
        time_signature="4",
    )
    values.update(overrides)
    return values


def write_csv(tmp_path, rows):
    path = tmp_path / "dataset.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["", *REQUIRED_COLUMNS])
        writer.writeheader()
        for index, values in enumerate(rows):
            writer.writerow({"": index, **values})
    return path


def test_duplicates_genres_collaborations_and_conflicts(tmp_path):
    path = write_csv(
        tmp_path,
        [
            row(),
            row(track_genre="rock", popularity="81"),
            row(),
            row("B" * 22, artists="Alice", track_genre="jazz"),
        ],
    )
    report = inspect_csv(path)
    assert report["records"] == 4
    assert report["duplicate_records_without_index"] == 1
    assert report["extra_records_per_track_id"] == 2
    assert report["conflicts"]["popularity"]["track_ids"] == 1
    assert report["conflicts"]["popularity"]["examples"][0]["values"] == [85, 81]
    graph = report["graph_preview"]
    assert (graph["tracks"], graph["artists"], graph["genres"]) == (2, 3, 3)
    assert graph["performs_relationships"] == 4
    assert graph["has_genre_relationships"] == 3
    assert graph["tracks_with_multiple_genres"] == 1
    assert graph["artists_with_at_least_three_genres"] == 1
    assert graph["collaborative_tracks"] == 1
    assert all(item["shared_tracks"] == 1 for item in graph["top_collaborators"])


def test_missing_values_do_not_turn_into_fake_artists(tmp_path):
    path = write_csv(
        tmp_path,
        [
            row(artists="NA", album_name="NULL", track_genre="NULL"),
            row("B" * 22, artists="", track_name=""),
        ],
    )
    report = inspect_csv(path)
    assert report["valid_records"] == 1
    assert report["rejected_records"] == 1
    assert report["rejections"][0]["record_number"] == 2
    assert report["graph_preview"]["artists"] == 1
    assert report["missing_values"]["album_name"] == 0
    assert split_artists(" Anitta ; Coldplay;Anitta ") == ["Anitta", "Coldplay"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("energy", "inf"),
        ("energy", "NaN"),
        ("energy", "1.1"),
        ("popularity", "80.5"),
        ("explicit", "yes"),
        ("artists", "Alice;;Bob"),
    ],
)
def test_invalid_values_are_reported(tmp_path, field, value):
    report = inspect_csv(write_csv(tmp_path, [row(**{field: value})]))
    assert report["rejected_records"] == 1
    assert report["graph_preview"]["tracks"] == 0
    assert report["rejections"][0]["reasons"]


def test_malformed_record_and_missing_schema_fail(tmp_path):
    path = write_csv(tmp_path, [row()])
    with path.open("a") as stream:
        stream.write("too,few,fields\n")
    with pytest.raises(ValueError, match="Registro 2"):
        inspect_csv(path)
    path.write_text("track_id,artists\nA,Alice\n")
    with pytest.raises(ValueError, match="Colunas obrigatórias"):
        inspect_csv(path)


def test_source_hash_must_match(tmp_path):
    path = write_csv(tmp_path, [row()])
    with pytest.raises(ValueError, match="SHA-256"):
        inspect_csv(path, source={"sha256": "incorrect"})


def test_cli_cannot_overwrite_source_csv(tmp_path, monkeypatch):
    path = write_csv(tmp_path, [row()])
    original = path.read_bytes()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "scripts.spotify_importer",
            "inspect",
            "--csv",
            str(path),
            "--report",
            str(path),
        ],
    )
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 1
    assert path.read_bytes() == original


def test_versioned_download_and_source_manifest(tmp_path, monkeypatch):
    import kagglehub

    cached_dir = tmp_path / "cache" / "versions" / "7"
    cached_dir.mkdir(parents=True)
    cached = write_csv(cached_dir, [row()])

    def fake_download(handle, path):
        assert handle == "maharshipandya/-spotify-tracks-dataset/versions/7"
        assert path == "dataset.csv"
        return str(cached)

    monkeypatch.setattr(kagglehub, "dataset_download", fake_download)
    path, source = download_dataset(tmp_path / "raw", version=7)
    assert path.read_bytes() == cached.read_bytes()
    assert source["resolved_version"] == 7
    assert source["sha256"] == sha256_file(path)
    assert json.loads((path.parent / "source.json").read_text()) == source
