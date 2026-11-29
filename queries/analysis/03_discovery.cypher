// $artist: nome exato do artista de origem; $limit: máximo de candidatos.
MATCH (origin:Artist {name: $artist})-[:PERFORMS]->(:Track)<-[:PERFORMS]-(partner:Artist)
WHERE origin <> partner
WITH DISTINCT origin, partner
MATCH (partner)-[:PERFORMS]->(:Track)<-[:PERFORMS]-(candidate:Artist)
WHERE candidate <> origin AND candidate <> partner
  AND NOT EXISTS {
      MATCH (origin)-[:PERFORMS]->(:Track)<-[:PERFORMS]-(candidate)
  }
WITH DISTINCT candidate, partner
ORDER BY partner.name
WITH candidate, collect(partner.name) AS shared_partners
RETURN candidate.name AS artist, shared_partners,
       size(shared_partners) AS shared_partner_count
ORDER BY shared_partner_count DESC, artist ASC
LIMIT $limit;
