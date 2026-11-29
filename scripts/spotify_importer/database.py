"""Execução parametrizada dos arquivos Cypher pelo driver oficial."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

from .preparation import PreparedDataset
from .source import write_json

ROOT = Path(__file__).resolve().parents[2]
QUERIES = ROOT / "queries"
ANALYSIS_QUERIES = {
    "collaborators": "analysis/01_collaborators.cypher",
    "genres": "analysis/02_genre_bridges.cypher",
    "discovery": "analysis/03_discovery.cypher",
    "playlist": "analysis/04_energy_playlist.cypher",
    "counts": "verify_counts.cypher",
}


@dataclass(frozen=True)
class DatabaseConfig:
    uri: str
    username: str
    password: str = field(repr=False)
    database: str = "neo4j"

    @classmethod
    def from_env(cls, env_file: Path = ROOT / ".env") -> "DatabaseConfig":
        load_dotenv(env_file, override=False)
        names = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE")
        missing = [name for name in names if not os.environ.get(name, "").strip()]
        if missing:
            raise ValueError(f"Configurações ausentes: {', '.join(missing)}")
        return cls(*(os.environ[name] for name in names))

    def connect(self):
        return GraphDatabase.driver(
            self.uri,
            auth=(self.username, self.password),
            connection_timeout=10,
        )


def read_query(relative_path: str) -> str:
    return (QUERIES / relative_path).read_text(encoding="utf-8")


def _execute_write(tx, query: str, parameters: dict) -> dict:
    summary = tx.run(query, parameters).consume()
    return {
        "nodes_created": summary.counters.nodes_created,
        "relationships_created": summary.counters.relationships_created,
        "constraints_added": summary.counters.constraints_added,
    }


def ensure_schema(driver, database: str) -> dict:
    totals = {"nodes_created": 0, "relationships_created": 0, "constraints_added": 0}
    with driver.session(database=database) as session:
        for path in sorted((QUERIES / "schema").glob("*.cypher")):
            counters = session.execute_write(
                _execute_write, path.read_text(encoding="utf-8"), {}
            )
            for name, count in counters.items():
                totals[name] += count
    return totals


def import_dataset(
    driver,
    database: str,
    dataset: PreparedDataset,
    batch_size: int = 1000,
    report_path: Path = Path("reports/import.json"),
) -> dict:
    if batch_size < 1:
        raise ValueError("O tamanho do lote deve ser positivo.")
    query = read_query("import/upsert_tracks.cypher")
    report = {
        "status": "running",
        "source": dataset.source,
        **dataset.stats,
        "rejections": dataset.rejections,
        "batch_size": batch_size,
        "batches_committed": 0,
        "tracks_processed": 0,
        "nodes_created": 0,
        "relationships_created": 0,
    }
    write_json(report_path, report)
    try:
        driver.verify_connectivity()
        report["schema"] = ensure_schema(driver, database)
        with driver.session(database=database) as session:
            for offset in range(0, len(dataset.rows), batch_size):
                batch = dataset.rows[offset : offset + batch_size]
                counters = session.execute_write(_execute_write, query, {"rows": batch})
                report["batches_committed"] += 1
                report["tracks_processed"] += len(batch)
                report["nodes_created"] += counters["nodes_created"]
                report["relationships_created"] += counters["relationships_created"]
                write_json(report_path, report)
        report["status"] = "completed"
    except Exception as error:
        report["status"] = "failed"
        report["error_type"] = type(error).__name__
        write_json(report_path, report)
        raise
    write_json(report_path, report)
    return report


def execute_analysis(driver, database: str, name: str, parameters: dict) -> list[dict]:
    query = read_query(ANALYSIS_QUERIES[name])

    def read(tx):
        return tx.run(query, parameters).data()

    with driver.session(database=database) as session:
        return session.execute_read(read)
