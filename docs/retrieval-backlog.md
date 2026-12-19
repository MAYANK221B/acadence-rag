# Retrieval improvements after the baseline pipeline

Keep the existing 0.30 cosine cutoff, 10 candidates and up to 3 final chunks
while building the first complete question-to-answer flow. The following are
experiments, not new defaults.

## Evaluation cases

- "What is Acadence about?" and the typo "what si acadence about" returned
  nothing at 0.30. Without the cutoff, the reranker put the project goal
  (53:00001) first for both. Measure recall before reranking.
- "What is proposed system flow for Acadence?" retrieved the explanation
  (53:00004) and diagram (53:00003). Check that answers use both when useful.
- Include multipart questions requiring five or six passages, course codes,
  unrelated questions and restricted documents. Track answer completeness,
  citation accuracy, abstention, latency and token usage.

## Experiments

- Compare a relaxed or removed cosine cutoff with a calibrated reranker
  threshold. Reserve separate queries for testing. Evaluate learned threshold
  selection later.
- Combine BM25 and vector results with reciprocal rank fusion. Apply the
  same authorization rules to both searches and any neighboring chunks.
- Test query expansion, retrieval-specific embeddings and, later, domain
  fine-tuning. Re-embed the corpus when changing the embedding model.
- Try 20 candidates and dynamically select 0–10 passages within a 4,000-token
  context budget. Compare relevance, coverage of subquestions and redundancy.
  Preserve citations when removing duplicates or expanding adjacent passages
  from the same document version.
