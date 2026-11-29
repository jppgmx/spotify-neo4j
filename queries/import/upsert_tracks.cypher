// $rows contém faixas já validadas e consolidadas pelo Python.
// Nó e associações são gravados na mesma transação do lote.
UNWIND $rows AS row
MERGE (track:Track {track_id: row.track_id})
SET track += row.properties
FOREACH (artist_name IN row.artists |
    MERGE (artist:Artist {name: artist_name})
    MERGE (artist)-[:PERFORMS]->(track)
)
FOREACH (genre_name IN row.genres |
    MERGE (genre:Genre {name: genre_name})
    MERGE (track)-[:HAS_GENRE]->(genre)
);
