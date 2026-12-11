# RAG Pipeline with pgvector
 
A retrieval-augmented generation (RAG) data pipeline built on Postgres and pgvector. It ingests a mixed corpus of PDFs, cleans and deduplicates the text, splits it into overlapping chunks, embeds them, stores the vectors in Postgres, and retrieves the most relevant chunks for a question. A small evaluation harness measures retrieval quality, so every design change can be judged against a baseline.
 
**Status:** ingestion, chunking, embedding, retrieval, and evaluation work. LLM answer generation is not built yet (see the roadmap).
 
## Highlights
 
- **Idempotent pipeline.** Re-running ingestion or embedding never creates duplicates. Upserts update a row only when its content or topic actually changed.
- **Defensive ingestion.** Hidden folders (such as Jupyter checkpoints) are skipped, and files with identical content under different paths are detected by content hash.
- **Tested chunking.** `chunk_text` has unit tests for the edge cases: empty text, text shorter than the window, exact-fit windows, redundant tails, and invalid overlap.
- **Retrieval measured at two strictness levels.** On 12 hand-written questions, the right *document* appears in the top 3 for **12 / 12**, but a chunk that also contains the *answer* appears for **11 / 12 (92%)**. On the first strict run it was only **6 / 11 (55%)**, and the gap between those runs came from a documented label audit (see Results).
- **Labels checked against the source text.** Each question's expected answer phrases come from the source PDFs, so the test cannot pass by construction, and every later label change is recorded with its reason.
 
## Architecture
 
```mermaid
flowchart LR
    A[data/raw files] --> B[ingest.py<br/>read, clean, dedupe, tag topic]
    B --> C[(documents)]
    C --> D[embed_chunks.py<br/>chunk + embed]
    D --> E[(chunks<br/>vector 384)]
    Q[question] --> F[retrieve.py<br/>cosine distance]
    E --> F
    F --> G[top-k chunks]
    G -.-> H[LLM generation<br/>planned]
```
 
## Stack
 
| Layer | Choice |
|---|---|
| Language | Python |
| Database | Postgres 16 with pgvector, run in Docker |
| PDF text extraction | pypdf |
| Embeddings | sentence-transformers, `all-MiniLM-L6-v2` (384 dimensions) |
| DB driver | psycopg 3 with the pgvector adapter |
| Tests | pytest |
 
## Repository layout
 
```
.
├── README.md
├── docker-compose.yml        # Postgres + pgvector (container: rag-db)
├── requirements.txt
├── .env.example              # connection settings, no real secrets
├── check_labels.py           # confirms every expected source has a chunk containing an answer phrase
├── data/raw/                 # input documents (git-ignored)
│   ├── guides/
│   ├── interviews/
│   ├── papers/
│   └── slides/
├── src/
│   ├── ingest.py             # read, clean, dedupe, load into documents
│   ├── chunking.py           # chunk_text
│   ├── embed_chunks.py       # chunk, embed, load into chunks
│   ├── retrieve.py           # vector search with optional topic filter
│   └── evaluate.py           # hit rate at top k (document-level and strict)
├── tests/test_chunking.py
└── eval/questions.json       # questions, expected sources, answer phrases
```
 
## Running it
 
```bash
cp .env.example .env                 # compose reads this file
docker compose up -d                 # start Postgres + pgvector
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
 
python -m src.ingest                 # load documents
python -m src.embed_chunks           # chunk + embed
python -m src.evaluate               # retrieval hit rates
python -m pytest -v                  # unit tests
```
 
The Python scripts read `POSTGRES_*` from the environment and default to the password `postgres`. If you set a different password in `.env`, export it too: `set -a; source .env; set +a`.
 
<!-- TODO: embed_chunks.py currently has `from chunking import chunk_text`; change it to `from src.chunking import chunk_text` so `python -m src.embed_chunks` works, then delete this comment. -->
 
## Data
 
The documents are not committed to this repository (`data/` is git-ignored). The corpus is organized by topic folder, and the folder name becomes the document's `topic` column.
 
| Topic | Documents | Chunks | Contents |
|---|---|---|---|
| guides | 10 | 2,153 | Data engineering guides and ebooks |
| interviews | 12 | 771 | Interview Q&A material, including a practice exam |
| papers | 4 | 478 | Kafka paper, Delta Lake paper (VLDB 2020), Lakehouse paper (CIDR 2021), and a Lakehouse implementation whitepaper |
| slides | 2 | 932 | Google Cloud course decks |
| **Total** | **28** | **4,334** | |
 
**Sources and licenses:** <!-- TODO: list each source with its URL and license. Most files came from github.com/Ahmeduddin3403/data-engineering-study-material, and the four papers were added separately. Confirm licenses before describing any file as redistributable. -->
 
## Design decisions
 
