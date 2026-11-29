// $limit: quantidade máxima de artistas.
MATCH (artist:Artist)-[:PERFORMS]->(track:Track)<-[:PERFORMS]-(partner:Artist)
WHERE artist <> partner
WITH artist, count(DISTINCT track) AS shared_tracks,
     count(DISTINCT partner) AS distinct_partners
RETURN artist.name AS artist, shared_tracks, distinct_partners
ORDER BY shared_tracks DESC, artist ASC
LIMIT $limit;
