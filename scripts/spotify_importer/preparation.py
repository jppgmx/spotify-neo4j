"""Consolidação determinística antes de qualquer escrita no Neo4j."""

from dataclasses import dataclass
from pathlib import Path

from .source import DATASET, sha256_file
from .validation import (
    FLOAT_COLUMNS,
    INTEGER_COLUMNS,
    read_csv,
    split_artists,
    validate_records,
)


@dataclass
class PreparedDataset:
    rows: list[dict]
    stats: dict
    rejections: list[dict]
    source: dict


def prepare_csv(path: Path, source: dict | None = None) -> PreparedDataset:
    fingerprint = sha256_file(path)
    if source is not None and source.get("sha256") != fingerprint:
        raise ValueError("O SHA-256 da origem não corresponde ao CSV da carga.")
    raw, _ = read_csv(path)
    validated = validate_records(raw)
    valid = validated.frame.loc[~validated.invalid].copy()
    if valid.empty:
        raise ValueError("Nenhum registro válido para importar.")
    for column in INTEGER_COLUMNS:
        valid[column] = valid[column].astype("int64")
    for column in FLOAT_COLUMNS:
        valid[column] = valid[column].astype(float)
    valid["explicit"] = valid.explicit.astype(bool)
    property_columns = [
        "track_name",
        "album_name",
        "explicit",
        *INTEGER_COLUMNS,
        *FLOAT_COLUMNS,
    ]
    grouped = valid.groupby("track_id", sort=True)
    conflict_counts = grouped[property_columns].nunique(dropna=False)
    unexpected = {
        column: int(conflict_counts[column].gt(1).sum())
        for column in property_columns
        if column != "popularity" and conflict_counts[column].gt(1).any()
    }
    if unexpected:
        raise ValueError(
            f"Propriedades conflitantes sem regra de consolidação: {unexpected}"
        )
    canonical = grouped[property_columns].first()
    canonical["popularity_min"] = grouped.popularity.min()
    canonical["popularity_max"] = grouped.popularity.max()
    canonical["popularity"] = canonical.popularity_max
    artists = grouped.artists.agg(
        lambda credits: sorted(
            {artist for credit in credits for artist in split_artists(credit)}
        )
    )
    genres = grouped.track_genre.agg(lambda values: sorted(set(values)))
    provenance = {
        "source_dataset": DATASET,
        "source_sha256": fingerprint,
        "source_version": source.get("resolved_version") if source else None,
    }
    rows = []
    for properties in canonical.reset_index().to_dict("records"):
        track_id = properties.pop("track_id")
        rows.append(
            {
                "track_id": track_id,
                "properties": {**properties, **provenance},
                "artists": artists.at[track_id],
                "genres": genres.at[track_id],
            }
        )
    return PreparedDataset(
        rows=rows,
        stats={
            "input_records": len(raw),
            "valid_records": len(valid),
            "rejected_records": len(validated.rejections),
            "tracks_prepared": len(rows),
            "records_consolidated": len(valid) - len(rows),
            "popularity_conflicts": int(conflict_counts.popularity.gt(1).sum()),
            "artists": len({artist for row in rows for artist in row["artists"]}),
            "genres": len({genre for row in rows for genre in row["genres"]}),
            "performs_relationships": sum(len(row["artists"]) for row in rows),
            "has_genre_relationships": sum(len(row["genres"]) for row in rows),
        },
        rejections=validated.rejections,
        source={"file": str(path.resolve()), **provenance},
    )