- **Upsert on `source_path`, keyed by content hash.** Unchanged files are not rewritten, which makes re-runs cheap and safe. The update condition also fires when the topic changes (`IS DISTINCT FROM`), so reorganizing folders self-corrects on the next run.
- **Duplicate detection by hash.** If the same content appears under a second path, the second copy is skipped and logged. The first path processed wins.
- **Topic from the folder name.** Files directly under `data/raw/` get `unknown`. Retrieval can exclude topics, and the evaluation excludes `interviews` so Q&A material does not compete with the documents.
- **Topic stored once, on `documents`.** Chunks reach it through a join, so there is one source of truth and no copy to keep in sync.
- **Chunks keyed by `(document, index, size, overlap)`.** Several chunking configurations can coexist in one table, so experiments do not overwrite each other.
- **Cosine distance** (`<=>`) for similarity, with a filter on the chunking configuration so each search uses one configuration.
 
## Evaluation
 
**Questions.** 12 hand-written questions in `eval/questions.json`, each with:
 
- `expected_sources`: the document(s) that contain the answer.
- `must_contain`: short phrases taken from the answering passage in the source PDF.
 
**Two metrics, both at top 3** (`interviews` excluded, chunk size 500, overlap 75):
 
- **Document-level hit:** at least one of the 3 retrieved chunks comes from an expected source.
- **Strict hit:** at least one retrieved chunk comes from an expected source *and* contains one of the question's answer phrases.
 
**How labels were made.** Phrases were chosen by reading the source PDF, before running retrieval, and `check_labels.py` confirms each expected source has at least one stored chunk containing a phrase. A phrase is changed only if it is demonstrably wrong (for example, a question with two parts and phrases for only one). It is never changed just because a question failed.
 
## Results
 
**Corpus:** 4,334 chunks at 500 characters with 75 overlap. Chunk length is min 91, average 499, max 500. Only 2 chunks are shorter than 100 characters.
 
**History.** The first baseline used 10 questions scored at the document level only: 8 of 10 (80%). Reviewing the misses showed one ambiguous question and one label chosen from a filename without reading the content, so the question set was rewritten and a stricter metric added.
 
**Current run** (12 questions, top 3, after the label audit below):
 
| Metric | First strict run (11 questions) | After label audit (12 questions) |
|---|---|---|
| Document-level hit rate | 11 / 11 = 100% | **12 / 12 = 100%** |
| Strict hit rate | 6 / 11 = 55% | **11 / 12 = 92%** |
 
The document-level number alone would suggest retrieval is perfect. It is not: the right document is easy to hit, because several documents overlap heavily on these topics, but the passage that answers the question is not always in the top 3.
 
**Label audit.** The first strict run missed 5 questions. I printed the full text of the top-3 chunks for each and judged whether a person would accept them as an answer.
 
| Question | Verdict | What changed |
|---|---|---|
| BI workload optimizations | Label too narrow | The top result was the paper's own BI passage (a vectorized execution engine for BI), which my phrases skipped. Added that phrase. |
| Kafka efficient delivery | Label too narrow | The retrieved chunks open the paper's efficiency section ("simple storage") and explain why Kafka outperformed other systems. Added the paper's own list of efficiency decisions (simple storage, stateless broker) next to `sendfile` and page cache. |
| Data lake problem Delta Lake fixes | Label too narrow | All three chunks describe the reliability problems of data lakes, using wording my phrases did not include. Added those phrases. |
| ML model tracking and access control | Two questions in one | Split into a tracking question and an access-control question, so each half is tested on its own. |
| Three properties of the new architecture | **Real retrieval miss** | General data-warehouse history outranked the abstract that names the three properties. Left unchanged. |
 
Four of five misses were labelling gaps on my side, not retrieval failures, and each change is justified by the retrieved text. The 92% includes those corrections, so the 55% first run is the number to quote when comparing against a blind baseline.
 
**The remaining miss.** The question asks for the properties of the architecture that "replaces the data warehouse", which is semantically closer to warehouse-history text than to the abstract that lists the properties.
 
<!-- TODO: set K = 10 temporarily for that question and record the rank of the first chunk containing "open direct"; then replace this note with "the answer appears at rank N". Revert K to 3 afterwards. -->
 
**Source concentration.** `Data engineering Guide.pdf` holds about 22% of the chunks (935 of 4,334). In the first 11-question run it filled 10 of the 33 top-3 slots (about 30%) and appeared for 5 of the 11 questions, more than its share of the corpus. In 2 of those slots it was not an expected source, so it displaced other documents. A retriever that always returned that guide would score 4 / 11 at the document level, which is a useful floor.
 
**How to read this.** With 12 questions, one question moves a score by about 8 points, so differences smaller than that are noise. The questions were written by hand for a corpus I know well, and four labels were corrected after seeing results, so this is a sanity check on retrieval and not a benchmark.
 
<!-- TODO: add the second configuration (for example 1000 / 150) once run, and record model.max_seq_length -->
 
## Findings
 
Problems found in the data and pipeline, and what was done about each.
 
