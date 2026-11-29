"""Teste opt-in: usa o Neo4j local e desfaz todos os dados sintéticos."""

import os
from uuid import uuid4

import pytest

from scripts.spotify_importer.database import (
    ANALYSIS_QUERIES,
    DatabaseConfig,
    ensure_schema,
    read_query,
)
from scripts.spotify_importer.preparation import prepare_csv


@pytest.mark.skipif(
    os.environ.get("NEO4J_INTEGRATION") != "1", reason="Exige Neo4j local"
)
def test_schema_idempotency_and_four_required_queries(make_csv):
    token = uuid4().hex
    names = {
        name: f"test-{token}-{name}" for name in ("Alice", "Bob", "Carol", "Dan", "Eve")
    }
    genres = {genre: f"test-{token}-{genre}" for genre in ("pop", "rock", "jazz")}
    ids = [token[:20] + f"{index:02d}" for index in range(5)]
    rows = []
    for index, credits, genre, props in [
        (0, ["Alice", "Bob", "Carol"], "pop", {}),
        (0, ["Alice", "Bob", "Carol"], "rock", {}),
        (1, ["Bob", "Dan"], "pop", {}),
        (2, ["Alice", "Eve"], "jazz", {"energy": "0.8"}),
        (3, ["Eve", "Dan"], "pop", {"popularity": "80"}),
        (4, ["Bob"], "pop", {}),
    ]:
        rows.append(
            {
                "track_id": ids[index],
                "artists": ";".join(names[name] for name in credits),
                "track_genre": genres[genre],
                **props,
            }
        )
    dataset = prepare_csv(make_csv(rows))
    config = DatabaseConfig.from_env()
    with config.connect() as driver:
        driver.verify_connectivity()
        ensure_schema(driver, config.database)
        assert ensure_schema(driver, config.database)["constraints_added"] == 0
        with (
            driver.session(database=config.database) as session,
            session.begin_transaction() as tx,
        ):
            try:
                query = read_query("import/upsert_tracks.cypher")
                first = tx.run(query, rows=dataset.rows).consume().counters
                assert first.nodes_created == 13
                assert first.relationships_created == 16
                second = tx.run(query, rows=dataset.rows).consume().counters
                assert second.nodes_created == second.relationships_created == 0
                params = {
                    "limit": 100000,
                    "artist": names["Alice"],
                    "genre": genres["pop"],
                }
                results = {
                    name: tx.run(read_query(path), params).data()
                    for name, path in ANALYSIS_QUERIES.items()
                    if name != "counts"
                }
                collaborators = {
                    row["artist"]: row["shared_tracks"]
                    for row in results["collaborators"]
                }
                assert collaborators[names["Alice"]] == 2
                assert collaborators[names["Bob"]] == 2
                bridges = [
                    row for row in results["genres"] if row["artist"] in names.values()
                ]
                assert [row["artist"] for row in bridges] == [names["Alice"]]
                assert bridges[0]["genre_count"] == 3
                assert [row["artist"] for row in results["discovery"]] == [names["Dan"]]
                assert results["discovery"][0]["shared_partners"] == sorted(
                    [names["Bob"], names["Eve"]]
                )
                playlist = results["playlist"]
                assert [row["track_id"] for row in playlist] == sorted(
                    [ids[0], ids[1], ids[4]]
                )
                assert playlist[0]["artists"] == sorted(
                    names[name] for name in ("Alice", "Bob", "Carol")
                )
            finally:
                tx.rollback()
