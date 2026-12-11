from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from collections import Counter, OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterable, Optional, Sequence

import numpy as np
import spacy
from spacy.language import Language
from wordfreq import zipf_frequency

DEFAULT_MODEL_NAME = "BAAI/bge-m3"
DEFAULT_SPACY_MODEL = "en_core_web_sm"
DEFAULT_CACHE_PATH = os.getenv("TERM_MATCHER_CACHE", ".cache/term_matcher.sqlite")
GROUP_CACHE_VERSION = 1

KEEP_POS = frozenset({"NOUN", "PROPN", "ADJ"})
FILLER = frozenset(
    {"product", "company", "team", "design", "production", "feature", "deployment"}
)
ALT_SEPARATORS = frozenset(
    {",", "or", "/", "|", "(", ")", "e.g.", "e.g", "i.e.", "i.e"}
)
WEIGHT_SCHEMES: dict[str, tuple[str, ...]] = {
    "uniform": (),
    "idf": ("idf",),
    "keybert": ("keybert",),
    "idf+keybert": ("idf", "keybert"),
    "wordfreq": ("wordfreq",),
    "wordfreq+keybert": ("wordfreq", "keybert"),
}


@Language.component("merge_hyphens")
def _merge_hyphens(doc):
    """Merge 'two - tower' style token runs into one token before tagging."""
    spans, i, n = [], 0, len(doc)
    while i < n:
        j = i
        while (
            j + 2 < n
            and doc[j + 1].text == "-"
            and not doc[j].whitespace_
            and not doc[j + 1].whitespace_
        ):
            j += 2
        if j > i:
            spans.append(doc[i : j + 1])
        i = j + 1
    if spans:
        with doc.retokenize() as retokenizer:
            for span in spans:
                retokenizer.merge(span)
    return doc


@lru_cache(maxsize=1)
def _load_nlp():
    nlp = spacy.load(
        os.getenv("SPACY_MODEL", DEFAULT_SPACY_MODEL), disable=["parser", "ner"]
    )
    nlp.add_pipe("merge_hyphens", first=True)
    return nlp


@lru_cache(maxsize=200000)
def _wordfreq_weight(word: str) -> float:
    return max(8.0 - zipf_frequency(word, "en"), 0.5)


def _normalize_for_parse(text: str) -> str:
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def _is_word(token) -> bool:
    return (
        len(token.text) > 1
        and any(ch.isalpha() for ch in token.text)
        and not token.is_stop
        and token.text.lower() not in ALT_SEPARATORS
    )


def _keep(token) -> bool:
    return token.pos_ in KEEP_POS or token.tag_ == "VBG"


def _is_alternation(doc, left: int, right: int) -> bool:
    between = doc[left + 1 : right]
    return (
        len(between) > 0
        and all(t.text.lower() in ALT_SEPARATORS for t in between)
        and not any(t.text == ")" for t in between)
    )


def _groups_from_doc(doc, alternatives: bool) -> tuple[tuple[str, ...], ...]:
    """Lemma groups from a parsed doc. Words in one group are OR alternatives
    when `alternatives` is True; otherwise every word is its own group."""
    candidates = [t for t in doc if _is_word(t)]
    chosen = [t for t in candidates if _keep(t)] or candidates

    entries: list[tuple[int, str]] = []
    seen: set[str] = set()
    for token in chosen:
        if token.tag_ == "VBG":
            lemma = token.text.lower().strip()
        else:
            lemma = token.lemma_.lower().strip()
        if not lemma or lemma in FILLER or lemma in seen:
            continue
        seen.add(lemma)
        entries.append((token.i, lemma))

    groups: list[list[str]] = []
    for k, (index, lemma) in enumerate(entries):
        if alternatives and k > 0 and _is_alternation(doc, entries[k - 1][0], index):
            groups[-1].append(lemma)
        else:
            groups.append([lemma])
    return tuple(tuple(g) for g in groups)


