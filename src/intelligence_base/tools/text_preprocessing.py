# # Copyright (C) KonaAI - All Rights Reserved
# # Advanced Text Preprocessing Module
"""
This module provides advanced text preprocessing for ML pipelines."""
import html
import re
import unicodedata
from typing import Optional

import spacy
from intelligence_base.utils.status import Status


class AdvancedTextPreprocessor:
    """
    Text preprocessing for ML pipelines.

    Features:
    - Safe & deterministic behavior
    - spaCy + regex fallback
    - High performance (compiled regex)
    - Dask & sklearn compatible
    """

    def __init__(
        self,
        *,
        use_spacy: bool = True,
        remove_urls: bool = True,
        remove_emails: bool = True,
        remove_phone_numbers: bool = True,
        expand_contractions: bool = True,
        normalize_whitespace: bool = True,
        remove_accents: bool = False,
        preserve_case: bool = False,
        min_word_length: int = 3,
        max_word_length: int = 15,
        language_model: str = "en_core_web_sm",
        remove_custom_words: bool = True,
        custom_stopwords: Optional[set] = None,
    ) -> None:

        self.use_spacy = use_spacy
        self.remove_urls = remove_urls
        self.remove_emails = remove_emails
        self.remove_phone_numbers = remove_phone_numbers
        self.expand_contractions = expand_contractions
        self.normalize_whitespace = normalize_whitespace
        self.remove_accents = remove_accents
        self.preserve_case = preserve_case
        self.min_word_length = min_word_length
        self.max_word_length = max_word_length

        self.remove_custom_words = remove_custom_words

        default_custom_stopwords = {
            # pronouns
            "i",
            "me",
            "my",
            "mine",
            "myself",
            "you",
            "your",
            "yours",
            "yourself",
            "yourselves",
            "he",
            "him",
            "his",
            "himself",
            "she",
            "her",
            "hers",
            "herself",
            "it",
            "its",
            "itself",
            "we",
            "us",
            "our",
            "ours",
            "ourselves",
            "they",
            "them",
            "their",
            "theirs",
            "themselves",
            # question words
            "what",
            "which",
            "who",
            "whom",
            "whose",
            "why",
            "how",
            "when",
            "where",
            # common verbs helping words
            "am",
            "is",
            "are",
            "was",
            "were",
            "be",
            "been",
            "being",
            "do",
            "does",
            "did",
            "have",
            "has",
            "had",
            "will",
            "would",
            "shall",
            "should",
            "can",
            "could",
            "may",
            "might",
            "must",
            # extra fillers
            "please",
            "kindly",
            "hi",
            "hello",
            "thanks",
            "regards",
        }

        if custom_stopwords is not None:
            self.custom_stopwords = set(map(str.lower, custom_stopwords))
        else:
            self.custom_stopwords = default_custom_stopwords

        self.url_pattern = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
        self.email_pattern = re.compile(r"\b\S+@\S+\.\S+\b", re.IGNORECASE)
        self.phone_pattern = re.compile(
            r"(\+?\d{1,3}[-.\s]?)?" r"(\(?\d{3}\)?[-.\s]?)?" r"\d{3}[-.\s]?\d{4}"
        )
        self.whitespace_pattern = re.compile(r"\s+")

        # -------- Contractions -------- #
        self.contractions_map = {
            "don't": "do not",
            "can't": "cannot",
            "won't": "will not",
            "i'm": "i am",
            "it's": "it is",
            "he's": "he is",
            "she's": "she is",
            "they're": "they are",
            "we're": "we are",
            "you're": "you are",
            "isn't": "is not",
            "aren't": "are not",
            "wasn't": "was not",
            "weren't": "were not",
            "hasn't": "has not",
            "hadn't": "had not",
            "couldn't": "could not",
            "shouldn't": "should not",
            "wouldn't": "would not",
            "doesn't": "does not",
            "mustn't": "must not",
            "mightn't": "might not",
            "needn't": "need not",
        }

        self.contraction_pattern = re.compile(
            r"\b(" + "|".join(map(re.escape, self.contractions_map.keys())) + r")\b",
            flags=re.IGNORECASE,
        )

        self.nlp = None
        if self.use_spacy:
            try:
                self.nlp = spacy.load(language_model, disable=["parser", "ner"])
                Status.INFO("spaCy model loaded for text preprocessing")
            except Exception as e:
                Status.WARNING(f"spaCy unavailable, falling back to regex mode: {e}")
                self.nlp = None

    def preprocess(self, text: Optional[str]) -> str:
        """
        Clean and normalize a single text input.
        Guaranteed to never raise exceptions.
        """
        try:
            if not isinstance(text, str) or not text.strip():
                return ""

            # HTML unescape
            text = html.unescape(text)

            # Unicode normalization
            if self.remove_accents:
                text = unicodedata.normalize("NFD", text)
                text = "".join(c for c in text if unicodedata.category(c) != "Mn")
            else:
                text = unicodedata.normalize("NFKC", text)

            # Noise removal
            if self.remove_urls:
                text = self.url_pattern.sub(" ", text)

            # if self.remove_emails:
            #     text = self.email_pattern.sub(" ", text)

            if self.remove_phone_numbers:
                text = self.phone_pattern.sub(" ", text)

            # Contraction expansion
            if self.expand_contractions:
                text = self.contraction_pattern.sub(
                    lambda m: self.contractions_map[m.group(0).lower()],
                    text,
                )

            # Case normalization
            if not self.preserve_case:
                text = text.lower()

            # keep only words with minimum and maximum length
            text = " ".join(
                t
                for t in text.split()
                if self.min_word_length <= len(t) <= self.max_word_length
            )

            # keep only alphabetic or alphanumeric tokens
            text = " ".join(t for t in text.split() if t.isalpha() or t.isalnum())

            # NEW: remove custom stopwords (like i, am, you, how, when...)
            if self.remove_custom_words and self.custom_stopwords:
                text = " ".join(
                    t for t in text.split() if t not in self.custom_stopwords
                )

            # Tokenization
            if self.nlp:
                doc = self.nlp(text)
                tokens = [
                    t.lemma_.lower()
                    for t in doc
                    if not t.is_stop
                    and not t.is_punct
                    and t.lemma_.lower() not in self.custom_stopwords  # ✅ extra safe
                ]
                text = " ".join(tokens)
            else:
                tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9]*", text)
                tokens = [
                    t
                    for t in tokens
                    if len(t) >= self.min_word_length
                    and t.lower() not in self.custom_stopwords  # ✅ regex mode removal
                ]
                text = " ".join(tokens)

            # Whitespace normalization
            if self.normalize_whitespace:
                text = self.whitespace_pattern.sub(" ", text).strip()

            return text

        except Exception as e:
            Status.FAILED(f"Text preprocessing failed: {e}", traceback=True)
            return ""
