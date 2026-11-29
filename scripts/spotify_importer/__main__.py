"""Download, inspeção, preparação e carga do grafo via linha de comando."""

import argparse
import csv
import json
from pathlib import Path

from neo4j.exceptions import DriverError, Neo4jError

from .database import (
    ANALYSIS_QUERIES,
    ROOT,
    DatabaseConfig,
    ensure_schema,
    execute_analysis,
    import_dataset,
)
from .inspection import inspect_csv
from .preparation import prepare_csv
from .source import download_dataset, write_json


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Baixar, validar e importar o dataset Spotify no Neo4j."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("download", "inspect", "load"):
        child = commands.add_parser(command)
        child.add_argument("--data-dir", type=Path, default=Path("data/raw"))
        child.add_argument(
            "--version", type=int, help="Versão positiva do dataset no Kaggle"
        )
        if command in ("inspect", "load"):
            child.add_argument(
                "--csv", type=Path, help="Usar um CSV local sem download"
            )
            child.add_argument(
                "--report",
                type=Path,
                default=Path(
                    "reports/inspection.json"
                    if command == "inspect"
                    else "reports/import.json"
                ),
            )
        if command == "load":
            child.add_argument(
                "--dry-run", action="store_true", help="Preparar sem acessar o banco"
            )
            child.add_argument("--batch-size", type=int, default=1000)
            child.add_argument("--env-file", type=Path, default=ROOT / ".env")
    schema = commands.add_parser("schema", help="Criar as restrições de unicidade")
    schema.add_argument("--env-file", type=Path, default=ROOT / ".env")
    query = commands.add_parser("query", help="Executar uma consulta de análise")
    query.add_argument("name", choices=ANALYSIS_QUERIES)
    query.add_argument("--artist")
    query.add_argument("--genre")
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = parser.parse_args()
    if getattr(args, "version", None) is not None and args.version < 1:
        parser.error("--version deve ser um inteiro positivo")
    if (
        args.command in ("inspect", "load")
        and args.csv is not None
        and args.version is not None
    ):
        parser.error("--version não se aplica ao usar --csv")
    if args.command == "load" and args.batch_size < 1:
        parser.error("--batch-size deve ser um inteiro positivo")
    if args.command == "query":
        if args.limit < 1:
            parser.error("--limit deve ser um inteiro positivo")
        if args.name == "discovery" and not (args.artist or "").strip():
            parser.error("discovery exige --artist")
        if args.name == "playlist" and not (args.genre or "").strip():
            parser.error("playlist exige --genre")
    try:
        if args.command in ("schema", "query"):
            config = DatabaseConfig.from_env(args.env_file)
            with config.connect() as driver:
                driver.verify_connectivity()
                if args.command == "schema":
                    result = ensure_schema(driver, config.database)
                else:
                    result = execute_analysis(
                        driver,
                        config.database,
                        args.name,
                        {
                            "artist": (args.artist or "").strip(),
                            "genre": (args.genre or "").strip(),
                            "limit": args.limit,
                        },
                    )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        source = None
        if args.command in ("inspect", "load") and args.csv is not None:
            path = args.csv
            manifest = path.parent / "source.json"
            if args.command == "load" and manifest.exists():
                source = json.loads(manifest.read_text(encoding="utf-8"))
        else:
            path, source = download_dataset(args.data_dir, args.version)
            print(f"CSV: {path} (versão: {source['resolved_version']})")
        if (
            args.command in ("inspect", "load")
            and args.report.resolve() == path.resolve()
        ):
            raise ValueError("O relatório não pode sobrescrever o CSV de origem.")
        if args.command == "inspect":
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
        if args.command == "load":
            dataset = prepare_csv(path, source)
            if args.dry_run:
                result = {
                    "status": "prepared",
                    "source": dataset.source,
                    **dataset.stats,
                    "rejections": dataset.rejections,
                }
                write_json(args.report, result)
            else:
                config = DatabaseConfig.from_env(args.env_file)
                with config.connect() as driver:
                    result = import_dataset(
                        driver,
                        config.database,
                        dataset,
                        args.batch_size,
                        args.report,
                    )
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, csv.Error, Neo4jError, DriverError) as error:
        parser.exit(1, f"Erro: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