def _hash_key(namespace: str, text: str) -> bytes:
    return hashlib.blake2b(
        f"{namespace}\x00{text}".encode("utf-8", "surrogatepass"), digest_size=16
    ).digest()


def _model_fingerprint(model: Any) -> str:
    name = getattr(getattr(model, "tokenizer", None), "name_or_path", None)
    name = name or type(model).__name__
    try:
        dtype = str(next(model.parameters()).dtype)
    except Exception:
        dtype = "unknown"
    return f"{name}|{dtype}|{getattr(model, 'max_seq_length', None)}"


class _DiskStore:
    def __init__(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=OFF")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS emb (k BLOB PRIMARY KEY, v BLOB NOT NULL) WITHOUT ROWID"
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS grp (k BLOB PRIMARY KEY, v TEXT NOT NULL) WITHOUT ROWID"
        )
        self._conn.commit()

    def get_many(self, table: str, keys: list[bytes]) -> dict[bytes, Any]:
        out: dict[bytes, Any] = {}
        for start in range(0, len(keys), 500):
            part = keys[start : start + 500]
            marks = ",".join("?" * len(part))
            for k, v in self._conn.execute(
                f"SELECT k, v FROM {table} WHERE k IN ({marks})", part
            ):
                out[k] = v
        return out

    def put_many(self, table: str, rows: list[tuple[bytes, Any]]) -> None:
        if not rows:
            return
        self._conn.executemany(
            f"INSERT OR REPLACE INTO {table} (k, v) VALUES (?, ?)", rows
        )
        self._conn.commit()


class _BoundedCache:
    def __init__(self, max_size: int) -> None:
        self._data: OrderedDict[Any, Any] = OrderedDict()
        self._max_size = max_size

    def get(self, key: Any) -> Any:
        value = self._data.get(key)
        if value is not None:
            self._data.move_to_end(key)
        return value

    def put(self, key: Any, value: Any) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self._max_size:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


@dataclass(frozen=True)
class MatchResult:
    """Explainable result returned by TermMatrixMatcher.match."""

    matched: bool
    score: float
    premise_coverage: float
    hypothesis_coverage: float
    term_alignments: list[dict[str, Any]]


@dataclass(frozen=True)
class _PreparedText:
    terms: list[str]
    vectors: np.ndarray
    weights: np.ndarray
    group_starts: np.ndarray
    group_ends: np.ndarray
    term_group: np.ndarray


def _empty_prepared() -> _PreparedText:
    return _PreparedText(
        [],
        np.empty((0, 0), dtype=np.float32),
        np.empty(0, dtype=np.float32),
        np.empty(0, dtype=int),
        np.empty(0, dtype=int),
        np.empty(0, dtype=int),
    )


