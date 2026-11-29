MATCH (artist:Artist)-[:PERFORMS]->(:Track)-[:HAS_GENRE]->(genre:Genre)
WITH DISTINCT artist, genre
ORDER BY genre.name
WITH artist, collect(genre.name) AS genres
WHERE size(genres) >= 3
RETURN artist.name AS artist, size(genres) AS genre_count, genres
ORDER BY genre_count DESC, artist ASC
LIMIT $limit;
