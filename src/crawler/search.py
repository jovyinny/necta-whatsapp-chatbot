"""School Meta data search."""

import re
from collections import defaultdict
from difflib import SequenceMatcher

from src.settings import SCHOOL_INDEX_NUMBER_PATTERN, is_private_centre

school_index_pattern = SCHOOL_INDEX_NUMBER_PATTERN
PLACE_BONUS = 10


def normalize(text: str) -> str:
    """Normalize text by removing punctuation and converting to lowercase."""
    return re.sub(r"[^\w\s]", "", text.lower().strip())


def tokenize(text: str) -> list[str]:
    """Tokenize text into words, handling common abbreviations."""
    # Common school abbreviations
    abbreviations = {
        "st": "saint",
        "sch": "school",
        "sec": "secondary",
    }

    tokens = normalize(text).split()
    expanded_tokens = []

    for token in tokens:
        expanded_tokens.append(token)
        if token in abbreviations:
            expanded_tokens.append(abbreviations[token])
        # Add partial tokens for better matching
        if len(token) > 3:
            for i in range(3, len(token)):
                expanded_tokens.append(token[:i])

    return expanded_tokens


def get_ngrams(text: str, n: int = 2) -> set[str]:
    """Generate n-grams from text for fuzzy matching."""
    if len(text) < n:
        return {text}
    return {text[i : i + n] for i in range(len(text) - n + 1)}


class CentreSearch:
    """Enhanced Center search with improved matching capabilities."""

    def __init__(self, data: dict) -> None:
        """Initialize."""
        self.data = data
        self.inverted_index = defaultdict(set)  # token -> set of centre codes
        self.ngram_index = defaultdict(set)  # ngram -> set of centre codes
        self.normalized_names = {}  # code -> normalized name
        self.original_names = {}  # code -> original name without index
        self._build_index()

    def _build_index(self) -> None:
        """Build inverted index and n-gram index for efficient searching."""
        for code, details in self.data.items():
            name = details["name"]
            norm_name = normalize(name)
            self.normalized_names[code] = norm_name

            # Store original name without school index pattern
            clean_name = re.sub(school_index_pattern, "", name).strip()
            self.original_names[code] = clean_name

            # Build token index
            tokens = tokenize(name)
            for token in tokens:
                self.inverted_index[token].add(code)

            # Build n-gram index for fuzzy matching
            for word in norm_name.split():
                if len(word) >= 2:
                    ngrams = get_ngrams(word, 2)
                    for ngram in ngrams:
                        self.ngram_index[ngram].add(code)

    def _get_candidates_by_tokens(self, query_tokens: list[str]) -> set[str]:
        """Get candidate codes based on token matching."""
        candidates = set()

        # Exact token matches
        for token in query_tokens:
            candidates.update(self.inverted_index.get(token, set()))

        # Partial token matches
        for token in query_tokens:
            for indexed_token in self.inverted_index:
                if token in indexed_token or indexed_token in token:
                    candidates.update(self.inverted_index[indexed_token])

        return candidates

    def _get_candidates_by_ngrams(self, query: str, threshold: float = 0.3) -> set[str]:
        """Get candidate codes based on n-gram similarity."""
        query_ngrams = get_ngrams(normalize(query), 2)
        if not query_ngrams:
            return set()

        candidates = set()
        ngram_scores = defaultdict(int)

        # Count n-gram matches for each code
        for ngram in query_ngrams:
            for code in self.ngram_index.get(ngram, set()):
                ngram_scores[code] += 1

        # Filter candidates by n-gram similarity threshold
        for code, score in ngram_scores.items():
            name_ngrams = get_ngrams(self.normalized_names[code], 2)
            if name_ngrams:
                similarity = score / len(name_ngrams.union(query_ngrams))
                if similarity >= threshold:
                    candidates.add(code)

        return candidates

    def _score_match(self, query: str, target: str) -> float:
        """Calculate match score using multiple criteria."""
        # Base similarity score
        base_score = SequenceMatcher(None, query, target).ratio()

        # Bonus for word-level matches
        query_words = set(query.split())
        target_words = set(target.split())

        if query_words and target_words:
            word_overlap = len(query_words.intersection(target_words)) / len(
                query_words.union(target_words),
            )
            # Weight word overlap more heavily
            combined_score = (base_score * 0.4) + (word_overlap * 0.6)
        else:
            combined_score = base_score

        # Bonus for prefix matches
        if target.startswith(query) or any(
            word.startswith(query) for word in target_words
        ):
            combined_score += 0.1

        # Bonus for exact word matches
        if query in target_words:
            combined_score += 0.2

        return min(combined_score * 100, 100)  # Cap at 100

    def search(
        self,
        query: str,
        min_score: float = 17.0,
        max_results: int = 3,
    ) -> list[dict]:
        """Find schools by code or by name.

        PSLE names repeat across the country, so every match is returned and a
        region or district in the query ranks the schools there first.
        """
        if not query.strip():
            return []

        code = re.sub(r"\s", "", query).upper()
        if code in self.data:
            return [self._result(code, 100.0)]

        norm_query = normalize(query)
        candidates = self._get_candidates_by_tokens(tokenize(query))
        candidates |= self._get_candidates_by_ngrams(norm_query)
        if not candidates:
            candidates = self._get_candidates_by_ngrams(norm_query, threshold=0.1)

        scores = {}  # Shared names are scored once.

        def name_score(text: str, name: str) -> float:
            if (text, name) not in scores:
                scores[text, name] = self._score_match(text, name)
            return scores[text, name]

        results = []
        for code in candidates:
            name = self.normalized_names[code]
            score = name_score(norm_query, name)
            school = self.data[code]
            place = normalize(
                f"{school.get('region') or ''} {school.get('district') or ''}"
            )
            words = norm_query.split()
            rest = " ".join(word for word in words if word not in place.split())
            if rest and rest != " ".join(words):
                score = max(score, min(name_score(rest, name) + PLACE_BONUS, 100))
            if score >= min_score:
                results.append(self._result(code, score))

        results.sort(
            key=lambda x: (
                -x["score"],
                x["name"],
                x.get("region", ""),
                x.get("district", ""),
                x["index"],
            )
        )
        return results[:max_results]

    def _result(self, code: str, score: float) -> dict:
        return {
            "index": code,
            "name": self.original_names[code],
            "score": round(score, 2),
            "is_private": is_private_centre(code),
            **{
                key: self.data[code][key]
                for key in ("region", "district")
                if self.data[code].get(key)
            },
        }
