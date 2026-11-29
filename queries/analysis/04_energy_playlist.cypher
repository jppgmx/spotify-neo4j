// $genre: nome exato do gênero; $limit: tamanho máximo da playlist.
MATCH (:Genre {name: $genre})<-[:HAS_GENRE]-(track:Track)
WHERE track.popularity > 80 AND track.energy > 0.8
WITH DISTINCT track
ORDER BY track.danceability DESC, track.track_id ASC
LIMIT $limit
MATCH (artist:Artist)-[:PERFORMS]->(track)
WITH track, artist
ORDER BY artist.name
WITH track, collect(DISTINCT artist.name) AS artists
RETURN track.track_id AS track_id, track.track_name AS track_name, artists,
       track.popularity AS popularity, track.energy AS energy,
       track.danceability AS danceability
ORDER BY danceability DESC, track_id ASC;
