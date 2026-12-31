"""BM25 with Lucene's IDF, which is always positive.

rank_bm25's Okapi IDF goes to zero or negative for terms found in half or more of the
chunks. With small uploads (often a handful of chunks) that breaks ranking.
"""
import math
import re
from collections import Counter

import numpy as np

_TOKEN = re.compile(r"\w+(?:[-.]\w+)*")
_STOPWORDS = frozenset(
    "a an and are as at be been but by can could did do does for from had has have how i if in "
    "into is it its me my of on or our should so than that the their them then there these they "
    "this to was we were what when where which who why will with would you your".split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase words. Codes such as "ERR-4012" are kept whole and also split into parts."""
    tokens: list[str] = []
    for match in _TOKEN.findall(text.lower()):
        parts = re.split(r"[-._]", match)
        if len(parts) > 1:
            tokens.append(match)
        for part in parts:
            if part and part not in _STOPWORDS:
                # Light plural folding: "refunds" matches "refund", "status" is left alone.
                if len(part) > 3 and part.endswith("s") and not part.endswith(("ss", "us", "is")):
                    part = part[:-1]
                tokens.append(part)
    return tokens


class BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        docs = [tokenize(t) for t in texts]
        self.size = len(docs)
        lengths = np.array([len(d) for d in docs], dtype=np.float32)
        average = float(lengths.mean()) if self.size else 0.0
        norm = k1 * (1 - b + b * lengths / (average or 1.0))
        postings: dict[str, tuple[list[int], list[int]]] = {}
        for i, doc in enumerate(docs):
            for term, count in Counter(doc).items():
                ids, counts = postings.setdefault(term, ([], []))
                ids.append(i)
                counts.append(count)
        self._postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for term, (ids, counts) in postings.items():
            idx, tf = np.array(ids), np.array(counts, dtype=np.float32)
            idf = math.log(1 + (self.size - len(ids) + 0.5) / (len(ids) + 0.5))
            self._postings[term] = (idx, idf * tf * (k1 + 1) / (tf + norm[idx]))

    def search(self, query: str, k: int) -> list[int]:
        """Indices of the best matches, best first. Chunks sharing no term are left out."""
        scores = np.zeros(self.size, dtype=np.float32)
        for term in set(tokenize(query)):
            if term in self._postings:
                idx, weights = self._postings[term]
                scores[idx] += weights
        order = np.argsort(-scores, kind="stable")[:k]
        return [int(i) for i in order if scores[i] > 0]
