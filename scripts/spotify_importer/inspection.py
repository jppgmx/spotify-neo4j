"""Perfil do CSV original e estimativa do grafo, sem conexão com o banco."""

import csv
from pathlib import Path

import pandas as pd

from .source import sha256_file

INTEGER_COLUMNS = ("popularity", "duration_ms", "key", "mode", "time_signature")
FLOAT_COLUMNS = (
    "danceability",
    "energy",
    "loudness",
    "speechiness",
    "acousticness",
    "instrumentalness",
    "liveness",
    "valence",
    "tempo",
)
IDENTITY_COLUMNS = ("track_id", "track_name", "artists", "track_genre")
REQUIRED_COLUMNS = (
    "track_id",
    "artists",
    "album_name",
    "track_name",
    "explicit",
    "track_genre",
    *INTEGER_COLUMNS,
    *FLOAT_COLUMNS,
)
UNIT_INTERVAL_COLUMNS = (
    "danceability",
    "energy",
    "speechiness",
    "acousticness",
    "instrumentalness",
    "liveness",
    "valence",
)
BOUNDS = {
    **{column: (0, 1) for column in UNIT_INTERVAL_COLUMNS},
    "popularity": (0, 100),
    "duration_ms": (0, None),
    "tempo": (0, None),
    "key": (0, 11),
    "mode": (0, 1),
    "time_signature": (0, None),
}


def split_artists(value: str) -> list[str]:
    return list(
        dict.fromkeys(name.strip() for name in value.split(";") if name.strip())
    )


def read_csv(path: Path) -> tuple[pd.DataFrame, list[str]]:
    # Validar a estrutura antes de o pandas inferir ou renomear colunas.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, None)
        if not header:
            raise ValueError("CSV vazio ou sem cabeçalho.")
        if len(header) != len(set(header)):
            raise ValueError("O CSV tem nomes de colunas duplicados.")
        for record_number, row in enumerate(reader, start=1):
            if len(row) != len(header):
                raise ValueError(
                    f"Registro {record_number}: esperado {len(header)} campos, "
                    f"recebidos {len(row)} (fim na linha física {reader.line_num})."
                )
    # Não interpretar nomes como 'NA' ou 'NULL' como valores ausentes.
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    ignored = [column for column in frame if column == "Unnamed: 0"]
    frame = frame.drop(columns=ignored)
    missing = sorted(set(REQUIRED_COLUMNS) - set(frame.columns))
    if missing:
        raise ValueError(f"Colunas obrigatórias ausentes: {', '.join(missing)}")
    return frame, ignored


def inspect_csv(path: Path, source: dict | None = None) -> dict:
    raw, ignored = read_csv(path)
    frame = raw.apply(lambda column: column.str.strip())
    missing_counts = {column: int(frame[column].eq("").sum()) for column in frame}
    reasons: dict[str, pd.Series] = {}
    for column in IDENTITY_COLUMNS:
        reasons[f"missing_{column}"] = frame[column].eq("")
    reasons["invalid_track_id"] = ~frame.track_id.str.fullmatch(r"[A-Za-z0-9]{22}")
    numeric = {}
    for column in (*INTEGER_COLUMNS, *FLOAT_COLUMNS):
        values = pd.to_numeric(frame[column], errors="coerce")
        invalid = values.isna() | values.isin([float("inf"), float("-inf")])
        if column in INTEGER_COLUMNS:
            invalid |= values.mod(1).ne(0)
        lower, upper = BOUNDS.get(column, (None, None))
        if lower is not None:
            invalid |= values.lt(lower)
        if upper is not None:
            invalid |= values.gt(upper)
        reasons[f"invalid_{column}"] = invalid
        usable = values[~invalid]
        numeric[column] = {
            "target_type": "integer" if column in INTEGER_COLUMNS else "float",
            "invalid_records": int(invalid.sum()),
            "min": float(usable.min()) if not usable.empty else None,
            "max": float(usable.max()) if not usable.empty else None,
            "zero_records": int(values.eq(0).sum()),
        }
        frame[column] = values
    reasons["invalid_explicit"] = ~frame.explicit.str.lower().isin(["true", "false"])
    frame["explicit"] = frame.explicit.str.lower().map({"true": True, "false": False})
    artist_lists = frame.artists.map(split_artists)
    reasons["missing_artist_tokens"] = artist_lists.map(len).eq(0)
    reasons["empty_artist_token"] = frame.artists.map(
        lambda value: any(not token.strip() for token in value.split(";"))
    )
    invalid = pd.DataFrame(reasons).any(axis=1)
    rejected = [
        {
            "record_number": int(index) + 1,
            "track_id": raw.at[index, "track_id"],
            "reasons": [name for name, mask in reasons.items() if mask.at[index]],
        }
        for index in frame.index[invalid]
    ]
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
