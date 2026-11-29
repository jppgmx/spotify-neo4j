// Contagens globais dos rótulos e tipos de relacionamento do projeto.
CALL () { MATCH (:Track) RETURN count(*) AS tracks }
CALL () { MATCH (:Artist) RETURN count(*) AS artists }
CALL () { MATCH (:Genre) RETURN count(*) AS genres }
CALL () {
    MATCH (:Artist)-[relationship:PERFORMS]->(:Track)
    RETURN count(relationship) AS performs_relationships
}
CALL () {
    MATCH (:Track)-[relationship:HAS_GENRE]->(:Genre)
    RETURN count(relationship) AS has_genre_relationships
}
RETURN tracks, artists, genres, performs_relationships, has_genre_relationships;
