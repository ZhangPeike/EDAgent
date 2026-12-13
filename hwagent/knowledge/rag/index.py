"""BM25 index. jieba when available, else a regex tokenizer (CJK chars + ascii)."""
from __future__ import annotations

import math
import re


def tokenize(s: str) -> list:
    try:
        import jieba

        toks = [t.strip().lower() for t in jieba.lcut(s) if t.strip() and not t.isspace()]
        if toks:
            return toks
    except Exception:
        pass
    return [m.group(0).lower() for m in re.finditer(r"[A-Za-z0-9_.]+|[一-鿿]", s)]


class BM25:
    def __init__(self, docs: list, k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        self.tokens = [tokenize(d) for d in docs]
        self.N = len(docs)
        self.avg = (sum(len(t) for t in self.tokens) / self.N) if self.N else 0.0
        self.df: dict = {}
        self.tf: list = []
        for toks in self.tokens:
            f: dict = {}
            for t in toks:
                f[t] = f.get(t, 0) + 1
            self.tf.append(f)
            for t in f:
                self.df[t] = self.df.get(t, 0) + 1

    def idf(self, t: str) -> float:
        df = self.df.get(t, 0)
        return math.log((self.N - df + 0.5) / (df + 0.5) + 1.0)

    def score(self, qtokens: list) -> list:
        scores = []
        for i, f in enumerate(self.tf):
            dl = len(self.tokens[i]) or 1
            s = 0.0
            for t in qtokens:
                if t not in f:
                    continue
                tf = f[t]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avg or 1))
                s += self.idf(t) * tf * (self.k1 + 1) / denom
            scores.append(s)
        return scores
