"""Leitura e validação compartilhadas entre inspeção e preparação da carga."""

import csv
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass
class ValidatedRecords:
    frame: pd.DataFrame
    invalid: pd.Series
    rejections: list[dict]
    numeric_profiles: dict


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


def validate_records(raw: pd.DataFrame) -> ValidatedRecords:
    frame = raw.apply(lambda column: column.str.strip())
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
    return ValidatedRecords(frame, invalid, rejected, numeric)
