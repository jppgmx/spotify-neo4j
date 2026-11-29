"""Execute com python -m scripts.spotify_importer download|inspect."""

import argparse
import csv
import json
from pathlib import Path

from .inspection import inspect_csv
from .source import download_dataset, write_json


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Baixar e inspecionar o dataset Spotify."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("download", "inspect"):
        child = commands.add_parser(command)
        child.add_argument("--data-dir", type=Path, default=Path("data/raw"))
        child.add_argument(
            "--version", type=int, help="Versão positiva do dataset no Kaggle"
        )
        if command == "inspect":
            child.add_argument(
                "--csv", type=Path, help="Inspecionar um CSV local sem download"
            )
            child.add_argument(
                "--report", type=Path, default=Path("reports/inspection.json")
            )
    args = parser.parse_args()
    if args.version is not None and args.version < 1:
        parser.error("--version deve ser um inteiro positivo")
    if args.command == "inspect" and args.csv is not None and args.version is not None:
        parser.error("--version não se aplica ao usar --csv")
    try:
        source = None
        if args.command == "inspect" and args.csv is not None:
            path = args.csv
        else:
            path, source = download_dataset(args.data_dir, args.version)
            print(f"CSV: {path} (versão: {source['resolved_version']})")
        if args.command == "inspect":
            if args.report.resolve() == path.resolve():
                raise ValueError("O relatório não pode sobrescrever o CSV de origem.")
            report = inspect_csv(path, source)
            write_json(args.report, report)
            print(
                json.dumps(
                    {
                        "records": report["records"],
                        "distinct_track_ids": report["distinct_track_ids"],
                        "rejected_records": report["rejected_records"],
                        "graph_preview": report["graph_preview"],
                        "report": str(args.report),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Erro: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