class TermMatrixMatcher:
    """Gated, bidirectional term-embedding matcher for premise/hypothesis verification.

    Premise and hypothesis play different roles. The hypothesis (the requirement)
    has OR groups detected ("A, B, or C", "(e.g. A, B)", "A / B"); the premise
    (the candidate text) keeps every term as its own group unless
    `group_premise_alternatives` is True.

    Terms are spaCy lemmas (hyphenated compounds merged, nouns/proper nouns/
    adjectives/gerunds kept, stopwords and a small filler list dropped,
    duplicates removed). Terms are embedded with L2 normalization and weighted
    by the chosen scheme (default: negative word frequency x term-to-sentence
    cosine). Each group takes its strongest member's weight and weights are
    normalized to sum to 1. The pairwise cosine matrix is collapsed over OR
    groups, rescaled-gated at tau, and aggregated as the mean of premise and
    hypothesis coverage.

    Weighting schemes: uniform, idf, keybert, idf+keybert, wordfreq,
    wordfreq+keybert. The idf schemes need `fit_idf` to be called with a corpus
    of sentences first; unseen words default to an idf of 1.0.

    Embeddings and spaCy term groups are persisted in a SQLite file
    (`cache_path`, None disables) so repeated texts are never recomputed.
    """

    def __init__(
        self,
        model: Optional[Any] = None,
        *,
        tau: float = 0.60,
        threshold: float = 0.25,
        weighting: str = "wordfreq+keybert",
        group_premise_alternatives: bool = False,
        idf: Optional[dict[str, float]] = None,
        batch_size: int = 32,
        max_alignments: int = 20,
        embedding_cache_size: int = 50000,
        prepared_cache_size: int = 20000,
        match_cache_size: int = 200000,
        cache_path: Optional[str] = DEFAULT_CACHE_PATH,
        cache_namespace: Optional[str] = None,
        encode_chunk_size: int = 4096,
        premise_chunk_size: int = 1024,
        matrix_elements: int = 25_000_000,
    ) -> None:
        if not 0.60 <= tau <= 0.65:
            raise ValueError("tau must be between 0.60 and 0.65")
        if threshold < 0:
            raise ValueError("threshold must be non-negative")
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        if max_alignments < 0:
            raise ValueError("max_alignments must be non-negative")
        if weighting not in WEIGHT_SCHEMES:
            raise ValueError(f"weighting must be one of {sorted(WEIGHT_SCHEMES)}")

        if model is None:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(DEFAULT_MODEL_NAME)

        self.model = model
        self.tau = tau
        self.threshold = threshold
        self.weighting = weighting
        self.group_premise_alternatives = group_premise_alternatives
        self.idf: dict[str, float] = dict(idf) if idf else {}
        self.batch_size = batch_size
        self.max_alignments = max_alignments
        self.encode_chunk_size = max(1, encode_chunk_size)
        self.premise_chunk_size = max(1, premise_chunk_size)
        self.matrix_elements = max(1, matrix_elements)
        self._embedding_cache = _BoundedCache(embedding_cache_size)
        self._prepared_cache = _BoundedCache(prepared_cache_size)
        self._terms_cache = _BoundedCache(prepared_cache_size)
        self._match_cache = _BoundedCache(match_cache_size)
        self._nlp = _load_nlp()

        self._store = _DiskStore(cache_path) if cache_path else None
        self._embed_ns = cache_namespace or _model_fingerprint(model)
        meta = getattr(self._nlp, "meta", {})
        self._group_ns = "|".join(
            [
                "groups",
                str(GROUP_CACHE_VERSION),
                str(meta.get("name")),
                str(meta.get("version")),
                spacy.__version__,
                repr((sorted(KEEP_POS), sorted(FILLER), sorted(ALT_SEPARATORS))),
            ]
        )

    def fit_idf(self, sentences: Iterable[str]) -> dict[str, float]:
        """Build smoothed idf weights from a corpus of sentences and store them."""
        documents = []
        for sentence in dict.fromkeys(sentences):
            if not isinstance(sentence, str) or not sentence.strip():
                continue
            groups = self._extract_groups(sentence, False)
            documents.append({word for group in groups for word in group})
        document_frequency = Counter(word for doc in documents for word in doc)
        total = len(documents)
        self.idf = {
            word: math.log((total + 1) / (count + 1)) + 1.0
            for word, count in document_frequency.items()
        }
        self._prepared_cache.clear()
        self._match_cache.clear()
        return self.idf

    def embed_texts(self, texts: Iterable[str]) -> dict[str, np.ndarray]:
        """Embed texts in batches, returning L2-normalized vectors keyed by text."""
        requested = [t for t in texts if isinstance(t, str) and t.strip()]
        found: dict[str, np.ndarray] = {}
        missing: list[str] = []
        for text in dict.fromkeys(requested):
            cached = self._embedding_cache.get(text)
            if cached is None:
                missing.append(text)
            else:
                found[text] = cached

        if missing and self._store is not None:
            hashed = {_hash_key(self._embed_ns, t): t for t in missing}
            rows = self._store.get_many("emb", list(hashed))
            for key, blob in rows.items():
                text = hashed[key]
                vector = np.frombuffer(blob, dtype=np.float32)
                self._embedding_cache.put(text, vector)
                found[text] = vector
            missing = [t for t in missing if t not in found]

        if missing:
            missing.sort(key=len)
            for start in range(0, len(missing), self.encode_chunk_size):
                chunk = missing[start : start + self.encode_chunk_size]
                vectors = self.model.encode(
                    chunk,
                    batch_size=self.batch_size,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )
                vectors = np.asarray(vectors, dtype=np.float32)
                if vectors.ndim == 1:
                    vectors = vectors[None, :]
                if len(vectors) != len(chunk):
                    raise ValueError("Embedding model returned an unexpected number of vectors")
                rows_out: list[tuple[bytes, bytes]] = []
                for text, vector in zip(chunk, vectors):
                    norm = np.linalg.norm(vector)
                    if norm == 0:
                        raise ValueError("Embedding model returned a zero vector")
                    vector = (vector / norm).astype(np.float32)
                    self._embedding_cache.put(text, vector)
                    found[text] = vector
                    rows_out.append((_hash_key(self._embed_ns, text), vector.tobytes()))
                if self._store is not None:
                    self._store.put_many("emb", rows_out)

        return {text: found[text] for text in requested}

    def _group_key(self, key: tuple[str, bool]) -> bytes:
        return _hash_key(f"{self._group_ns}|{int(key[1])}", key[0])

    def _load_groups(
        self, keys: list[tuple[str, bool]]
    ) -> dict[tuple[str, bool], tuple[tuple[str, ...], ...]]:
        if self._store is None or not keys:
            return {}
        hashed = {self._group_key(k): k for k in keys}
        rows = self._store.get_many("grp", list(hashed))
        return {
            hashed[h]: tuple(tuple(g) for g in json.loads(v)) for h, v in rows.items()
        }

    def _save_groups(
        self, items: dict[tuple[str, bool], tuple[tuple[str, ...], ...]]
    ) -> None:
        if self._store is None or not items:
            return
        self._store.put_many(
            "grp", [(self._group_key(k), json.dumps(v)) for k, v in items.items()]
        )

    def _extract_groups(self, text: str, alternatives: bool) -> tuple[tuple[str, ...], ...]:
        if not isinstance(text, str) or not text.strip():
            return ()
        key = (text, alternatives)
        cached = self._terms_cache.get(key)
        if cached is None:
            cached = self._load_groups([key]).get(key)
            if cached is None:
                doc = self._nlp(_normalize_for_parse(text))
                cached = _groups_from_doc(doc, alternatives)
                self._save_groups({key: cached})
            self._terms_cache.put(key, cached)
        return cached

    def _weights(
        self,
        terms: Sequence[str],
        vectors: np.ndarray,
        sentence_vector: np.ndarray,
        group_starts: np.ndarray,
    ) -> np.ndarray:
        scheme = WEIGHT_SCHEMES[self.weighting]
        weights = np.ones(len(terms), dtype=np.float64)
        if "idf" in scheme:
            weights = weights * np.array([self.idf.get(t, 1.0) for t in terms])
        if "wordfreq" in scheme:
            weights = weights * np.array([_wordfreq_weight(t) for t in terms])
        if "keybert" in scheme:
            weights = weights * (np.maximum(vectors @ sentence_vector, 0.0) + 1e-6)
        grouped = np.maximum.reduceat(weights, group_starts)
        return (grouped / grouped.sum()).astype(np.float32)

    def _prepare(self, text: str, alternatives: bool) -> _PreparedText:
        key = (text, alternatives)
        cached = self._prepared_cache.get(key)
        if cached is not None:
            return cached

        groups = self._extract_groups(text, alternatives)
        if not groups:
            prepared = _empty_prepared()
            self._prepared_cache.put(key, prepared)
            return prepared

        terms = [word for group in groups for word in group]
        embedded = self.embed_texts(terms + [text])
        vectors = np.asarray([embedded[term] for term in terms], dtype=np.float32)
        sentence_vector = embedded[text]

        sizes = np.array([len(group) for group in groups], dtype=int)
        group_ends = np.cumsum(sizes)
        group_starts = group_ends - sizes
        term_group = np.repeat(np.arange(len(groups)), sizes)
        weights = self._weights(terms, vectors, sentence_vector, group_starts)
        prepared = _PreparedText(
            terms, vectors, weights, group_starts, group_ends, term_group
        )
        self._prepared_cache.put(key, prepared)
        return prepared

    def prepare_many(
        self, premises: Iterable[str], hypotheses: Iterable[str] = ()
    ) -> None:
        """Batch spaCy parsing and embedding for premise-role and hypothesis-role texts."""
        roles = (
            (premises, self.group_premise_alternatives),
            (hypotheses, True),
        )
        jobs: list[tuple[str, bool]] = []
        for texts, alternatives in roles:
            for text in dict.fromkeys(texts):
                if (
                    isinstance(text, str)
                    and text.strip()
                    and self._prepared_cache.get((text, alternatives)) is None
                ):
                    jobs.append((text, alternatives))
        jobs = list(dict.fromkeys(jobs))
        if not jobs:
            return

        job_groups: dict[tuple[str, bool], tuple[tuple[str, ...], ...]] = {}
        pending: list[tuple[str, bool]] = []
        for job in jobs:
            groups = self._terms_cache.get(job)
            if groups is None:
                pending.append(job)
            else:
                job_groups[job] = groups

        if pending:
            for job, groups in self._load_groups(pending).items():
                job_groups[job] = groups
                self._terms_cache.put(job, groups)
            pending = [job for job in pending if job not in job_groups]

        if pending:
            need = list(dict.fromkeys(t for t, _ in pending))
            docs = dict(
                zip(
                    need,
                    self._nlp.pipe([_normalize_for_parse(t) for t in need], batch_size=256),
                )
            )
            fresh: dict[tuple[str, bool], tuple[tuple[str, ...], ...]] = {}
            for text, alternatives in pending:
                groups = _groups_from_doc(docs[text], alternatives)
                job_groups[(text, alternatives)] = groups
                self._terms_cache.put((text, alternatives), groups)
                fresh[(text, alternatives)] = groups
            self._save_groups(fresh)

        strings: list[str] = []
        for text, alternatives in jobs:
            strings.extend(word for group in job_groups[(text, alternatives)] for word in group)
            strings.append(text)
        self.embed_texts(strings)

        for text, alternatives in jobs:
            self._prepare(text, alternatives)

    def score_matrix(
        self, premises: Iterable[str], hypotheses: Iterable[str]
    ) -> np.ndarray:
        """Return a (premises x hypotheses) score array equal to match().score, without alignments."""
        premises = list(premises)
        hypotheses = list(hypotheses)
        scores = np.zeros((len(premises), len(hypotheses)), dtype=np.float32)

        self.prepare_many([], hypotheses)
        hyps = [(i, self._prepare(h, True)) for i, h in enumerate(hypotheses)]
        hyps = [(i, h) for i, h in hyps if h.terms]
        if not hyps or not premises:
            return scores

        hyp_idx = np.array([i for i, _ in hyps])
        stacked = np.concatenate([h.vectors for _, h in hyps], axis=0)
        stacked_t = np.ascontiguousarray(stacked.T)
        term_offsets = np.cumsum([0] + [len(h.terms) for _, h in hyps[:-1]])
        group_starts = np.concatenate(
            [h.group_starts + off for (_, h), off in zip(hyps, term_offsets)]
        )
        hyp_weights = np.concatenate([h.weights for _, h in hyps])
        group_offsets = np.cumsum([0] + [len(h.group_starts) for _, h in hyps[:-1]])

        unique = list(dict.fromkeys(premises))
        position = {p: k for k, p in enumerate(unique)}
        unique_scores = np.zeros((len(unique), len(hypotheses)), dtype=np.float32)

        def flush(block: list[tuple[int, _PreparedText]]) -> None:
            idx = np.array([i for i, _ in block])
            pv = np.concatenate([p.vectors for _, p in block], axis=0)
            term_counts = [len(p.terms) for _, p in block]
            group_counts = [len(p.group_starts) for _, p in block]
            p_term_offsets = np.cumsum([0] + term_counts[:-1])
            p_group_starts = np.concatenate(
                [p.group_starts + off for (_, p), off in zip(block, p_term_offsets)]
            )
            p_weights = np.concatenate([p.weights for _, p in block])
            p_group_offsets = np.cumsum([0] + group_counts[:-1])

            sims = np.clip(pv @ stacked_t, -1.0, 1.0)
            gated = np.maximum((sims - self.tau) / (1.0 - self.tau), 0.0)
            grouped = np.maximum.reduceat(gated, group_starts, axis=1)
            grouped = np.maximum.reduceat(grouped, p_group_starts, axis=0)
            per_hyp_max = np.maximum.reduceat(grouped, group_offsets, axis=1)
            premise_cov = np.add.reduceat(
                per_hyp_max * p_weights[:, None], p_group_offsets, axis=0
            )
            hyp_max = np.maximum.reduceat(grouped, p_group_offsets, axis=0)
            hyp_cov = np.add.reduceat(hyp_max * hyp_weights, group_offsets, axis=1)
            unique_scores[np.ix_(idx, hyp_idx)] = (premise_cov + hyp_cov) / 2.0

        max_rows = max(1, self.matrix_elements // stacked.shape[0])
        for start in range(0, len(unique), self.premise_chunk_size):
            chunk = unique[start : start + self.premise_chunk_size]
            self.prepare_many(chunk)
            block: list[tuple[int, _PreparedText]] = []
            rows = 0
            for offset, premise in enumerate(chunk):
                p = self._prepare(premise, self.group_premise_alternatives)
                if not p.terms:
                    continue
                if block and rows + len(p.terms) > max_rows:
                    flush(block)
                    block, rows = [], 0
                block.append((start + offset, p))
                rows += len(p.terms)
            if block:
                flush(block)

        inverse = np.fromiter(
            (position[p] for p in premises), dtype=np.int64, count=len(premises)
        )
        return unique_scores[inverse]

    def match(self, premise: str, hypothesis: str) -> MatchResult:
        """Return the gated bidirectional score with top term alignments."""
        cache_key = (premise, hypothesis)
        cached = self._match_cache.get(cache_key)
        if cached is not None:
            return cached

        p = self._prepare(premise, self.group_premise_alternatives)
        h = self._prepare(hypothesis, True)
        if not p.terms or not h.terms:
            result = MatchResult(False, 0.0, 0.0, 0.0, [])
            self._match_cache.put(cache_key, result)
            return result

        matrix = np.clip(p.vectors @ h.vectors.T, -1.0, 1.0)
        gated = np.maximum((matrix - self.tau) / (1.0 - self.tau), 0.0)
        grouped = np.maximum.reduceat(
            np.maximum.reduceat(gated, p.group_starts, axis=0), h.group_starts, axis=1
        )

        premise_coverage = float(np.sum(np.max(grouped, axis=1) * p.weights))
        hypothesis_coverage = float(np.sum(np.max(grouped, axis=0) * h.weights))
        score = (premise_coverage + hypothesis_coverage) / 2.0

        alignments: list[dict[str, Any]] = []
        rows, cols = np.nonzero(gated)
        if rows.size and self.max_alignments:
            term_pw = p.weights[p.term_group]
            term_hw = h.weights[h.term_group]
            contribution = gated * (term_pw[:, None] + term_hw[None, :]) / 2.0
            order = np.argsort(-contribution[rows, cols])[: self.max_alignments]
            for k in order:
                r, c = int(rows[k]), int(cols[k])
                alignments.append(
                    {
                        "premise_term": p.terms[r],
                        "hypothesis_term": h.terms[c],
                        "similarity": float(matrix[r, c]),
                        "contribution": float(contribution[r, c]),
                    }
                )

        result = MatchResult(
            score >= self.threshold,
            float(score),
            premise_coverage,
            hypothesis_coverage,
            alignments,
        )
        self._match_cache.put(cache_key, result)
        return result