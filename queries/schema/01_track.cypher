// Identidade da faixa no Spotify; também cria o índice de unicidade.
CREATE CONSTRAINT track_id_unique IF NOT EXISTS
FOR (track:Track) REQUIRE track.track_id IS UNIQUE;
