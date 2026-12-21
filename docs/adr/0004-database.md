# 0004: PostgreSQL with VectorChord

## Context

The application must store and search embeddings with 4096 dimensions. pgvector can store them, but its indexes accept at most 2000 dimensions for `vector` and 4000 for `halfvec`.

## Decision

- PostgreSQL 18 with the VectorChord extension, from the image `tensorchord/vchord-postgres`.
- VectorChord uses the `vector` type of pgvector, and its `vchordrq` index accepts 4096 dimensions.
- Source parts and concepts have an embedding column. There is no index yet, because exact search is sufficient for small tables.

## Consequences

- An index on full embeddings is possible, without a separate step to reduce or re-rank them.
- PostgreSQL 19 must wait for a VectorChord image.
- A hosted database must support VectorChord. Many providers support only pgvector.
- VectorChord has the license AGPLv3 or ELv2. It runs as a separate service, and this repository does not contain its code.
