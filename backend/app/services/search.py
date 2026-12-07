"""Keyword search over the library (PLAN 7.5).

An in-memory SQLite FTS5 index, rebuilt whenever the content workbook is reloaded. It is
a throwaway index, never the system of record. Words are stemmed (rule / rules / ruling)
and acronyms are expanded both ways using the Glossary and the Topics' synonyms, so
"IPPS" also finds "Inpatient Prospective Payment System" and the reverse.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import Iterable

log = logging.getLogger(__name__)
_WORD = re.compile(r"\w+", re.UNICODE)
# Column weights for bm25: title, synopsis, key points, what to do, publisher, topics
_WEIGHTS = (10.0, 4.0, 2.0, 1.0, 1.0, 3.0)


@dataclass
class Doc:
    doc_id: str
    title: str
    synopsis: str = ""
    key_points: str = ""
    what_to_do: str = ""
    publisher: str = ""
    topics: str = ""


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text or "")]


class SearchIndex:
    def __init__(self, docs: Iterable[Doc], synonym_groups: Iterable[Iterable[str]] = ()):
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.execute(
            "CREATE VIRTUAL TABLE docs USING fts5(doc_id UNINDEXED, title, synopsis, key_points, "
            "what_to_do, publisher, topics, tokenize='porter unicode61')")
        self._db.executemany(
            "INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(d.doc_id, d.title, d.synopsis, d.key_points, d.what_to_do, d.publisher, d.topics)
             for d in docs])
        # phrase (as a tuple of words) -> every phrase in its group
        self._syn: dict[tuple[str, ...], list[tuple[str, ...]]] = {}
        for group in synonym_groups:
            phrases = list(dict.fromkeys(tuple(words(p)) for p in group if words(p)))
            if len(phrases) < 2:
                continue
            for p in phrases:
                self._syn.setdefault(p, [])
                self._syn[p] = list(dict.fromkeys(self._syn[p] + phrases))
        self._max_phrase = max((len(p) for p in self._syn), default=1)

    def fts_query(self, text: str) -> str | None:
        """Every word (or known phrase) must match; synonyms count as a match."""
        toks = words(text)
        if not toks:
            return None
        clauses: list[str] = []
        i = 0
        while i < len(toks):
            for n in range(min(self._max_phrase, len(toks) - i), 0, -1):
                phrase = tuple(toks[i:i + n])
                if phrase in self._syn:
                    alts = " OR ".join(f'"{" ".join(p)}"' for p in self._syn[phrase])
                    clauses.append(f"({alts})")
                    i += n
                    break
            else:
                tok = toks[i]
                last = i == len(toks) - 1
                # the last word may be unfinished ("transpa" -> transparency)
                clauses.append(f'("{tok}" OR "{tok}"*)' if last and len(tok) >= 3 else f'"{tok}"')
                i += 1
        return " AND ".join(clauses)

    def search(self, text: str) -> dict[str, float]:
        """doc_id -> relevance (higher is better). Empty if nothing matches."""
        q = self.fts_query(text)
        if not q:
            return {}
        w = ", ".join(str(x) for x in _WEIGHTS)
        try:
            rows = self._db.execute(
                f"SELECT doc_id, bm25(docs, 0, {w}) FROM docs WHERE docs MATCH ?", (q,)).fetchall()
        except sqlite3.OperationalError as e:  # should not happen with quoted terms
            log.warning("search query %r failed: %s", q, e)
            return {}
        return {doc_id: -score for doc_id, score in rows}  # bm25 is negative; flip it
