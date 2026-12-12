# Evaluating library search

## Decision

Use ranked search by default for exploratory questions. Keep **All terms** for narrow lookups. Both options run in the browser against the current project. Project text stays out of model requests unless selected for a question. A separate **Related terms** action sends a search query for terminology suggestions after confirmation. Suggestions remain optional and do not affect the benchmark.

## Reproducible comparison

We evaluated the [BEIR SciFact test split](https://huggingface.co/datasets/BeIR/scifact) on December 11, 2026. [SciFact](https://aclanthology.org/2020.emnlp-main.609/) pairs scientific claims with human judgments about which abstracts contain evidence. Retrieval counts both supporting and refuting records as relevant. The test measures whether researchers can find those records. It says nothing about whether a generated answer is correct.

We used the 809 training queries for development and the 300 test queries for measurement. Each test query searched the same 5,183 complete title and abstract records. We supplied no authors, dates or identifiers to the ranker. The test includes every judged query, even when the method returns no results.

| Method | Recall@5 | MRR@5 | nDCG@5 | Empty searches | p95 search time |
| --- | ---: | ---: | ---: | ---: | ---: |
| All terms | 0.0242 | 0.0267 | 0.0246 | 290 | 18.85 ms |
| Ranked BM25 | 0.7259 | 0.6272 | 0.6454 | 0 | 1.20 ms |
| Hashed TF-IDF with pgvector | 0.5343 | 0.4532 | 0.4630 | 0 | 9.43 ms |

- **Recall@5** averages the fraction of each query’s judged records found in the first five.
- **MRR@5** averages reciprocal rank of the first judged hit, assigning zero for misses.
- **nDCG@5** gives higher scores to relevant records near the top and divides by the best possible score for the query. Relevance is binary.

The [browser implementation](../frontend/src/search.ts) uses BM25 with k1 of 1.2, b of 0.75, term frequency weights of 3 for title, 2 for metadata and 1 for body text, plus a boost for title phrases. It retains negation tokens. Neither lexical method interprets negation or determines support for a claim. Queries written as full claims are particularly demanding for all-terms matching. Short identifier searches are covered separately in the frontend tests.

The [PostgreSQL experiment](../benchmarks/pgvector.py) uses signed feature hashing into 1,024 dimensions, log-scaled word counts, inverse document frequency and exact cosine distance. Hash collisions can distort ranking. These are lexical features. The result cannot predict neural embedding accuracy. No local or remote model was used for the benchmark and inference cost was zero.

Search times are from one run on a development machine. The Node.js timings exclude UI rendering and index construction. Indexing took 97 ms for all terms and 273 ms for ranked search. PostgreSQL timings include local database communication and exclude database creation, vector generation and ingestion. The application limits a project to 200 records, which can include longer documents. Absolute timings and retrieval scores need to be checked on representative reading lists.

## Repeat the benchmark

Run from the repository root with Node.js, unzip, curl and uv. The archive is checksum-verified before extraction. Keep data in the ignored development directory.

```sh
mkdir -p .solvio
curl -fL https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip -o .solvio/scifact.zip
npm run bench:search --prefix frontend -- train
npm run bench:search --prefix frontend -- test --vectors
```

Omit `--vectors` to test only browser algorithms. The optional comparison uses a temporary PostgreSQL instance with pgvector via uv. It needs no running database, production credentials or model service. The first run may download dependencies. It never connects to the application's database.

## Score a lab reading list

Use public, non-sensitive articles and freeze the corpus before scoring. Have researchers judge relevance independently and adjudicate disagreements. Keep test topics separate from training topics. Save a UTF-8 JSON file such as `.solvio/reading-list.json` with this structure.

```json
{
  "papers": [
    {"id":"a","title":"Follow-up outcomes","excerpt":"Initial assessment"},
    {"id":"b","title":"Pilot study","excerpt":"Study design"}
  ],
  "queries": [
    {"id":"q","text":"pilot","relevant":["b"]}
  ]
}
```

Use unique string IDs and one or more known relevant paper IDs per query. Optional paper fields are `authors`, `detail`, `doi`, `kind` and `key`. The command prints aggregate measurements. File paths passed to npm here are relative to the frontend directory.

```sh
npm run bench:search --prefix frontend -- --list ../.solvio/reading-list.json
```

For a future embedding comparison, supply a separate approved file with precomputed vectors. For the example above its shape is `{"documents":{"a":[1,0],"b":[0,1]},"queries":{"q":[0,1]}}`. Both mappings must match the dataset IDs exactly. Use the same model version for all vectors and record its provenance, text preparation, cost and generation latency with the results. The scorer validates dimensions and rejects zero and non-finite vectors.

```sh
npm run bench:search --prefix frontend -- --list ../.solvio/reading-list.json --vectors ../.solvio/vectors.json
```

No application vector storage is enabled by this experiment. A production pilot still needs researcher-curated reading lists, comparisons with neural and hybrid retrieval, access revocation tests, deletion tests and a decision about which destinations may process library text.
