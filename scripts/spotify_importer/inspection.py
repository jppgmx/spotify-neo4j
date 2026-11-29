"""Perfil do CSV original e estimativa do grafo, sem conexão com o banco."""

from pathlib import Path

from .source import sha256_file
from .validation import REQUIRED_COLUMNS, read_csv, split_artists, validate_records


def inspect_csv(path: Path, source: dict | None = None) -> dict:
    raw, ignored = read_csv(path)
    validation = validate_records(raw)
    frame = validation.frame
    invalid = validation.invalid
    rejected = validation.rejections
    numeric = validation.numeric_profiles
    missing_counts = {
        column: int(raw[column].str.strip().eq("").sum()) for column in raw
    }
    valid = frame.loc[~invalid].copy()
    grouped = valid.groupby("track_id", sort=True)
    distinct_values = grouped[list(REQUIRED_COLUMNS)].nunique(dropna=False)
    property_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in ("track_id", "track_genre")
    ]
    conflicts = {}
    for column in property_columns:
        ids = distinct_values.index[distinct_values[column].gt(1)]
        conflicts[column] = {
            "track_ids": len(ids),
            "examples": [
                {
                    "track_id": track_id,
                    "values": frame.loc[
                        (~invalid) & frame.track_id.eq(track_id), column
                    ]
                    .drop_duplicates()
                    .tolist(),
                }
                for track_id in ids[:5]
            ],
        }
    genres = valid[["track_id", "track_genre"]].drop_duplicates()
    artists = valid[["track_id", "artists"]].copy()
    artists["artist"] = artists.artists.map(split_artists)
    artists = artists[["track_id", "artist"]].explode("artist").drop_duplicates()
    artist_counts = artists.groupby("track_id").size()
    collaborative = artist_counts.index[artist_counts.gt(1)]
    collaborations = artists[artists.track_id.isin(collaborative)]
    ranking = collaborations.groupby("artist").size().reset_index(name="shared_tracks")
    ranking = ranking.sort_values(["shared_tracks", "artist"], ascending=[False, True])
    bridges = (
        artists.merge(genres, on="track_id").groupby("artist").track_genre.nunique()
    )
    artist_context = {}
    for name in ("Anitta", "Coldplay"):
        track_ids = artists.loc[artists.artist.eq(name), "track_id"]
        partners = set(artists.loc[artists.track_id.isin(track_ids), "artist"]) - {name}
        artist_context[name] = {
            "tracks": len(track_ids),
            "direct_partners": len(partners),
        }
    fingerprint = sha256_file(path)
    if source is not None and source.get("sha256") != fingerprint:
        raise ValueError("O SHA-256 da origem não corresponde ao CSV inspecionado.")
    repeated = frame.loc[frame.track_id.ne("")].groupby("track_id").size()
    return {
        "file": {
            "path": str(path.resolve()),
            "bytes": path.stat().st_size,
            "sha256": fingerprint,
            "encoding": "utf-8-sig",
            "separator": ",",
        },
        "source": source,
        "records": len(frame),
        "columns": raw.columns.tolist(),
        "ignored_columns": ignored,
        "missing_values": missing_counts,
        "numeric_profiles": numeric,
        "explicit_values": raw.explicit.value_counts().to_dict(),
        "duplicate_records_without_index": int(raw.duplicated().sum()),
        "distinct_track_ids": int(
            frame.loc[frame.track_id.ne(""), "track_id"].nunique()
        ),
        "repeated_track_ids": int(repeated.gt(1).sum()),
        "extra_records_per_track_id": int((repeated - 1).sum()),
        "valid_records": int((~invalid).sum()),
        "rejected_records": len(rejected),
        "rejections": rejected,
        "conflicts": conflicts,
        "graph_preview": {
            "tracks": int(valid.track_id.nunique()),
            "artists": int(artists.artist.nunique()),
            "genres": int(genres.track_genre.nunique()),
            "performs_relationships": len(artists),
            "has_genre_relationships": len(genres),
            "tracks_with_multiple_genres": int(
                genres.groupby("track_id").size().gt(1).sum()
            ),
            "collaborative_tracks": len(collaborative),
            "artists_with_at_least_three_genres": int(bridges.ge(3).sum()),
            "top_collaborators": ranking.head(10).to_dict("records"),
            "artist_context": artist_context,
        },
        "conventions": {
            "record_number": "1-based CSV record after the header, not a physical line",
            "conflicts": "Distinct typed, trimmed values for valid records only",
            "graph_preview": "Distinct identities and edges in valid records; no database writes",
        },
    }
