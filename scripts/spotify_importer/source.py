"""Origem reproduzível do CSV, mantida fora do versionamento."""

import hashlib
import json
import os
import shutil
from pathlib import Path

DATASET = "maharshipandya/-spotify-tracks-dataset"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def download_dataset(data_dir: Path, version: int | None = None) -> tuple[Path, dict]:
    if version is not None and version < 1:
        raise ValueError("A versão do dataset deve ser um inteiro positivo.")
    # Configurar antes do import: kagglehub consulta o ambiente ao inicializar.
    os.environ.setdefault("KAGGLEHUB_CACHE", str(Path(".cache/kagglehub").resolve()))
    import kagglehub

    handle = f"{DATASET}/versions/{version}" if version else DATASET
    cached = Path(kagglehub.dataset_download(handle, path="dataset.csv"))
    resolved_version = next(
        (
            int(parent.name)
            for parent in cached.parents
            if parent.parent.name == "versions" and parent.name.isdigit()
        ),
        version,
    )
    if version is not None and resolved_version != version:
        raise ValueError("O arquivo baixado não corresponde à versão solicitada.")
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "dataset.csv"
    if target.resolve() != cached.resolve():
        shutil.copyfile(cached, target)
    source = {
        "dataset": DATASET,
        "url": f"https://www.kaggle.com/datasets/{DATASET}",
        "requested_version": version,
        "resolved_version": resolved_version,
        "sha256": sha256_file(target),
        "bytes": target.stat().st_size,
    }
    write_json(data_dir / "source.json", source)
    return target, source
