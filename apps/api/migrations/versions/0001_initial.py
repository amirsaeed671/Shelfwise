"""Initial schema: products, BM25 index tables, embeddings, query log.

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


UPGRADE = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE products (
    id          text PRIMARY KEY,               -- Open Food Facts barcode
    name        text NOT NULL,
    brand       text,
    shelf       text NOT NULL CHECK (shelf IN ('supplements', 'snacks', 'drinks')),
    categories  text[] NOT NULL DEFAULT '{}',
    labels      text[] NOT NULL DEFAULT '{}',
    allergens   text[] NOT NULL DEFAULT '{}',
    ingredients text NOT NULL DEFAULT '',
    quantity    text,
    nutrition   jsonb NOT NULL DEFAULT '{}',    -- per 100 g, see data/ingest.py
    nutriscore  text,
    nova        smallint,
    image_url   text,
    popularity  integer NOT NULL DEFAULT 0,     -- OFF unique scans
    facets      text NOT NULL DEFAULT '',       -- categories + labels, joined, for search
    -- Field weights for lexical search: name > brand/categories/labels > ingredients.
    search_tsv  tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', name), 'A') ||
        setweight(to_tsvector('english', coalesce(brand, '')), 'B') ||
        setweight(to_tsvector('english', facets), 'B') ||
        setweight(to_tsvector('english', ingredients), 'C')
    ) STORED,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX products_search_tsv_idx ON products USING gin (search_tsv);
CREATE INDEX products_shelf_idx ON products (shelf);

-- Okapi BM25 over the stemmed lexemes of search_tsv. Postgres' own ts_rank has no IDF,
-- so we keep a small inverted index and score BM25 in SQL. Rebuilt by the loader.
-- A term's BM25 contribution depends only on (term, product), so it's precomputed into
-- bm25_postings.weight and a query is just a sum over the query terms' postings.
CREATE TABLE bm25_postings (
    term       text NOT NULL,
    product_id text NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    tf         real NOT NULL,                   -- field-weighted term frequency
    weight     real NOT NULL DEFAULT 0,         -- this term's BM25 score for this product
    PRIMARY KEY (term, product_id)
);
CREATE TABLE bm25_docs (
    product_id text PRIMARY KEY REFERENCES products (id) ON DELETE CASCADE,
    len        real NOT NULL
);
CREATE TABLE bm25_terms (
    term text PRIMARY KEY,
    df   integer NOT NULL,
    idf  real NOT NULL
);
CREATE TABLE bm25_stats (
    id      smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    n_docs  integer NOT NULL,
    avg_len real NOT NULL,
    k1      real NOT NULL,
    b       real NOT NULL,
    built_at timestamptz NOT NULL DEFAULT now()
);

-- Which embedding model produced the vectors, so a mismatch can be detected.
CREATE TABLE embedding_models (
    model_id        text PRIMARY KEY,
    dim             integer NOT NULL,
    library         text NOT NULL,
    query_prefix    text NOT NULL,
    products_embedded integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE product_embeddings (
    product_id text PRIMARY KEY REFERENCES products (id) ON DELETE CASCADE,
    model_id   text NOT NULL REFERENCES embedding_models (model_id),
    embedding  vector(384) NOT NULL
);
CREATE INDEX product_embeddings_hnsw_idx
    ON product_embeddings USING hnsw (embedding vector_cosine_ops);

-- One row per search. No IP address, no user identifier. Kept for 30 days.
CREATE TABLE query_log (
    id             bigserial PRIMARY KEY,
    created_at     timestamptz NOT NULL DEFAULT now(),
    query          text NOT NULL,
    mode           text NOT NULL,               -- requested: rerank | hybrid | bm25 | vector
    path           text NOT NULL,               -- served: rerank | hybrid | bm25 | vector |
                                                -- fallback-timeout | fallback-error |
                                                -- fallback-budget | fallback-disabled
    prompt_version text,
    model_id       text,
    input_tokens   integer NOT NULL DEFAULT 0,
    output_tokens  integer NOT NULL DEFAULT 0,
    cost_usd       numeric(12, 8) NOT NULL DEFAULT 0,
    latency_ms     integer NOT NULL,
    retrieve_ms    integer,
    rerank_ms      integer,
    n_results      integer NOT NULL DEFAULT 0,
    dropped_ids    integer NOT NULL DEFAULT 0,  -- IDs the model returned that weren't candidates
    error          text,
    source         text NOT NULL DEFAULT 'web'  -- web | eval | test
);
CREATE INDEX query_log_created_at_idx ON query_log (created_at);

"""

DOWNGRADE = """
DROP TABLE IF EXISTS query_log;
DROP TABLE IF EXISTS product_embeddings;
DROP TABLE IF EXISTS embedding_models;
DROP TABLE IF EXISTS bm25_stats;
DROP TABLE IF EXISTS bm25_terms;
DROP TABLE IF EXISTS bm25_docs;
DROP TABLE IF EXISTS bm25_postings;
DROP TABLE IF EXISTS products;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