| Finding | Cause | Action |
|---|---|---|
| Duplicate document in the table | Jupyter's hidden `.ipynb_checkpoints` folder sat inside `data/raw/` and was ingested | Skip hidden folders, keep notebooks in a separate folder, dedupe by content hash |
| Lines showing a trailing `+` | Not in the data. `psql` marks multi-line values with `+` in aligned output | Verified with unaligned output (`psql -A`); no cleaning rule needed |
| Cover page extracted one word per line | PDF layout puts each word in its own text block | Join hard-wrapped lines inside paragraphs, keep blank-line paragraph breaks |
| Words split by a hyphen at line ends | PDF line wrapping | Rejoin them. Side effect: genuine hyphens at a line break are lost (for example "first-class" became "firstclass"), so answer phrases avoid hyphens |
| A practice exam ranked in the top 3 for a Delta Lake question | The exam contains deliberately wrong answer options, which are topically similar to correct text | Added a topic filter so Q&A material can be excluded from search |
| One guide holds about 22% of all chunks and appears in many top-3 results | Chunk count follows document length, so long documents get more chances to match | Measured in the evaluation (10 of 33 result slots); see Results and the roadmap |
| Document-level hit rate overstated retrieval quality | A hit only required the right document, and several documents cover the same topics | Added a strict metric that requires an answer phrase in a retrieved chunk. 100% became 55% on the first strict run |
| Most strict misses were label problems, not retrieval problems | Phrases covered one passage, or one half of a two-part question | Audited the retrieved chunks, widened labels to the sources' own wording, split the two-part question, and recorded each change |
| Words split with stray spaces or soft hyphens (for example "reli - ability", "open­source") | Hyphenation and layout characters in the Dummies guide | Not handled by `clean()`. Answer phrases avoid words near these breaks; a cleaning rule is on the roadmap |
| A first evaluation label was chosen from a filename | The expected source did not address the question | Labels are now written from the source text and checked with `check_labels.py` |
| Generic questions retrieve overview text | Table-of-contents and introduction chunks mention the topic without answering | Noted; cleaner text and reranking are on the roadmap |
| Some top-3 results are three overlapping chunks from one passage | 75-character overlap between neighboring chunks | Noted; diversity-aware retrieval is on the roadmap |
| `Multiple definitions in dictionary ... /ToUnicode` warning from one paper | Malformed font-mapping table in that PDF | Checked the extracted text, which read cleanly, so the warning was ignored |
| `fontTools is required` message | `pypdf` needs `fonttools` for some CFF fonts | Added `fonttools` to requirements |
 
## Known limitations
 
- Answer generation is not implemented, so the pipeline stops at retrieval.
- The evaluation set is small (12 questions) and hand-written. A strict hit shows that a chunk contains an expected phrase, not that the chunk fully answers the question, and a phrase list can be too narrow for questions with several valid answers.
- Character-based chunking can cut words and sentences in the middle.
- Cover pages and tables of contents are embedded like real content and can match queries without answering them.
- Scanned (image-only) PDFs produce no text, and no OCR is attempted.
- Rows for files deleted from disk are not removed, and a document whose text shrinks can leave surplus old chunks behind.
- Only exact duplicates are detected. Near-duplicates, such as two versions of the same paper, are not.
 
## Roadmap
 
Roughly in order of value:
 
1. **Fix the remaining miss.** Find the rank of the abstract chunk, then try a smaller chunk size, a reranker, or rewriting the query before embedding.
2. **Answer generation.** Pass the retrieved chunks and the question to an LLM, and tell it to answer only from the context.
3. **Compare chunk configurations.** Add `--size` and `--overlap` options, run a second configuration (for example 1000 / 150), check the embedding model's maximum input length first, and compare both hit rates.
4. **Rank-based metric.** Add MRR (the position of the first strict hit) so changes can show up even when the hit rate stays the same.
5. **Word- or sentence-aware chunking.** Back up to the last space or sentence boundary so chunks do not start mid-word.
6. **Diversity in results.** Reduce near-duplicate neighbors in the top k (for example with maximal marginal relevance).
7. **Hybrid search.** Combine keyword search with vector search, and consider a reranker.
8. **Cleaner text.** Remove repeated headers and footers, tables of contents, and cover pages, and normalize soft hyphens and broken hyphenation like "reli - ability".
9. **Lifecycle handling.** Detect deleted files and shrunken documents, and remove stale rows and chunks.
10. **Performance and polish.** Add an HNSW index once the table grows, run the tests in CI, and orchestrate the steps with a scheduler such as Airflow with dbt for transformations.
 
## Learning log
 
- Environment: Docker, Postgres, pgvector, Python virtual environment, GitHub.
- Embeddings and nearest-neighbor search with pgvector.
- Ingestion with cleaning, hashing, and topic tagging.
- Chunking written from scratch, with tests written first.
- Retrieval with a topic filter, and an evaluation harness with two metrics.
- Evaluation hygiene: a metric that can only pass is not a metric. Label from the source, verify the label against stored chunks, and never edit a label just because a question failed. Report the strict number next to the lenient one.
- Debugging lessons: Jupyter and the virtual environment must use the same Python, `psql` display markers are not data, and silent bugs (wrong variable, `NULL` comparisons) are the ones worth testing for.
 
## Credits
 
<!-- TODO: credit the sources of the documents and any tutorials you used -->
 