"""Okapi BM25 sparse retriever (k1=1.2, b=0.75) supporting Ukrainian and English text."""

from __future__ import annotations

import math
import re
from collections import Counter

from app.rag.chunker import DocumentChunk

_TOKEN_RE = re.compile(r"[a-zа-яіїєґ0-9_]+", re.IGNORECASE)

_RAG_STOPWORDS = frozenset({
    "та", "і", "й", "або", "чи", "на", "у", "в", "до", "від", "зі", "із", "за",
    "по", "про", "при", "для", "без", "під", "над", "між", "через", "як", "що",
    "це", "той", "така", "який", "яка", "яке", "які", "коли", "де", "хто", "чому",
    "навіщо", "скільки", "чиє", "буде", "є", "не", "ні",
    "the", "and", "or", "for", "with", "that", "this", "from", "are", "was",
    "were", "have", "has", "not", "but", "can", "how", "what", "when", "why",
    "which", "into", "of", "in", "on", "to", "is", "by", "as",
})


def tokenize_text(text: str) -> list[str]:
    """Lowercase and extract meaningful alphanumeric Unicode tokens."""
    return [
        tok.lower()
        for tok in _TOKEN_RE.findall(text)
        if len(tok) >= 2 and tok.lower() not in _RAG_STOPWORDS
    ]


class BM25Index:
    """In-memory Okapi BM25 inverted index over DocumentChunks."""

    def __init__(
        self,
        chunks: list[DocumentChunk],
        k1: float = 1.2,
        b: float = 0.75,
    ) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.doc_freqs: Counter[str] = Counter()
        self.chunk_tf: list[Counter[str]] = []
        self.chunk_lengths: list[int] = []

        for chunk in chunks:
            tokens = tokenize_text(f"{chunk.title} {chunk.text}")
            tf = Counter(tokens)
            self.chunk_tf.append(tf)
            self.chunk_lengths.append(len(tokens))
            for term in tf:
                self.doc_freqs[term] += 1

        self.num_docs = len(chunks)
        self.avg_dl = (
            sum(self.chunk_lengths) / self.num_docs if self.num_docs > 0 else 1.0
        )

    def _idf(self, term: str) -> float:
        df = self.doc_freqs.get(term, 0)
        if df == 0:
            return 0.0
        return math.log((self.num_docs - df + 0.5) / (df + 0.5) + 1.0)

    def score_all(self, query: str) -> list[tuple[int, float]]:
        """Score every chunk against query and return sorted (chunk_idx, score) pairs."""
        q_tokens = tokenize_text(query)
        if not q_tokens or self.num_docs == 0:
            return [(idx, 0.0) for idx in range(self.num_docs)]

        scores: list[tuple[int, float]] = []
        for idx in range(self.num_docs):
            tf = self.chunk_tf[idx]
            dl = self.chunk_lengths[idx]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
            total = 0.0
            for term in q_tokens:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                idf = self._idf(term)
                total += idf * ((freq * (self.k1 + 1.0)) / (freq + denom_norm))
            scores.append((idx, round(total, 6)))

        scores.sort(key=lambda item: (-item[1], item[0]))
        return scores
