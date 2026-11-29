import json
import sys

import pytest

from scripts.spotify_importer.__main__ import main
from scripts.spotify_importer.database import DatabaseConfig, import_dataset
from scripts.spotify_importer.preparation import prepare_csv


def test_consolidation_preserves_edges_popularity_range_and_types(make_csv):
    rows = [
        {"artists": " Bob;Alice;Bob ", "popularity": "81"},
        {"artists": "Carol;Alice", "track_genre": "rock", "popularity": "90"},
        {"artists": " Bob;Alice;Bob ", "popularity": "81"},
        {"track_id": "B" * 22, "artists": "Solo"},
        {"track_id": "C" * 22, "artists": ""},
    ]
    prepared = prepare_csv(make_csv(rows))
    assert prepared.stats["input_records"] == 5
    assert prepared.stats["valid_records"] == 4
    assert prepared.stats["rejected_records"] == 1
    assert prepared.stats["tracks_prepared"] == 2
    track = prepared.rows[0]
    assert track["artists"] == ["Alice", "Bob", "Carol"]
    assert track["genres"] == ["pop", "rock"]
    props = track["properties"]
    assert (props["popularity_min"], props["popularity_max"], props["popularity"]) == (
        81,
        90,
        90,
    )
    assert type(props["popularity"]) is int
    assert type(props["energy"]) is float
    assert props["explicit"] is False
    reversed_data = prepare_csv(make_csv(list(reversed(rows)), name="reversed.csv"))
    for original, reversed_track in zip(prepared.rows, reversed_data.rows, strict=True):
        original["properties"].pop("source_sha256")
        reversed_track["properties"].pop("source_sha256")
        assert original == reversed_track


def test_conflict_stops_cli_before_database_connection(make_csv, monkeypatch, capsys):
    path = make_csv([{}, {"energy": "0.5"}])
    monkeypatch.setattr(
        DatabaseConfig, "from_env", lambda *args: pytest.fail("Banco acessado")
    )
    monkeypatch.setattr(sys, "argv", ["importer", "load", "--csv", str(path)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 1
    assert "Propriedades conflitantes" in capsys.readouterr().err


def test_dry_run_does_not_access_environment_or_database(
    make_csv, tmp_path, monkeypatch
):
    path = make_csv([{}])
    report = tmp_path / "report.json"
    monkeypatch.setattr(
        DatabaseConfig, "from_env", lambda *args: pytest.fail("Banco acessado")
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "importer",
            "load",
            "--csv",
            str(path),
            "--dry-run",
            "--report",
            str(report),
        ],
    )
    assert main() == 0
    result = json.loads(report.read_text())
    assert result["status"] == "prepared"
    assert result["tracks_prepared"] == 1


def test_preparation_rejects_empty_dataset_and_wrong_provenance(make_csv):
    with pytest.raises(ValueError, match="Nenhum registro válido"):
        prepare_csv(make_csv([{"artists": ""}]))
    with pytest.raises(ValueError, match="SHA-256"):
        prepare_csv(make_csv([{}]), {"sha256": "wrong"})


def test_config_preserves_environment_and_hides_password(tmp_path, monkeypatch):
    values = {
        "NEO4J_URI": "bolt://localhost:7687",
        "NEO4J_USERNAME": "neo4j",
        "NEO4J_PASSWORD": "test-secret",
        "NEO4J_DATABASE": "neo4j",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    env = tmp_path / ".env"
    env.write_text("NEO4J_PASSWORD=other-secret\n")
    config = DatabaseConfig.from_env(env)
    assert config.password == "test-secret"
    assert "test-secret" not in repr(config)
    monkeypatch.delenv("NEO4J_PASSWORD")
    env.write_text("")
    with pytest.raises(ValueError, match="NEO4J_PASSWORD"):
        DatabaseConfig.from_env(env)


def test_failed_batch_keeps_committed_progress(make_csv, tmp_path, monkeypatch):
    dataset = prepare_csv(make_csv([{}, {"track_id": "B" * 22}]))
    report = tmp_path / "import.json"

    class Session:
        calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute_write(self, *args):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("Falha simulada no segundo lote")
            return {"nodes_created": 4, "relationships_created": 3}

    class Driver:
        def verify_connectivity(self):
            pass

        def session(self, **kwargs):
            return Session()

    monkeypatch.setattr(
        "scripts.spotify_importer.database.ensure_schema", lambda *args: {}
    )
    with pytest.raises(RuntimeError, match="Falha simulada"):
        import_dataset(Driver(), "neo4j", dataset, batch_size=1, report_path=report)
    progress = json.loads(report.read_text())
    assert progress["status"] == "failed"
    assert progress["batches_committed"] == 1
    assert progress["tracks_processed"] == 1
    assert progress["nodes_created"] == 4


@pytest.mark.parametrize(
    "arguments",
    [
        ["load", "--batch-size", "0"],
        ["query", "discovery"],
        ["query", "playlist"],
        ["query", "counts", "--limit", "0"],
    ],
)
def test_invalid_cli_arguments_fail_early(arguments, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["importer", *arguments])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 2
