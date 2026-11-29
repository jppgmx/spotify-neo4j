// O dataset não contém ID de artista: usamos o nome normalizado.
CREATE CONSTRAINT artist_name_unique IF NOT EXISTS
FOR (artist:Artist) REQUIRE artist.name IS UNIQUE;
