"""Deterministic B-roll slot suggestion from an edited transcript."""

from __future__ import annotations

import hashlib
import math
import re
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.scene_map import SceneMap
from vf_core.transcript import fold_text

from .models import BrollKind, BrollSlotSuggestion, KenBurnsMotion

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_UPPER_ENTITY_RE = re.compile(r"\b[A-Z]{2,}\b")
DEFAULT_ANCHOR_LEAD_SEC = 0.5
MAX_ANCHOR_LEAD_SEC = 1.0
# Automatic source_slicer cap for Dark full-cover videos.
MAX_SLICES_PER_VIDEO = 4

_STOPWORDS = {
    "a",
    "à",
    "ao",
    "aos",
    "as",
    "às",
    "aquela",
    "aquele",
    "aquilo",
    "bem",
    "como",
    "com",
    "da",
    "das",
    "de",
    "depois",
    "do",
    "dos",
    "e",
    "é",
    "ela",
    "ele",
    "eles",
    "elas",
    "em",
    "então",
    "essa",
    "esse",
    "esta",
    "está",
    "este",
    "eu",
    "foi",
    "há",
    "isso",
    "isto",
    "já",
    "mais",
    "mas",
    "meu",
    "minha",
    "muito",
    "na",
    "não",
    "nas",
    "no",
    "nos",
    "nossa",
    "nosso",
    "o",
    "os",
    "ou",
    "para",
    "pela",
    "pelo",
    "pelos",
    "pelas",
    "por",
    "qual",
    "quando",
    "que",
    "quem",
    "se",
    "seu",
    "sua",
    "suas",
    "seus",
    "só",
    "sobre",
    "são",
    "também",
    "tem",
    "ter",
    "tipo",
    "um",
    "uma",
    "vai",
    "você",
    "about",
    "all",
    "an",
    "and",
    "any",
    "are",
    "at",
    "be",
    "but",
    "by",
    "can",
    "could",
    "for",
    "from",
    "had",
    "has",
    "have",
    "here",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "more",
    "most",
    "not",
    "of",
    "off",
    "on",
    "or",
    "our",
    "out",
    "over",
    "should",
    "some",
    "that",
    "the",
    "their",
    "them",
    "there",
    "they",
    "this",
    "to",
    "under",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
}

_VISUAL_TERMS = {
    "academia",
    "agua",
    "animal",
    "arvore",
    "aviao",
    "barco",
    "bicicleta",
    "cafe",
    "carro",
    "casa",
    "cachorro",
    "celular",
    "ceu",
    "chuva",
    "cidade",
    "comida",
    "computador",
    "corrida",
    "crianca",
    "dados",
    "dia",
    "dinheiro",
    "escritorio",
    "esporte",
    "estrada",
    "floresta",
    "fogo",
    "gato",
    "grafico",
    "janela",
    "livro",
    "loja",
    "luz",
    "mapa",
    "mar",
    "mercado",
    "mesa",
    "montanha",
    "musica",
    "neve",
    "noite",
    "oceano",
    "parque",
    "pessoa",
    "pessoas",
    "praia",
    "predio",
    "show",
    "tela",
    "trem",
    "treino",
    "viagem",
}


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(word.word for word in sentence.words)


def _content_terms(text: str) -> list[str]:
    terms: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        normalized = raw.casefold()
        if normalized in _STOPWORDS:
            continue
        if len(normalized) < 2 and not normalized.isdigit():
            continue
        if normalized not in terms:
            terms.append(normalized)
    return terms


def _score(
    sentence: EditedSentence,
) -> tuple[float, list[str], list[str]]:
    text = _sentence_text(sentence)
    terms = _content_terms(text)
    signals: list[str] = []
    score = 1.0
    if any(term.isdigit() for term in terms):
        score += 2.0
        signals.append("number")
    if _UPPER_ENTITY_RE.search(text):
        score += 1.0
        signals.append("entity")
    visual = [term for term in terms if _fold(term) in _VISUAL_FOLDED]
    if visual:
        score += 1.5 * min(len(visual), 2)
        signals.append("visual_term")
    if len(terms) >= 3:
        score += 1.0
        signals.append("rich_terms")
    if "?" in text or "!" in text:
        score += 1.0
        signals.append("emphasis")
    return score, terms, signals


@lru_cache(maxsize=8192)
def _fold_cached(text: str) -> str:
    return fold_text(text)


_fold = _fold_cached


_STOPWORDS_FOLDED = {_fold(term) for term in _STOPWORDS} | {
    "coisa",
    "gente",
    "pior",
    "propria",
    "fora",
    "entao",
    "porque",
    "agora",
    "assim",
    "quando",
    "onde",
    "sobre",
    "muito",
    "mais",
    "menos",
    "tudo",
    "nada",
    "tipo",
    "fala",
    "falava",
    "falando",
    "usando",
    "fazendo",
    "vamos",
    "pode",
    "quer",
    "sabe",
    "hoje",
    "sempre",
    "nunca",
    "depois",
    "antes",
    "ainda",
    "melhor",
    "dele",
    "dela",
    "deles",
    "delas",
    "tenta",
    "tentar",
    "pensar",
    "debater",
    "devolver",
    "colar",
    "proximo",
    "proxima",
    "nova",
    "novo",
    "gratis",
    "gratuito",
    "perder",
    "ganhar",
    "venceu",
    "anos",
    "vez",
    "parte",
    "forma",
    "jeito",
    "lado",
    "ponto",
    "estao",
    "vao",
    "tava",
    "usar",
    "usou",
    "fazer",
    "fez",
}
_VISUAL_FOLDED = {_fold(term) for term in _VISUAL_TERMS}


class _TranscriptIndex:
    """Per-call sentence interval index with score memoization."""

    def __init__(self, transcript: EditedTranscript) -> None:
        self.transcript = transcript
        indexed = sorted(
            enumerate(transcript.sentences),
            key=lambda item: (
                float(item[1].edited_start_sec),
                float(item[1].edited_end_sec),
                item[0],
            ),
        )
        self._positions = [position for position, _sentence in indexed]
        self.sentences_by_start: list[EditedSentence] = [
            sentence for _position, sentence in indexed
        ]
        self.starts: list[float] = [
            float(sentence.edited_start_sec)
            for sentence in self.sentences_by_start
        ]
        prefix_max_end: list[float] = []
        current_max = -math.inf
        for sentence in self.sentences_by_start:
            current_max = max(
                current_max,
                float(sentence.edited_end_sec),
            )
            prefix_max_end.append(current_max)
        self.prefix_max_end = prefix_max_end
        self._position_by_identity = {
            id(sentence): position
            for position, sentence in enumerate(transcript.sentences)
        }
        self.score_cache: dict[int, tuple[float, list[str], list[str]]] = {}

    def score(
        self,
        sentence: EditedSentence,
    ) -> tuple[float, list[str], list[str]]:
        position = self._position_by_identity.get(id(sentence))
        if position is None:
            return _score(sentence)
        cached = self.score_cache.get(position)
        if cached is None:
            cached = _score(sentence)
            self.score_cache[position] = cached
        return cached

    def sentences_intersecting(
        self,
        start: float,
        end: float,
    ) -> list[EditedSentence]:
        low = bisect_right(self.prefix_max_end, start)
        high = bisect_left(self.starts, end)
        if high <= low:
            return []
        matched: list[tuple[int, EditedSentence]] = []
        for index in range(low, high):
            sentence = self.sentences_by_start[index]
            if float(sentence.edited_end_sec) > start:
                matched.append((self._positions[index], sentence))
        if len(matched) > 1:
            matched.sort(key=lambda item: item[0])
        return [sentence for _position, sentence in matched]

    def intersecting(self, start: float, end: float) -> list[EditedSentence]:
        return self.sentences_intersecting(start, end)

    def sentence_at(self, at_sec: float) -> EditedSentence | None:
        low = bisect_right(self.prefix_max_end, at_sec)
        high = bisect_right(self.starts, at_sec)
        if high <= low:
            return None
        best_position: int | None = None
        best_sentence: EditedSentence | None = None
        for index in range(low, high):
            sentence = self.sentences_by_start[index]
            if float(sentence.edited_end_sec) <= at_sec:
                continue
            position = self._positions[index]
            if best_position is None or position < best_position:
                best_position = position
                best_sentence = sentence
        return best_sentence

    def containing(self, at_sec: float) -> list[EditedSentence]:
        low = bisect_right(self.prefix_max_end, at_sec)
        high = bisect_right(self.starts, at_sec)
        if high <= low:
            return []
        matched: list[tuple[int, EditedSentence]] = []
        for index in range(low, high):
            sentence = self.sentences_by_start[index]
            if float(sentence.edited_end_sec) > at_sec:
                matched.append((self._positions[index], sentence))
        if len(matched) > 1:
            matched.sort(key=lambda item: item[0])
        return [sentence for _position, sentence in matched]


def _clean_token(word: str) -> str:
    return word.strip(".,;:!?\"'()[]{}")


_TECH_ACRONYMS = {"ia", "ai", "api", "gpu", "llm", "sql", "svg", "cli"}


@lru_cache(maxsize=4096)
def _is_valid_anchor_word(word: str) -> bool:
    """True for alphabetic anchors (len >= 3) or known tech acronyms.

    Rejects punctuation/digit artefacts such as ".5", ".168" or "3,"
    (cleaned to pure digits) and one-letter tokens.
    """
    folded = _fold(_clean_token(word))
    if not folded:
        return False
    if folded in _TECH_ACRONYMS:
        return True
    if not any(character.isalpha() for character in folded):
        return False
    letters = sum(1 for character in folded if character.isalpha())
    return letters >= 3 and letters == len(folded)


def _pick_anchor_word(
    sentence: EditedSentence,
    *,
    window: tuple[float, float] | None = None,
) -> EditedWord | None:
    """Best visual/entity anchor word (never a stopword), or None.

    With ``window=(start, end)`` only words overlapping the window
    are considered, so the anchor always belongs to the slot's
    covered text.
    """
    best: EditedWord | None = None
    best_key: tuple[int, int, int, int] | None = None
    for index, word in enumerate(sentence.words):
        if window is not None and not (
            word.edited_start_sec < window[1] and word.edited_end_sec > window[0]
        ):
            continue
        cleaned = _clean_token(word.word)
        if not _is_valid_anchor_word(cleaned):
            continue
        folded = _fold(cleaned)
        if folded in _STOPWORDS_FOLDED:
            continue
        visual = 1 if folded in _VISUAL_FOLDED else 0
        entity = (
            1
            if (index > 0 and word.word[:1].isupper()) or _UPPER_ENTITY_RE.fullmatch(cleaned)
            else 0
        )
        key = (visual, entity, len(folded), index)
        if best_key is None or key > best_key:
            best_key = key
            best = word
    return best


def _covered_text(
    transcript: EditedTranscript,
    start: float,
    end: float,
    index: _TranscriptIndex | None = None,
) -> str:
    active = index if index is not None else _TranscriptIndex(transcript)
    words: list[str] = []
    for sentence in active.intersecting(start, end):
        for word in sentence.words:
            if word.edited_start_sec < end and word.edited_end_sec > start:
                words.append(word.word)
    return " ".join(words)


def _anchor_fields(
    transcript: EditedTranscript,
    sentence: EditedSentence,
    start: float,
    end: float,
    index: _TranscriptIndex | None = None,
) -> tuple[str, float, str]:
    active = index if index is not None else _TranscriptIndex(transcript)
    overlapping = active.intersecting(start, end)
    covered_words: list[str] = []
    for item in overlapping:
        for word in item.words:
            if word.edited_start_sec < end and word.edited_end_sec > start:
                covered_words.append(word.word)
    covered = " ".join(covered_words)
    anchor = _pick_anchor_word(sentence, window=(start, end))
    if anchor is not None:
        return (
            anchor.word,
            min(max(float(anchor.edited_start_sec), start), end),
            covered,
        )
    # No content word inside the window: fall back to the first
    # valid token of the covered text itself (never a word from
    # outside [start, end]).
    for sentence_item in overlapping:
        for word in sentence_item.words:
            if not (word.edited_start_sec < end and word.edited_end_sec > start):
                continue
            if _is_valid_anchor_word(_clean_token(word.word)):
                return (
                    word.word,
                    min(max(float(word.edited_start_sec), start), end),
                    covered,
                )
    return "", (start + end) / 2.0, covered


_PT_EN_TERMS: dict[str, str] = {
    "academia": "gym",
    "agua": "water",
    "animal": "animal",
    "arvore": "tree",
    "aviao": "airplane",
    "barco": "boat",
    "bicicleta": "bicycle",
    "cafe": "coffee",
    "carro": "car",
    "carros": "cars",
    "casa": "house",
    "cachorro": "dog",
    "celular": "smartphone",
    "ceu": "sky",
    "chuva": "rain",
    "cidade": "city",
    "codigo": "code",
    "comida": "food",
    "computador": "computer",
    "corrida": "running",
    "crianca": "child",
    "dados": "data",
    "dia": "person working desk morning laptop",
    "manha": "person working desk morning laptop",
    "dinheiro": "money",
    "drone": "drone",
    "equipe": "team",
    "escritorio": "office",
    "esporte": "sport",
    "estrada": "road",
    "floresta": "forest",
    "fogo": "fire",
    "gato": "cat",
    "grafico": "chart",
    "inteligencia": "intelligence",
    "internet": "data center server room technology",
    "janela": "window",
    "livro": "book",
    "loja": "store",
    "luz": "light",
    "mapa": "map",
    "mar": "sea",
    "mercado": "digital business analytics laptop",
    "mesa": "desk",
    "montanha": "mountain",
    "musica": "music",
    "neve": "snow",
    "notebook": "laptop",
    "noite": "night",
    "oceano": "ocean",
    "parque": "park",
    "pessoa": "person",
    "pessoas": "people",
    "praia": "beach",
    "predio": "building",
    "programacao": "programming",
    "robo": "robot",
    "satelite": "satellite",
    "servidor": "server",
    "servidores": "servers",
    "show": "concert",
    "software": "software",
    "tela": "screen",
    "tecnologia": "technology",
    "trem": "train",
    "treino": "training",
    "viagem": "travel",
    "empresa": "company office building",
    "negocio": "business meeting office",
    "trabalho": "person working office laptop",
    "familia": "family home smiling",
    "escola": "school classroom students",
    "universidade": "university campus students",
    "hospital": "hospital medical team",
    "medico": "doctor medical consultation",
    "video": "video camera filming",
    "foto": "photography camera lens",
    "festa": "party celebration people",
    "restaurante": "restaurant table",
    "reserva": "restaurant table",
    "rua": "city street traffic",
    "transito": "traffic city street",
    "onibus": "bus city transport",
    "metro": "subway train station",
    "jornal": "newspaper reading news",
    "noticia": "news studio presenter",
    "livros": "books stack reading",
    "criancas": "children playing park",
    "praca": "city square people",
    "ferramenta": "developer typing laptop code",
    "ferramentas": "developer typing laptop code",
    "integracao": "software workflow",
    "integracoes": "software workflow",
    "agente": "artificial intelligence assistant",
    "agentes": "artificial intelligence assistant",
    "telefone": "phone call smartphone",
    "telefonica": "phone call smartphone",
    "ligacao": "phone call smartphone",
    "email": "email inbox laptop",
    "pagamento": "online payment shopping",
    "pagamentos": "online payment shopping",
    "compras": "online payment shopping",
    "compra": "online payment shopping",
    "reuniao": "business meeting office",
    "reunioes": "business meeting office",
    "senha": "cybersecurity password laptop",
    "aplicativo": "smartphone apps",
    "aplicativos": "smartphone apps",
    "apps": "smartphone apps",
    "estrategia": "business strategy",
    "controle": "dashboard screen",
    "cliques": "computer mouse clicking",
    "clique": "computer mouse clicking",
    "site": "website browser laptop",
    "entrega": "delivery box",
    "entregas": "delivery box",
    "cliente": "customer service",
    "clientes": "customer service",
    "navegador": "web browser laptop",
    "google": "search engine laptop screen",
    "gemini": "artificial intelligence assistant screen",
    "openai": "artificial intelligence research lab",
    "anthropic": "artificial intelligence research lab",
    "amazon": "online shopping delivery boxes",
    "meta": "social media smartphone",
    "projeto": "project planning",
    "linha": "line",
    "reta": "straight line",
    "modelagem": "computer monitor interface workspace",
    "3d": "computer monitor interface workspace",
    "preco": "price tag",
    "edicao": "video editing timeline",
    "conteudo": "content creation studio",
}

_CONCEPT_QUERIES: tuple[tuple[str, str], ...] = (
    ("corrida de ia", "artificial intelligence chip technology"),
    ("modelagem 3d", "computer monitor interface workspace"),
    ("centro de dados", "data center server room"),
    ("sala de servidores", "data center server room"),
    ("data center", "data center server room"),
    ("inteligencia artificial", "artificial intelligence technology"),
    ("chip", "microchip processor technology"),
    ("processador", "microchip processor technology"),
    ("robo", "robot artificial intelligence"),
    ("em casa", "home interior living room"),
    ("equipe", "office laptop team"),
    ("escritorio", "office laptop team"),
    ("notebook", "person using laptop office"),
    ("trabalhando", "office laptop team"),
    ("praia", "beach ocean waves"),
    ("montanha", "mountain landscape nature"),
    ("floresta", "forest nature trees"),
    ("cidade", "city skyline streets"),
    ("carro", "car driving road"),
    ("viagem", "travel landscape journey"),
)

_BLOCKED_QUERIES = frozenset(
    {
        "b-roll footage",
        "day footage",
        "house footage",
        "running footage",
        "stock footage",
        "technology innovation",
        "abstract background",
    }
)
_FALLBACK_QUERIES = (
    "person working modern desk laptop",
    "hands typing keyboard monitor",
    "minimalist workspace computer screen",
    "office desk notebook coffee laptop",
    "smartphone screen hands desk",
    "team collaboration meeting office",
    "server rack data center lights",
    "city skyline traffic evening",
    "coffee cup notebook desk",
    "warehouse boxes delivery worker",
    "developer coding dual monitor",
    "camera lens studio setup",
)


def _fallback_query(window_index: int) -> str:
    return _FALLBACK_QUERIES[int(window_index) % len(_FALLBACK_QUERIES)]


_GENERIC_BANNED_QUERIES = frozenset(
    {
        "person",
        "people",
        "man",
        "woman",
        "human",
        "thing",
        "tech",
        "technology",
        "ai",
        "data",
        "work",
        "business",
        "money",
        "world",
        "time",
        "life",
        "video",
        "image",
        "system",
        "pessoa",
        "pessoas",
        "tecnologia",
        "trabalho",
        "dinheiro",
        "mundo",
        "tempo",
    }
)

_GENERIC_BANNED_FOLDED = frozenset(_fold(term) for term in _GENERIC_BANNED_QUERIES)
_ABSTRACT_SINGLE_NOUNS = frozenset(
    {
        "market",
        "internet",
        "software",
        "system",
        "ai",
        "cloud",
        "network",
        "economy",
        "screen",
        "day",
        "data",
        "digital",
    }
)

_SCENE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("pensa", "pensar", "thinking"), "person thinking workspace"),
    (("ferramenta", "ferramentas"), "developer typing laptop code"),
    (("modelagem", "3d"), "computer monitor interface workspace"),
    (("integracao", "integracoes"), "software workflow"),
    (("agente", "agentes"), "artificial intelligence assistant"),
    (("telefone", "telefonica", "ligacao"), "phone call smartphone"),
    (("email",), "email inbox laptop"),
    (("pagamento", "compras", "compra"), "online payment shopping"),
    (("reuniao", "reunioes"), "business meeting office"),
    (("senha",), "cybersecurity password laptop"),
    (("aplicativo", "aplicativos", "apps"), "smartphone apps"),
    (("restaurante", "reserva"), "restaurant table"),
    (("estrategia",), "business strategy"),
    (("controle",), "dashboard screen"),
    (("cliques", "clique"), "computer mouse clicking"),
    (("site",), "website browser laptop"),
    (("entrega", "entregas"), "delivery box"),
    (("cliente", "clientes"), "customer service"),
    (("navegador",), "web browser laptop"),
    (("google",), "search engine laptop screen"),
    (("gemini",), "artificial intelligence assistant screen"),
    (("openai", "anthropic"), "artificial intelligence research lab"),
    (("amazon",), "online shopping delivery boxes"),
    (("meta",), "social media smartphone"),
    (
        ("codigo", "code", "terminal", "programacao", "programming", "python", "script", "console"),
        "programmer coding dark monitor",
    ),
    (
        ("aviao", "airplane", "plane", "voo", "flight"),
        "commercial airplane takeoff runway",
    ),
    (
        ("carteira", "wallet", "dinheiro", "money", "financ", "conta", "coins", "moedas"),
        "empty wallet coins wooden table",
    ),
    (
        ("seguranca", "cybersecurity", "risco", "security", "hack"),
        "cybersecurity server room rack",
    ),
    (
        ("robo", "robot", "inteligencia artificial", "artificial intelligence"),
        "robotic arm laboratory closeup",
    ),
    (
        ("dados", "data center", "servidor", "server"),
        "data center server room",
    ),
    (
        ("person", "people", "pessoa", "pessoas", "human", "humanos"),
        "portrait person natural light",
    ),
    (
        ("woman", "mulher"),
        "woman smiling portrait sunlight",
    ),
    (
        ("man", "homem"),
        "man working laptop office",
    ),
    (
        ("casa", "home", "sala", "quarto"),
        "home interior living room",
    ),
    (
        ("cidade", "city"),
        "city skyline streets aerial",
    ),
    (
        ("praia", "beach"),
        "beach ocean waves sunset",
    ),
    (
        ("montanha", "mountain"),
        "mountain landscape nature trail",
    ),
    (
        ("carro", "car"),
        "car driving road trip",
    ),
    (
        ("trabalho", "work", "escritorio", "office"),
        "person working laptop office",
    ),
    (
        ("tecnologia", "technology", "tech", "sistema", "system"),
        "technology circuit board macro",
    ),
)


_EN_VISUAL_WHITELIST = frozenset(
    {
        "daily",
        "life",
        "scene",
        "closeup",
        "view",
        "aerial",
        "airplane",
        "animal",
        "apps",
        "artificial",
        "assistant",
        "beach",
        "bicycle",
        "boat",
        "book",
        "box",
        "browser",
        "building",
        "business",
        "car",
        "center",
        "chart",
        "city",
        "clicking",
        "cloud",
        "code",
        "computer",
        "customer",
        "dashboard",
        "data",
        "delivery",
        "email",
        "engine",
        "forest",
        "gym",
        "inbox",
        "intelligence",
        "internet",
        "lab",
        "laptop",
        "meeting",
        "mouse",
        "office",
        "online",
        "password",
        "payment",
        "phone",
        "restaurant",
        "screen",
        "search",
        "server",
        "shopping",
        "smartphone",
        "social",
        "software",
        "table",
        "team",
        "tool",
        "website",
        "workflow",
    }
    | {
        token
        for value in (
            *_PT_EN_TERMS.values(),
            *_FALLBACK_QUERIES,
            *(value for _phrase, value in _CONCEPT_QUERIES),
            *(scene for _keys, scene in _SCENE_RULES),
        )
        for token in _TOKEN_RE.findall(_fold(value))
    }
)


def _is_allowed_untranslated_token(folded: str) -> bool:
    if folded in _TECH_ACRONYMS:
        return True
    return folded.isascii() and folded in _EN_VISUAL_WHITELIST


@lru_cache(maxsize=4096)
def _query_is_clean_english(query: str) -> bool:
    tokens = _TOKEN_RE.findall(_fold(query))
    if not tokens:
        return False
    for token in tokens:
        if token.isdigit():
            continue
        if token in _TECH_ACRONYMS:
            continue
        if token.isascii() and token in _EN_VISUAL_WHITELIST:
            continue
        return False
    return True


@lru_cache(maxsize=4096)
def _scene_for_folded(folded_text: str) -> str | None:
    """Concrete 2-4 word EN scene for folded text, by keyword."""
    padded = f" {_fold(folded_text)} "
    for keys, scene in _SCENE_RULES:
        for key in keys:
            if f" {key} " in padded:
                return scene
    return None


def _ensure_concrete_queries(
    queries: list[str],
    folded_text: str,
    *,
    window_index: int = 0,
) -> list[str]:
    """Guarantee >= 2 concrete words and zero banned single terms."""
    out: list[str] = []
    for query in queries:
        if query in out:
            continue
        folded = _fold(query)
        words = query.split()
        if folded in _GENERIC_BANNED_FOLDED:
            scene = _scene_for_folded(folded_text) or _scene_for_folded(folded)
            if scene and scene not in out:
                out.append(scene)
            continue
        if len(words) < 2:
            scene = _scene_for_folded(folded) or _scene_for_folded(folded_text)
            if folded in _ABSTRACT_SINGLE_NOUNS:
                expanded = scene or ""
            else:
                expanded = scene or f"{query} closeup view"
            if expanded and expanded not in out:
                out.append(expanded)
            continue
        out.append(query)
    if not out:
        scene = _scene_for_folded(folded_text)
        out.append(scene or _fallback_query(window_index))
    return out[:3]


def _looks_like_english_visual(tokens: list[str]) -> bool:
    if len(tokens) < 2:
        return False
    if any(
        not token.isascii() or not token.isalpha()
        for token in tokens
    ):
        return False
    return not any(
        token in _STOPWORDS_FOLDED
        or token in _PT_EN_TERMS
        or token in _GENERIC_BANNED_FOLDED
        for token in tokens
    )


def sanitize_search_query_en(
    query: str,
    *,
    fallback_index: int = 0,
) -> str:
    """Return a concrete English visual query safe for provider APIs."""
    raw = " ".join(str(query or "").strip().split())
    folded = _fold(raw)
    tokens = _TOKEN_RE.findall(folded)
    if not tokens:
        return _fallback_query(fallback_index)
    if _query_is_clean_english(raw) and len(raw.split()) >= 2:
        concrete = _ensure_concrete_queries(
            [raw],
            folded,
            window_index=fallback_index,
        )
        for candidate in concrete:
            if (
                _query_is_clean_english(candidate)
                and len(candidate.split()) >= 2
            ):
                return candidate
    if (
        len(tokens) == 1
        and tokens[0].isascii()
        and tokens[0].isalpha()
        and tokens[0] not in _STOPWORDS_FOLDED
        and tokens[0] not in _PT_EN_TERMS
        and tokens[0] not in _GENERIC_BANNED_FOLDED
    ):
        return raw
    scene = _scene_for_folded(folded)
    if scene is not None and _query_is_clean_english(scene):
        return scene
    if _looks_like_english_visual(tokens):
        return raw
    translated: list[str] = []
    for token in tokens:
        if token in _GENERIC_BANNED_FOLDED:
            continue
        if token in _PT_EN_TERMS:
            for word in _PT_EN_TERMS[token].split():
                if word not in translated:
                    translated.append(word)
        elif _is_allowed_untranslated_token(token):
            translated.append(token)
    candidates: list[str] = []
    if translated:
        candidates.append(" ".join(translated[:5]))
    concrete = _ensure_concrete_queries(
        candidates,
        folded,
        window_index=fallback_index,
    )
    for candidate in concrete:
        if (
            _query_is_clean_english(candidate)
            and len(candidate.split()) >= 2
        ):
            return candidate
    return _fallback_query(fallback_index)


def _queries(
    terms: list[str],
    text: str,
    anchor_word: str = "",
    covered_text: str = "",
    *,
    window_index: int = 0,
) -> list[str]:
    """Derive 1-3 short English visual-noun queries (never generics)."""
    queries: list[str] = []
    folded_text = _fold(f"{text} {covered_text}")
    for phrase, english in _CONCEPT_QUERIES:
        if phrase in folded_text and english not in queries:
            queries.append(english)
    nouns: list[str] = []

    def _add_noun(raw: str, *, allow_untranslated: bool = False) -> None:
        folded = _fold(_clean_token(raw))
        if not folded or folded in _STOPWORDS_FOLDED:
            return
        english = _PT_EN_TERMS.get(folded)
        if english:
            noun = english
        elif allow_untranslated and _is_allowed_untranslated_token(folded):
            noun = folded
        else:
            noun = ""
        if noun and noun not in nouns:
            nouns.append(noun)

    covered_terms = _content_terms(covered_text)
    if anchor_word:
        _add_noun(anchor_word)
    for term in covered_terms:
        _add_noun(term)
    for term in terms:
        _add_noun(term)
    if len(nouns) < 2:
        # No EN dictionary coverage for these terms: fall back to the
        # original nominal terms so the slot still gets a real query.
        if anchor_word:
            _add_noun(anchor_word, allow_untranslated=True)
        for term in covered_terms:
            _add_noun(term, allow_untranslated=True)
        for term in terms:
            _add_noun(term, allow_untranslated=True)
    if len(nouns) >= 2:
        queries.append(f"{nouns[0]} {nouns[1]}")
    queries.extend(nouns)
    cleaned: list[str] = []
    for query in queries:
        if query.casefold() in _BLOCKED_QUERIES or query in cleaned:
            continue
        if not _query_is_clean_english(query):
            continue
        cleaned.append(query)
    if not cleaned:
        scene = _scene_for_folded(folded_text)
        if scene and _query_is_clean_english(scene):
            cleaned.append(scene)
        else:
            cleaned.append(_fallback_query(window_index))
    concrete = _ensure_concrete_queries(cleaned, folded_text, window_index=window_index)
    validated = [query for query in concrete if _query_is_clean_english(query)]
    return validated or [_fallback_query(window_index)]


def _interval_distance(
    first_start: float,
    first_end: float,
    second_start: float,
    second_end: float,
) -> float:
    if first_end <= second_start:
        return second_start - first_end
    if second_end <= first_start:
        return first_start - second_end
    return 0.0


_MOTIONS: tuple[KenBurnsMotion, ...] = (
    "zoom_in",
    "pan_left",
    "zoom_out",
    "pan_right",
)


def _clamp_start(
    wanted: float,
    *,
    half_start: float,
    half_end: float,
    slot_duration_sec: float,
) -> float:
    latest = half_end - slot_duration_sec
    if latest < half_start:
        return half_start
    return max(half_start, min(wanted, latest))


def _anchor_lead_for(
    anchor_word: str,
    anchor_word_sec: float,
    start_sec: float,
) -> float:
    if not anchor_word:
        return 0.0
    return round(
        min(
            MAX_ANCHOR_LEAD_SEC,
            max(0.0, float(anchor_word_sec) - float(start_sec)),
        ),
        3,
    )


def _make_slot(
    *,
    start: float,
    end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    text: str,
    terms: list[str],
    score: float,
    signals: list[str],
    anchor_word: str = "",
    anchor_word_sec: float = 0.0,
    covered_text: str = "",
    anchor_lead_sec: float | None = None,
    window_index: int = 0,
) -> BrollSlotSuggestion:
    if anchor_word:
        anchor_word_sec = min(max(anchor_word_sec, start), end)
        if anchor_lead_sec is None:
            anchor_lead_sec = _anchor_lead_for(anchor_word, anchor_word_sec, start)
    else:
        anchor_lead_sec = 0.0 if anchor_lead_sec is None else anchor_lead_sec
    anchor_lead_sec = round(
        min(MAX_ANCHOR_LEAD_SEC, max(0.0, float(anchor_lead_sec))),
        3,
    )
    return BrollSlotSuggestion(
        start_sec=start,
        end_sec=end,
        spoken_context=text,
        suggested_queries=_queries(
            terms,
            text,
            anchor_word,
            covered_text,
            window_index=window_index,
        ),
        recommended_kind=kind,
        suggested_motion=motion,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=anchor_word_sec,
        anchor_lead_sec=anchor_lead_sec,
        covered_text=covered_text,
    )


def _effective_slot_duration(
    start: float,
    anchor: EditedWord | None,
    *,
    slot_duration_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> float:
    """Sentence-arc duration clamped to the pacing bounds."""
    if not variable_pacing or anchor is None:
        return slot_duration_sec
    raw = anchor.edited_end_sec + 1.4 - start
    return max(
        float(min_slot_duration_sec),
        min(float(max_slot_duration_sec), raw),
    )


def _slot_min_duration(
    transcript: EditedTranscript,
    *,
    min_slot_duration_sec: float,
    half_end: float,
    allow_start: float,
) -> float:
    half_span = max(0.0, float(half_end) - float(allow_start))
    floor = min(2.0, float(transcript.edited_duration_sec))
    return min(max(float(min_slot_duration_sec), floor), half_span)


def _minimum_slot_floor(duration: float) -> float:
    return min(2.0, max(0.0, float(duration)))


def _resolve_anchor_window(
    transcript: EditedTranscript,
    sentence: EditedSentence | None,
    anchor: EditedWord | None,
    *,
    allow_start: float,
    half_end: float,
    start_hint: float,
    slot_duration_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    empty_anchor_sec: float | None = None,
    adjust_min_duration: bool = True,
    require_two_second_floor: bool = True,
    index: _TranscriptIndex | None = None,
) -> tuple[float, float, str, float, str] | None:
    """Resolve start/end/anchor fields shared by slot placement strategies."""
    sentence_floor = (
        float(sentence.edited_start_sec) if sentence is not None else allow_start
    )
    lower_bound = max(allow_start, sentence_floor)
    anchor_word = ""
    anchor_sec_value: float | None = None
    if anchor is not None:
        anchor_word = anchor.word
        anchor_sec_value = min(
            max(float(anchor.edited_start_sec), allow_start),
            half_end,
        )
        start = max(
            lower_bound,
            round(anchor_sec_value - pre_roll_sec, 3),
        )
    else:
        start = start_hint
    effective = _effective_slot_duration(
        start,
        anchor,
        slot_duration_sec=slot_duration_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    end = min(half_end, start + effective)
    if adjust_min_duration:
        min_dur = _slot_min_duration(
            transcript,
            min_slot_duration_sec=min_slot_duration_sec,
            half_end=half_end,
            allow_start=allow_start,
        )
        if end - start < min_dur:
            earliest = lower_bound
            if anchor_sec_value is not None:
                earliest = max(earliest, anchor_sec_value - MAX_ANCHOR_LEAD_SEC)
            start = max(earliest, float(half_end) - min_dur)
            end = min(float(half_end), max(end, start + min_dur))
    if end <= start:
        return None
    if (
        require_two_second_floor
        and float(transcript.edited_duration_sec) >= 2.0
        and end - start < 2.0 - 1e-9
    ):
        return None
    if anchor_word and anchor_sec_value is not None:
        covered = _covered_text(transcript, start, end, index=index)
    elif sentence is not None:
        anchor_word, anchor_sec_value, covered = _anchor_fields(
            transcript, sentence, start, end, index=index
        )
    else:
        anchor_word = ""
        if empty_anchor_sec is not None:
            anchor_sec_value = empty_anchor_sec
        else:
            anchor_sec_value = (start + end) / 2.0
        covered = ""
    final_anchor_sec = (
        float(anchor_sec_value) if anchor_sec_value is not None else start
    )
    return start, end, anchor_word, final_anchor_sec, covered


def _best_slot_in_half(
    transcript: EditedTranscript,
    *,
    half_start: float,
    half_end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    avoid_sentence_start: float | None = None,
    window_index: int = 0,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    best: tuple[float, EditedSentence, list[str], list[str]] | None = None
    fallback: tuple[float, EditedSentence, list[str], list[str]] | None = None
    for sentence in active.intersecting(allow_start, half_end):
        score, terms, signals = active.score(sentence)
        candidate_key = (score, -sentence.edited_start_sec)
        entry = (score, sentence, terms, signals)
        is_avoided = (
            avoid_sentence_start is not None
            and abs(float(sentence.edited_start_sec) - float(avoid_sentence_start)) < 0.01
        )
        target = fallback if is_avoided else best
        current = target
        if current is None or candidate_key > (
            current[0],
            -current[1].edited_start_sec,
        ):
            if is_avoided:
                fallback = entry
            else:
                best = entry
    if best is None:
        best = fallback
    if best is None:
        return None
    score, sentence, terms, signals = best
    anchor = _pick_anchor_word(sentence, window=(allow_start, half_end))
    lower_bound = max(allow_start, float(sentence.edited_start_sec))
    resolved = _resolve_anchor_window(
        transcript,
        sentence,
        anchor,
        allow_start=allow_start,
        half_end=half_end,
        start_hint=lower_bound,
        slot_duration_sec=slot_duration_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        index=active,
    )
    if resolved is None:
        return None
    start, end, anchor_word, anchor_sec_value, covered = resolved
    return _make_slot(
        start=start,
        end=end,
        kind=kind,
        motion=motion,
        text=_sentence_text(sentence),
        terms=terms,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=float(anchor_sec_value),
        covered_text=covered,
        window_index=window_index,
    )


def _anchor_slot(
    transcript: EditedTranscript,
    *,
    half_start: float,
    half_end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    window_index: int = 0,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    if half_end <= allow_start:
        return None
    center = (half_start + half_end) / 2.0
    sentence = active.sentence_at(center)
    anchor = _pick_anchor_word(sentence, window=(allow_start, half_end)) if sentence else None
    sentence_floor = float(sentence.edited_start_sec) if sentence is not None else allow_start
    lower_bound = max(allow_start, sentence_floor)
    start_hint = _clamp_start(
        max(center - slot_duration_sec / 2.0, lower_bound),
        half_start=lower_bound,
        half_end=half_end,
        slot_duration_sec=slot_duration_sec,
    )
    resolved = _resolve_anchor_window(
        transcript,
        sentence,
        anchor,
        allow_start=allow_start,
        half_end=half_end,
        start_hint=start_hint,
        slot_duration_sec=slot_duration_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        empty_anchor_sec=center,
        index=active,
    )
    if resolved is None:
        return None
    start, end, anchor_word, anchor_sec_value, covered = resolved
    text = _sentence_text(sentence) if sentence else ""
    terms = _content_terms(text)
    return _make_slot(
        start=start,
        end=end,
        kind=kind,
        motion=motion,
        text=text,
        terms=terms,
        score=0.5,
        signals=["density_anchor"],
        anchor_word=anchor_word,
        anchor_word_sec=float(anchor_sec_value),
        covered_text=covered,
        window_index=window_index,
    )


def _filter_min_slot_duration(
    slots: list[BrollSlotSuggestion],
    duration: float,
) -> list[BrollSlotSuggestion]:
    floor = _minimum_slot_floor(duration)
    if floor <= 0:
        return slots
    return [slot for slot in slots if slot.end_sec - slot.start_sec >= floor - 1e-9]


def _truncate_balanced(
    slots: list[BrollSlotSuggestion],
    max_slots: int,
) -> list[BrollSlotSuggestion]:
    if max_slots <= 0 or len(slots) <= max_slots:
        return slots
    videos = [s for s in slots if s.recommended_kind == "video"]
    images = [s for s in slots if s.recommended_kind == "image"]
    result: list[BrollSlotSuggestion] = []
    video_index = 0
    image_index = 0
    while len(result) < max_slots:
        prefer_video = len(result) % 2 == 0
        if prefer_video and video_index < len(videos):
            result.append(videos[video_index])
            video_index += 1
        elif image_index < len(images):
            result.append(images[image_index])
            image_index += 1
        elif video_index < len(videos):
            result.append(videos[video_index])
            video_index += 1
        else:
            break
    return sorted(result, key=lambda item: item.start_sec)


def _free_intervals(
    start: float,
    end: float,
    blocked: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Sub-intervals of ``[start, end]`` not covered by ``blocked``."""
    gaps: list[tuple[float, float]] = []
    cursor = start
    for block_start, block_end in sorted(blocked):
        block_start = max(block_start, start)
        block_end = min(block_end, end)
        if block_end <= block_start:
            continue
        if block_start > cursor:
            gaps.append((cursor, block_start))
        cursor = max(cursor, block_end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def _hits_windows(
    start_sec: float,
    end_sec: float,
    windows: list[tuple[float, float]],
) -> bool:
    return any(
        start_sec < window_end and end_sec > window_start for window_start, window_end in windows
    )


def _paired_window_halves(
    window: int,
    window_start: float,
    window_end: float,
) -> list[tuple[BrollKind, float, float, KenBurnsMotion]]:
    midpoint = (window_start + window_end) / 2.0
    return [
        (
            "video",
            window_start,
            midpoint,
            _MOTIONS[(window * 2) % len(_MOTIONS)],
        ),
        (
            "image",
            midpoint,
            window_end,
            _MOTIONS[(window * 2 + 1) % len(_MOTIONS)],
        ),
    ]


def _shift_slot_around_screen(
    transcript: EditedTranscript,
    *,
    paired: list[BrollSlotSuggestion],
    screen_windows: list[tuple[float, float]],
    window_start: float,
    window_end: float,
    window_index: int,
    avoid_sentence_start: float | None,
    kind: BrollKind,
    motion: KenBurnsMotion,
    duration: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    # Shift inside the same density window: search the free
    # (non-screen, unoccupied) sub-intervals before giving up on
    # this half's slot.
    occupied = [
        (float(item.start_sec), float(item.end_sec))
        for item in paired
        if item.end_sec > window_start and item.start_sec < window_end
    ]
    for gap_start, gap_end in _free_intervals(
        window_start,
        window_end,
        [*screen_windows, *occupied],
    ):
        if gap_end - gap_start < max(
            min_slot_duration_sec,
            _minimum_slot_floor(duration),
        ):
            continue
        replacement = _best_slot_in_half(
            transcript,
            avoid_sentence_start=avoid_sentence_start,
            half_start=gap_start,
            half_end=gap_end,
            kind=kind,
            motion=motion,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            window_index=window_index,
            index=active,
        )
        if replacement is None:
            replacement = _anchor_slot(
                transcript,
                half_start=gap_start,
                half_end=gap_end,
                kind=kind,
                motion=motion,
                slot_duration_sec=slot_duration_sec,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                window_index=window_index,
                index=active,
            )
        if replacement is not None and not _hits_windows(
            float(replacement.start_sec),
            float(replacement.end_sec),
            screen_windows,
        ):
            return replacement
    return None


def _shift_paired_slot_to_gap(
    transcript: EditedTranscript,
    slot: BrollSlotSuggestion,
    previous: BrollSlotSuggestion,
    *,
    min_gap_sec: float,
    half_end: float,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion:
    distance = _interval_distance(
        previous.start_sec,
        previous.end_sec,
        slot.start_sec,
        slot.end_sec,
    )
    if distance >= min_gap_sec:
        return slot
    shifted_start = previous.end_sec + min_gap_sec
    shifted_end = shifted_start + (slot.end_sec - slot.start_sec)
    if shifted_end > half_end:
        return slot
    updated_anchor_sec = (
        min(
            max(
                float(slot.anchor_word_sec),
                shifted_start,
            ),
            shifted_end,
        )
        if slot.anchor_word
        else float(slot.anchor_word_sec)
    )
    return slot.model_copy(
        update={
            "start_sec": shifted_start,
            "end_sec": shifted_end,
            "anchor_word_sec": updated_anchor_sec,
            "anchor_lead_sec": _anchor_lead_for(
                slot.anchor_word,
                updated_anchor_sec,
                shifted_start,
            ),
            "covered_text": _covered_text(
                transcript, shifted_start, shifted_end, index=index
            ),
        }
    )


def _paired_half_slot(
    transcript: EditedTranscript,
    paired: list[BrollSlotSuggestion],
    screen_windows: list[tuple[float, float]],
    *,
    window: int,
    window_start: float,
    window_end: float,
    kind: BrollKind,
    half_start: float,
    half_end: float,
    motion: KenBurnsMotion,
    avoid_sentence_start: float | None,
    duration: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    warnings_out: list[str] | None,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    window_index = window * 2 + (0 if kind == "video" else 1)
    slot = _best_slot_in_half(
        transcript,
        avoid_sentence_start=avoid_sentence_start,
        half_start=half_start,
        half_end=half_end,
        kind=kind,
        motion=motion,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        window_index=window_index,
        index=active,
    )
    if slot is None:
        slot = _anchor_slot(
            transcript,
            half_start=half_start,
            half_end=half_end,
            kind=kind,
            motion=motion,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            window_index=window_index,
            index=active,
        )
    if (
        slot is not None
        and screen_windows
        and _hits_windows(
            float(slot.start_sec),
            float(slot.end_sec),
            screen_windows,
        )
    ):
        slot = _shift_slot_around_screen(
            transcript,
            paired=paired,
            screen_windows=screen_windows,
            window_start=window_start,
            window_end=window_end,
            window_index=window,
            avoid_sentence_start=avoid_sentence_start,
            kind=kind,
            motion=motion,
            duration=duration,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            index=active,
        )
        if slot is None and warnings_out is not None:
            warning = "broll_skipped_screen_recording_windows"
            if warning not in warnings_out:
                warnings_out.append(warning)
    return slot


def _paired_slots(
    transcript: EditedTranscript,
    *,
    duration: float,
    density_sec: float,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    scene_map: SceneMap | None = None,
    avoid_screen_recording: bool = True,
    warnings_out: list[str] | None = None,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    active = index if index is not None else _TranscriptIndex(transcript)
    paired: list[BrollSlotSuggestion] = []
    screen_windows = _screen_windows(scene_map) if avoid_screen_recording else []
    for window, (window_start, window_end) in enumerate(
        _window_bounds(duration, density_sec)
    ):
        avoid_start: float | None = None
        for kind, half_start, half_end, motion in _paired_window_halves(
            window,
            window_start,
            window_end,
        ):
            slot = _paired_half_slot(
                transcript,
                paired,
                screen_windows,
                window=window,
                window_start=window_start,
                window_end=window_end,
                kind=kind,
                half_start=half_start,
                half_end=half_end,
                motion=motion,
                avoid_sentence_start=avoid_start,
                duration=duration,
                slot_duration_sec=slot_duration_sec,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                warnings_out=warnings_out,
                index=active,
            )
            if slot is None:
                continue
            if kind == "video":
                anchor_sentence = _sentence_at(
                    transcript,
                    float(slot.anchor_word_sec),
                    index=active,
                )
                if anchor_sentence is not None:
                    avoid_start = float(anchor_sentence.edited_start_sec)
            if paired:
                slot = _shift_paired_slot_to_gap(
                    transcript,
                    slot,
                    paired[-1],
                    min_gap_sec=min_gap_sec,
                    half_end=half_end,
                    index=active,
                )
            paired.append(slot)
    return sorted(paired, key=lambda item: item.start_sec)


def _legacy_slots(
    transcript: EditedTranscript,
    *,
    max_slots: int,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    active = index if index is not None else _TranscriptIndex(transcript)
    duration = transcript.edited_duration_sec
    candidates: list[BrollSlotSuggestion] = []
    for sentence in transcript.sentences:
        if sentence.edited_start_sec < skip_initial_sec:
            continue
        allow_start = max(float(sentence.edited_start_sec), float(skip_initial_sec))
        anchor = _pick_anchor_word(sentence, window=(allow_start, duration))
        sentence_floor = float(sentence.edited_start_sec)
        lower_bound = max(allow_start, sentence_floor)
        resolved = _resolve_anchor_window(
            transcript,
            sentence,
            anchor,
            allow_start=allow_start,
            half_end=duration,
            start_hint=min(lower_bound, duration),
            slot_duration_sec=slot_duration_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            adjust_min_duration=False,
            require_two_second_floor=False,
            index=active,
        )
        if resolved is None:
            continue
        start, end, anchor_word, anchor_sec, covered = resolved
        text = _sentence_text(sentence)
        score, terms, signals = active.score(sentence)
        kind = "video" if "visual_term" in signals or score >= 3.0 else "image"
        candidates.append(
            _make_slot(
                start=start,
                end=end,
                kind=kind,
                motion="zoom_in",
                text=text,
                terms=terms,
                score=score,
                signals=signals,
                anchor_word=anchor_word,
                anchor_word_sec=anchor_sec,
                covered_text=covered,
                window_index=int(float(start) // 45.0),
            )
        )
    cap = max_slots if max_slots > 0 else len(candidates)
    selected: list[BrollSlotSuggestion] = []
    for candidate in sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    ):
        if len(selected) >= cap:
            break
        if any(
            _interval_distance(
                candidate.start_sec,
                candidate.end_sec,
                chosen.start_sec,
                chosen.end_sec,
            )
            < min_gap_sec
            for chosen in selected
        ):
            continue
        selected.append(candidate)
    ordered = sorted(selected, key=lambda item: item.start_sec)
    return [
        slot.model_copy(update={"suggested_motion": _MOTIONS[index % len(_MOTIONS)]})
        for index, slot in enumerate(ordered)
    ]


def _screen_windows(
    scene_map: SceneMap | None,
) -> list[tuple[float, float]]:
    if scene_map is None:
        return []
    return [
        (float(segment.start_sec), float(segment.end_sec))
        for segment in scene_map.segments
        if segment.is_screen_recording and segment.end_sec > segment.start_sec
    ]


def _drop_screen_slots(
    slots: list[BrollSlotSuggestion],
    scene_map: SceneMap | None,
    *,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None = None,
) -> list[BrollSlotSuggestion]:
    if not avoid_screen_recording:
        return slots
    windows = _screen_windows(scene_map)
    if not windows:
        return slots
    kept = [
        slot
        for slot in slots
        if not any(slot.start_sec < end and slot.end_sec > start for start, end in windows)
    ]
    if len(kept) < len(slots) and warnings_out is not None:
        if "broll_skipped_screen_recording_windows" not in warnings_out:
            warnings_out.append("broll_skipped_screen_recording_windows")
    return kept


def _occupancy_windows(occupancy: Any) -> list[tuple[float, float]]:
    """Occupied intervals that B-roll slots must avoid (V3/camera_fx)."""
    if occupancy is None:
        return []
    try:
        return [
            (float(start), float(end))
            for start, end in occupancy.intervals(
                tracks=(
                    "v1_camera_fx",
                    "V2",
                    "V3",
                    "V4",
                    "screen_recording",
                )
            )
            if end > start
        ]
    except (AttributeError, TypeError, ValueError):
        return []


def _drop_occupancy_slots(
    slots: list[BrollSlotSuggestion],
    occupancy: Any,
) -> list[BrollSlotSuggestion]:
    """Drop slots overlapping ``v1_camera_fx``/V3 occupancy windows."""
    windows = _occupancy_windows(occupancy)
    if not windows:
        return slots
    return [
        slot
        for slot in slots
        if not any(slot.start_sec < end and slot.end_sec > start for start, end in windows)
    ]


def _window_bounds(
    duration: float,
    density_sec: float,
) -> list[tuple[float, float]]:
    if duration >= density_sec:
        full_windows = int(math.floor(duration / density_sec))
        tail_sec = duration - full_windows * density_sec
        window_count = max(
            1,
            full_windows + (1 if tail_sec >= 20.0 else 0),
        )
    else:
        window_count = 1
    windows: list[tuple[float, float]] = []
    for window in range(window_count):
        window_start = window * density_sec
        window_end = min((window + 1) * density_sec, duration)
        if window_end > window_start:
            windows.append((window_start, window_end))
    return windows


def _forced_fill_slot(
    transcript: EditedTranscript,
    *,
    start: float,
    end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    window_index: int,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion:
    active = index if index is not None else _TranscriptIndex(transcript)
    sentence = _sentence_at(transcript, (start + end) / 2.0, index=active)
    if sentence is not None:
        text = _sentence_text(sentence)
        score, terms, signals = active.score(sentence)
        anchor_word, anchor_sec, covered = _anchor_fields(
            transcript,
            sentence,
            start,
            end,
            index=active,
        )
    else:
        text = _covered_text(transcript, start, end, index=active)
        terms = _content_terms(text)
        score, signals = 0.5, ["density_fill"]
        anchor_word, anchor_sec, covered = "", (start + end) / 2.0, text
    return _make_slot(
        start=round(float(start), 6),
        end=round(float(end), 6),
        kind=kind,
        motion=motion,
        text=text,
        terms=terms,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=float(anchor_sec),
        covered_text=covered,
        window_index=window_index,
    )


def _slot_fits_window(
    slot: BrollSlotSuggestion | None,
    *,
    win_start: float,
    win_end: float,
    required: float,
    fill_gap: float,
    base_blockers: list[tuple[float, float]],
    filled: list[BrollSlotSuggestion],
) -> bool:
    if slot is None:
        return False
    return (
        slot.end_sec - slot.start_sec >= required - 1e-9
        and slot.start_sec >= win_start - 1e-9
        and slot.end_sec <= win_end + 1e-9
        and not _hits_windows(
            float(slot.start_sec),
            float(slot.end_sec),
            base_blockers,
        )
        and all(
            _interval_distance(
                float(slot.start_sec),
                float(slot.end_sec),
                float(other.start_sec),
                float(other.end_sec),
            )
            >= fill_gap - 1e-9
            for other in filled
        )
    )


def _forced_window_slot(
    transcript: EditedTranscript,
    *,
    gap_start: float,
    gap_end: float,
    required: float,
    slot_duration_sec: float,
    max_slot_duration_sec: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    window_index: int,
    base_blockers: list[tuple[float, float]],
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    span = min(
        gap_end - gap_start,
        max(
            required,
            min(
                float(max_slot_duration_sec),
                max(
                    float(slot_duration_sec),
                    required,
                ),
            ),
        ),
    )
    if span < required - 1e-9:
        return None
    forced = _forced_fill_slot(
        transcript,
        start=gap_start,
        end=gap_start + span,
        kind=kind,
        motion=motion,
        window_index=window_index,
        index=index,
    )
    if (
        forced.end_sec - forced.start_sec >= required - 1e-9
        and not _hits_windows(
            float(forced.start_sec),
            float(forced.end_sec),
            base_blockers,
        )
    ):
        return forced
    return None


def _try_fill_window_kind(
    transcript: EditedTranscript,
    filled: list[BrollSlotSuggestion],
    *,
    kind: BrollKind,
    window_index: int,
    win_start: float,
    win_end: float,
    allow_start: float,
    base_blockers: list[tuple[float, float]],
    required: float,
    fill_gap: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    index: _TranscriptIndex | None = None,
) -> BrollSlotSuggestion | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    blockers = list(base_blockers)
    for existing in filled:
        blockers.append(
            (
                float(existing.start_sec) - fill_gap,
                float(existing.end_sec) + fill_gap,
            )
        )
    motion = _MOTIONS[
        (window_index * 2 + (0 if kind == "video" else 1))
        % len(_MOTIONS)
    ]
    for gap_start, gap_end in _free_intervals(allow_start, win_end, blockers):
        if gap_end - gap_start < required - 1e-9:
            continue
        slot = _best_slot_in_half(
            transcript,
            half_start=gap_start,
            half_end=gap_end,
            kind=kind,
            motion=motion,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            window_index=window_index,
            index=active,
        )
        if slot is None:
            slot = _anchor_slot(
                transcript,
                half_start=gap_start,
                half_end=gap_end,
                kind=kind,
                motion=motion,
                slot_duration_sec=slot_duration_sec,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                window_index=window_index,
                index=active,
            )
        if _slot_fits_window(
            slot,
            win_start=win_start,
            win_end=win_end,
            required=required,
            fill_gap=fill_gap,
            base_blockers=base_blockers,
            filled=filled,
        ):
            return slot
        if slot is not None:
            forced = _forced_window_slot(
                transcript,
                gap_start=gap_start,
                gap_end=gap_end,
                required=required,
                slot_duration_sec=slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                kind=kind,
                motion=motion,
                window_index=window_index,
                base_blockers=base_blockers,
                index=active,
            )
            if forced is not None:
                return forced
    return None


def _fill_paired_window_slots(
    transcript: EditedTranscript,
    slots: list[BrollSlotSuggestion],
    *,
    duration: float,
    density_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    occupancy: Any,
    warnings_out: list[str] | None,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    """Second pass: close 1 video + 1 image per eligible window."""
    active = index if index is not None else _TranscriptIndex(transcript)
    filled = list(slots)
    screen_windows = _screen_windows(scene_map) if avoid_screen_recording else []
    occupancy_windows = _occupancy_windows(occupancy)
    required = max(
        float(min_slot_duration_sec),
        _minimum_slot_floor(duration),
    )
    fill_gap = 0.8
    windows = _window_bounds(duration, density_sec)
    for window_index, (win_start, win_end) in enumerate(windows):
        present = {
            item.recommended_kind
            for item in filled
            if item.start_sec < win_end and item.end_sec > win_start
        }
        missing = [kind for kind in ("video", "image") if kind not in present]
        if not missing:
            continue
        allow_start = max(win_start, min(float(skip_initial_sec), win_end))
        base_blockers = [*screen_windows, *occupancy_windows]
        for kind in missing:
            chosen = _try_fill_window_kind(
                transcript,
                filled,
                kind=kind,
                window_index=window_index,
                win_start=win_start,
                win_end=win_end,
                allow_start=allow_start,
                base_blockers=base_blockers,
                required=required,
                fill_gap=fill_gap,
                slot_duration_sec=slot_duration_sec,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                index=active,
            )
            if chosen is not None:
                filled.append(chosen)
            elif (
                warnings_out is not None
                and screen_windows
                and any(start < win_end and end > win_start for start, end in screen_windows)
                and "broll_windows_screen_skipped" not in warnings_out
            ):
                warnings_out.append("broll_windows_screen_skipped")
    return sorted(filled, key=lambda item: item.start_sec)


def _slot_shift(
    slot: BrollSlotSuggestion,
    start: float,
) -> BrollSlotSuggestion:
    duration = max(0.2, float(slot.end_sec) - float(slot.start_sec))
    new_start = round(max(0.0, float(start)), 6)
    new_end = round(new_start + duration, 6)
    anchor_sec = min(
        max(float(slot.anchor_word_sec), new_start),
        new_end,
    )
    return slot.model_copy(
        update={
            "start_sec": new_start,
            "end_sec": new_end,
            "anchor_word_sec": anchor_sec,
            "anchor_lead_sec": _anchor_lead_for(
                slot.anchor_word,
                anchor_sec,
                new_start,
            ),
        }
    )


def _unique_query_variant(
    base: str,
    *,
    used: set[str],
    start_index: int,
) -> str:
    normalized = " ".join(str(base).split()).strip()
    if not normalized:
        normalized = _FALLBACK_QUERIES[0]
    try:
        raw_start = float(start_index)
    except (TypeError, ValueError):
        raw_start = 1.0
    if not math.isfinite(raw_start) or raw_start < 1.0:
        counter = 1
    else:
        counter = int(raw_start)
    while True:
        candidate = f"{normalized} scene {counter}"
        if not _query_is_clean_english(candidate):
            candidate = f"office desk scene {counter}"
        if candidate.casefold() not in used:
            return candidate
        counter += 1


def _dedupe_slot_queries(
    ordered: list[BrollSlotSuggestion],
) -> list[BrollSlotSuggestion]:
    used: set[str] = set()
    result: list[BrollSlotSuggestion] = []
    variant_seed = 1
    for slot in ordered:
        queries = list(slot.suggested_queries)
        cleaned: list[str] = []
        for query_index, query in enumerate(queries):
            raw = str(query or "").strip()
            if not raw:
                continue
            key = raw.casefold()
            if key in used:
                candidates = [
                    candidate
                    for candidate in queries[query_index + 1 :]
                    if str(candidate or "").strip()
                    and str(candidate).casefold() not in used
                ]
                if query_index == 0 and candidates:
                    raw = str(candidates[0]).strip()
                else:
                    fallback = next(
                        (
                            item
                            for item in _FALLBACK_QUERIES
                            if item.casefold() not in used
                        ),
                        None,
                    )
                    if query_index == 0 and fallback is not None:
                        raw = fallback
                    else:
                        raw = _unique_query_variant(
                            raw,
                            used=used,
                            start_index=variant_seed,
                        )
                        variant_seed += 1
                key = raw.casefold()
                while key in used:
                    raw = _unique_query_variant(
                        raw,
                        used=used,
                        start_index=variant_seed,
                    )
                    variant_seed += 1
                    key = raw.casefold()
            if key in used:
                continue
            used.add(key)
            cleaned.append(raw)
        if not cleaned:
            cleaned = [
                _unique_query_variant(
                    _FALLBACK_QUERIES[len(result) % len(_FALLBACK_QUERIES)],
                    used=used,
                    start_index=variant_seed,
                )
            ]
            variant_seed += 1
            used.add(cleaned[0].casefold())
        if cleaned != queries:
            slot = slot.model_copy(update={"suggested_queries": cleaned[:3]})
        result.append(slot)
    return result


def _enforce_pair_kind_alternation(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    density_sec: float,
) -> list[BrollSlotSuggestion]:
    """Balance video/image kinds without a rigid 1:1 alternation."""
    if len(ordered) < 2:
        return ordered
    windows = _window_bounds(duration, density_sec)
    for window_index, (window_start, window_end) in enumerate(windows):
        indexes = [
            index
            for index, slot in enumerate(ordered)
            if window_start - 1e-9 <= slot.start_sec < window_end - 1e-9
        ]
        if not indexes:
            continue
        present_kinds = [
            kind
            for kind in dict.fromkeys(
                ordered[index].recommended_kind
                for index in indexes
            )
            if kind
        ]
        available = list(present_kinds)
        for kind in ("video", "image"):
            if kind not in available:
                available.append(kind)
        schedule = _balanced_kind_schedule(
            window_index=window_index,
            slot_count=len(indexes),
            available_kinds=available,
        )
        for index, target_kind in zip(indexes, schedule, strict=False):
            current = ordered[index]
            if current.recommended_kind != target_kind:
                ordered[index] = current.model_copy(
                    update={"recommended_kind": target_kind}
                )
    return ordered


def _merge_blocker_ranges(
    blockers: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    if not blockers:
        return []
    ordered = sorted(blockers, key=lambda item: (item[0], item[1]))
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1]:
            merged.append((start, end))
        elif end > merged[-1][1]:
            merged[-1] = (merged[-1][0], end)
    return merged


def _next_grid_point_at_least(
    target_start: float,
    current: float,
    threshold: float,
) -> float:
    steps = max(
        1,
        int(math.floor((threshold - target_start) / 0.25)),
    )
    candidate = round(target_start + steps * 0.25, 6)
    while candidate < threshold:
        steps += 1
        candidate = round(target_start + steps * 0.25, 6)
    while steps > 1:
        previous = round(target_start + (steps - 1) * 0.25, 6)
        if previous >= threshold:
            steps -= 1
            candidate = previous
        else:
            break
    while candidate <= current:
        steps += 1
        candidate = round(target_start + steps * 0.25, 6)
    return candidate


def _repair_sparse_min_gaps(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    blockers: list[tuple[float, float]],
    min_gap_sec: float,
) -> list[BrollSlotSuggestion]:
    required_gap = max(3.0, float(min_gap_sec))
    merged_blockers = _merge_blocker_ranges(blockers)
    for index in range(1, len(ordered)):
        previous = ordered[index - 1]
        current = ordered[index]
        gap = float(current.start_sec) - float(previous.end_sec)
        if gap >= required_gap - 1e-9:
            continue
        slot_duration = max(
            0.2,
            float(current.end_sec) - float(current.start_sec),
        )
        target_start = round(float(previous.end_sec) + required_gap, 6)
        limit = max(0.0, float(duration) - slot_duration)
        if target_start > limit + 1e-6:
            continue
        search = target_start
        blocker_cursor = 0
        chosen: float | None = None
        while search <= limit + 1e-6:
            candidate_end = min(float(duration), search + slot_duration)
            while (
                blocker_cursor < len(merged_blockers)
                and merged_blockers[blocker_cursor][1] <= search
            ):
                blocker_cursor += 1
            hit_index = blocker_cursor
            while (
                hit_index < len(merged_blockers)
                and merged_blockers[hit_index][0] < candidate_end
            ):
                if merged_blockers[hit_index][1] > search:
                    break
                hit_index += 1
            if (
                hit_index >= len(merged_blockers)
                or merged_blockers[hit_index][0] >= candidate_end
            ):
                chosen = round(search, 6)
                break
            blocker_end = float(merged_blockers[hit_index][1])
            search = _next_grid_point_at_least(
                target_start,
                search,
                blocker_end,
            )
        if chosen is None:
            continue
        ordered[index] = _slot_shift(current, chosen)
    return ordered


def _anchor_opening_slot(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    blockers: list[tuple[float, float]],
    effective_min_gap: float,
) -> list[BrollSlotSuggestion]:
    # Stratified rhythm: keep the opening slot inside [12, 25] s
    # unless blockers (screen recording / occupancy) occupy that band.
    if duration < 30.0:
        return ordered
    first = ordered[0]
    if 12.0 - 1e-9 <= first.start_sec <= 25.0 + 1e-9:
        return ordered
    slot_duration = max(
        0.5,
        float(first.end_sec) - float(first.start_sec),
    )
    upper = min(25.0, max(12.0, float(duration) - slot_duration))
    start = 12.0
    test_starts: list[float] = []
    while start <= upper + 1e-9:
        test_starts.append(round(start, 3))
        start += 0.5
    candidates = [
        value
        for value in test_starts
        if 12.0 - 1e-9 <= value <= max(12.0, upper) + 1e-9
        and not _hits_windows(
            value,
            min(duration, value + slot_duration),
            blockers,
        )
        and all(
            float(value) + slot_duration <= other.start_sec + 1e-9
            for other in ordered[1:]
        )
    ]
    if candidates:
        gap_safe = [
            value
            for value in candidates
            if all(
                other.start_sec
                - (float(value) + slot_duration)
                >= effective_min_gap - 1e-9
                for other in ordered[1:2]
            )
        ]
        ordered[0] = _slot_shift(
            first,
            (gap_safe or candidates)[0],
        )
    return ordered


def _compress_large_sparse_gaps(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    blockers: list[tuple[float, float]],
    effective_min_gap: float,
) -> list[BrollSlotSuggestion]:
    for index in range(1, len(ordered)):
        previous = ordered[index - 1]
        current = ordered[index]
        gap = float(current.start_sec) - float(previous.end_sec)
        if gap <= 35.0 + 1e-9:
            continue
        if _hits_windows(
            float(previous.end_sec),
            float(current.start_sec),
            blockers,
        ):
            continue
        target_gap = max(32.0, effective_min_gap)
        if target_gap > 35.0 + 1e-9:
            continue
        target_start = float(previous.end_sec) + target_gap
        if target_start >= float(current.start_sec) - 1e-9:
            continue
        if (
            target_start + (float(current.end_sec) - float(current.start_sec))
            > duration + 1e-6
        ):
            continue
        shifted = _slot_shift(current, target_start)
        if _hits_windows(shifted.start_sec, shifted.end_sec, blockers):
            continue
        if target_start < float(previous.end_sec) + 0.8:
            continue
        ordered[index] = shifted
    return ordered


def _postprocess_sparse_pair_slots(
    slots: list[BrollSlotSuggestion],
    *,
    duration: float,
    density_sec: float,
    scene_map: SceneMap | None,
    occupancy: Any,
    min_gap_sec: float = 10.0,
) -> list[BrollSlotSuggestion]:
    if not slots:
        return []
    blockers = [
        *(_screen_windows(scene_map) or []),
        *_occupancy_windows(occupancy),
    ]
    ordered = sorted(slots, key=lambda item: item.start_sec)
    effective_min_gap = max(3.0, float(min_gap_sec))
    ordered = _anchor_opening_slot(
        ordered,
        duration=duration,
        blockers=blockers,
        effective_min_gap=effective_min_gap,
    )
    ordered = _repair_sparse_min_gaps(
        ordered,
        duration=duration,
        blockers=blockers,
        min_gap_sec=min_gap_sec,
    )
    ordered = _compress_large_sparse_gaps(
        ordered,
        duration=duration,
        blockers=blockers,
        effective_min_gap=effective_min_gap,
    )
    ordered = _repair_sparse_min_gaps(
        ordered,
        duration=duration,
        blockers=blockers,
        min_gap_sec=min_gap_sec,
    )
    ordered = _enforce_pair_kind_alternation(
        ordered,
        duration=duration,
        density_sec=density_sec,
    )
    ordered = _dedupe_slot_queries(ordered)
    return sorted(ordered, key=lambda item: item.start_sec)


def _interval_slot_update(
    slot: Any,
    start: float,
    end: float,
    *,
    transition: str | None = None,
) -> Any:
    update: dict[str, Any] = {
        "start_sec": round(max(0.0, float(start)), 6),
        "end_sec": round(max(float(start) + 0.01, float(end)), 6),
    }
    if hasattr(slot, "anchor_word_sec"):
        raw_anchor = getattr(slot, "anchor_word_sec", None)
        if raw_anchor is None:
            update["anchor_word_sec"] = None
        else:
            try:
                anchor = float(raw_anchor)
            except (TypeError, ValueError):
                anchor = update["start_sec"]
            clamped = min(
                max(anchor, update["start_sec"]),
                update["end_sec"],
            )
            update["anchor_word_sec"] = round(clamped, 6)
            if hasattr(slot, "anchor_lead_sec"):
                update["anchor_lead_sec"] = min(
                    1.0,
                    max(
                        0.0,
                        round(
                            update["anchor_word_sec"] - update["start_sec"],
                            3,
                        ),
                    ),
                )
    if hasattr(slot, "duration_sec"):
        current_duration = getattr(slot, "duration_sec", None)
        if current_duration is not None:
            update["duration_sec"] = round(
                update["end_sec"] - update["start_sec"], 6
            )
    if transition is not None and hasattr(slot, "transition"):
        update["transition"] = transition
    copy_method = getattr(slot, "model_copy", None)
    if callable(copy_method):
        return copy_method(update=update)
    return slot


def _spacing_fill_slot(
    donor: Any,
    start: float,
    end: float,
    index: int,
    *,
    coverage_mode: str,
) -> Any:
    if isinstance(donor, BrollSlotSuggestion):
        kind: BrollKind = "video" if index % 2 == 0 else "image"
        motion = _MOTIONS[index % len(_MOTIONS)]
        text = donor.spoken_context or "b roll spacing fill"
        return _make_slot(
            start=round(start, 6),
            end=round(end, 6),
            kind=kind,
            motion=motion,
            text=text,
            terms=_content_terms(text),
            score=float(donor.score or 0.5),
            signals=["spacing_fill"],
            covered_text=donor.covered_text,
            window_index=index,
        ).model_copy(
            update={
                "transition": "cut"
                if coverage_mode == "full"
                else donor.transition
            }
        )
    return _interval_slot_update(
        donor,
        start,
        end,
        transition="cut" if coverage_mode == "full" else None,
    )


def _full_coverage_boundaries(
    total_duration_sec: float,
    *,
    target_sec: float = 6.0,
    min_sec: float = 5.0,
    max_sec: float = 7.5,
) -> list[tuple[float, float]]:
    duration = max(0.0, float(total_duration_sec))
    if duration <= 0.0:
        return []
    if duration <= max_sec + 1e-9:
        count = 1
    else:
        count = max(1, int(round(duration / target_sec)))
        if duration / count > max_sec + 1e-9:
            count = int(math.ceil(duration / max_sec - 1e-9))
        if count > 1 and duration / count < min_sec - 1e-9:
            reduced = count - 1
            if duration / reduced <= max_sec + 1e-9:
                count = reduced
    count = max(1, count)
    boundaries = [0.0]
    for index in range(1, count):
        boundaries.append(round(duration * index / count, 6))
    boundaries.append(round(duration, 6))
    intervals: list[tuple[float, float]] = []
    for left, right in zip(boundaries, boundaries[1:], strict=False):
        if right > left + 1e-9:
            intervals.append((round(left, 6), round(right, 6)))
    return intervals


def _subtract_blocked_ranges(
    start: float,
    end: float,
    blocked_ranges: Sequence[tuple[float, float]] | None,
) -> list[tuple[float, float]]:
    free: list[tuple[float, float]] = [(float(start), float(end))]
    if not blocked_ranges:
        return free
    for raw_start, raw_end in blocked_ranges:
        try:
            block_start = float(raw_start)
            block_end = float(raw_end)
        except (TypeError, ValueError):
            continue
        if block_end <= start + 1e-9 or block_start >= end - 1e-9:
            continue
        next_free: list[tuple[float, float]] = []
        for left, right in free:
            if block_end <= left + 1e-9 or block_start >= right - 1e-9:
                next_free.append((left, right))
                continue
            if block_start > left + 1e-9:
                next_free.append((left, min(right, block_start)))
            if block_end < right - 1e-9:
                next_free.append((max(left, block_end), right))
        free = next_free
        if not free:
            break
    return [(left, right) for left, right in free if right - left > 1e-6]


def _place_fills_in_free_ranges(
    *,
    gap_start: float,
    gap_end: float,
    needed: int,
    fill_duration: float,
    min_gap: float,
    max_gap: float,
    blocked_ranges: Sequence[tuple[float, float]] | None,
) -> list[tuple[float, float]]:
    """Fallback fill placement avoiding occupied windows when possible."""
    if needed <= 0 or gap_end <= gap_start:
        return []
    free_ranges = _subtract_blocked_ranges(gap_start, gap_end, blocked_ranges)
    if not free_ranges:
        return []
    placements: list[tuple[float, float]] = []
    cursor = gap_start
    for index in range(needed):
        remaining = needed - index
        lower = cursor + (min_gap if placements or cursor > gap_start + 1e-9 else 0.0)
        chosen: tuple[float, float] | None = None
        for free_left, free_right in free_ranges:
            start_allowed = max(lower, free_left)
            end_allowed = free_right - fill_duration
            if end_allowed < start_allowed - 1e-9:
                continue
            reserve = remaining - 1
            latest = end_allowed
            if reserve == 0:
                desired_end = max(start_allowed, gap_end - max_gap)
                desired_start = min(latest, max(start_allowed, desired_end))
                if gap_end - (desired_start + fill_duration) > max_gap + 1e-9:
                    desired_start = min(latest, gap_end - max_gap - fill_duration)
                chosen = (
                    max(start_allowed, desired_start),
                    max(start_allowed, desired_start) + fill_duration,
                )
                break
            desired = max(
                start_allowed,
                min(
                    latest,
                    gap_end - max_gap * (reserve + 1) - fill_duration * reserve,
                ),
            )
            chosen = (desired, desired + fill_duration)
            break
        if chosen is None:
            break
        start, end = chosen
        if end > gap_end + 1e-9:
            break
        placements.append((round(start, 6), round(end, 6)))
        cursor = end
    if placements and placements[-1][1] < gap_end - 1e-9:
        tail_gap = gap_end - placements[-1][1]
        if 0.0 < tail_gap < min_gap - 1e-9:
            adjusted_end = gap_end
            adjusted_start = adjusted_end - fill_duration
            if adjusted_start < gap_start - 1e-9:
                placements.pop()
            else:
                placements[-1] = (
                    round(adjusted_start, 6),
                    round(adjusted_end, 6),
                )
    return placements


def adaptive_broll_cooldown_window(pool_size: int) -> int:
    """Anti-repetition window in slots for a pool of ``pool_size`` assets."""
    size = max(0, int(pool_size))
    return max(1, min(max(0, size - 1), 8))


def _balanced_kind_schedule(
    *,
    window_index: int,
    slot_count: int,
    available_kinds: Sequence[str],
) -> list[str]:
    if slot_count <= 0:
        return []
    kinds = [str(kind) for kind in available_kinds if str(kind).strip()]
    if not kinds:
        return ["video"] * slot_count
    if len(kinds) == 1:
        return [kinds[0]] * slot_count
    # Deterministic balanced rotation that avoids rigid 1:1 alternation.
    seed = hashlib.sha256(
        f"{int(window_index)}|{int(slot_count)}|{'|'.join(kinds)}".encode()
    ).digest()
    sequence: list[str] = []
    remaining = {kind: 0 for kind in kinds}
    base = slot_count // len(kinds)
    extra = slot_count % len(kinds)
    for index, kind in enumerate(kinds):
        remaining[kind] = base + (1 if index < extra else 0)
    cursor = seed[0] % len(kinds)
    last_kind: str | None = None
    for _ in range(slot_count):
        candidates = [kind for kind in kinds if remaining[kind] > 0]
        if not candidates:
            break
        # Prefer not to repeat the same kind more than twice in a row.
        if (
            last_kind is not None
            and len(sequence) >= 2
            and sequence[-2] == sequence[-1] == last_kind
        ):
            filtered = [kind for kind in candidates if kind != last_kind]
            if filtered:
                candidates = filtered
        if len(candidates) > 1 and last_kind in candidates:
            filtered = [kind for kind in candidates if kind != last_kind]
            if filtered and (len(sequence) % 3 != 0):
                candidates = filtered
        choice_index = (cursor + len(sequence)) % len(candidates)
        choice = candidates[choice_index]
        sequence.append(choice)
        remaining[choice] -= 1
        last_kind = choice
    is_strict_alternation = len(sequence) >= 3 and all(
        left != right
        for left, right in zip(sequence, sequence[1:], strict=False)
    )
    if is_strict_alternation:
        swap_index = 1 + (seed[1] % max(1, len(sequence) - 3))
        sequence[swap_index], sequence[swap_index + 1] = (
            sequence[swap_index + 1],
            sequence[swap_index],
        )
    return sequence


def _broll_pool_cycle(
    pool: Sequence[dict[str, Any]],
    *,
    seed: int,
) -> list[dict[str, Any]]:
    """Deterministic non-rigid pool cycle honoring video/image balance."""
    def _key(item: Mapping[str, Any]) -> str:
        return str(
            item.get("local_path") or item.get("candidate_id") or ""
        )

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in pool:
        kind = str(item.get("kind") or "video")
        grouped.setdefault(kind, []).append(item)
    for kind, items in grouped.items():
        items.sort(
            key=lambda item: hashlib.sha256(
                f"{int(seed)}|{kind}|{_key(item)}".encode()
            ).hexdigest()
        )
    kinds = list(grouped)
    if not kinds:
        return []
    start_kind = max(
        kinds,
        key=lambda kind: (
            len(grouped[kind]),
            hashlib.sha256(
                f"{int(seed)}|{kind}".encode()
            ).hexdigest(),
        ),
    )
    order = [start_kind, *[kind for kind in kinds if kind != start_kind]]
    positions = {kind: 0 for kind in grouped}
    cycle: list[dict[str, Any]] = []
    while any(
        positions[kind] < len(grouped[kind]) for kind in kinds
    ):
        progressed = False
        for kind in order:
            if positions[kind] >= len(grouped[kind]):
                continue
            batch = 2
            for _ in range(batch):
                if positions[kind] >= len(grouped[kind]):
                    break
                cycle.append(grouped[kind][positions[kind]])
                positions[kind] += 1
            progressed = True
            if len(cycle) >= len(pool):
                break
        if not progressed:
            break
    return cycle


def select_broll_pool_sequence(
    descriptors: Sequence[Mapping[str, Any]],
    slot_count: int,
    *,
    warnings_out: list[str] | None = None,
    seed: int = 0,
    max_cooldown_window: int = 8,
    slot_kinds: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic pool rotation honoring adaptive anti-repetition cooldown.

    A file is never reused while inside the adaptive cooldown window
    ``max(1, min(pool_size - 1, 8))``; small pools emit a structured
    adaptive warning instead of crashing. Kind selection balances
    video/image counts without rigid 1:1 alternation.
    """
    total = max(0, int(slot_count))
    if total <= 0 or not descriptors:
        return []
    deduped: dict[str, dict[str, Any]] = {}
    for item in descriptors:
        key = str(item.get("local_path") or "")
        if not key:
            key = str(item.get("candidate_id") or id(item))
        if key in deduped:
            continue
        deduped[key] = dict(item)
    pool = list(deduped.values())
    if not pool:
        return []
    pool_size = len(pool)
    cooldown = adaptive_broll_cooldown_window(pool_size)
    if max_cooldown_window > 0:
        cooldown = min(cooldown, max(1, int(max_cooldown_window)))
    if pool_size < 8 and warnings_out is not None:
        warning = (
            f"broll_pool_cooldown_adaptive:pool={pool_size}:window={cooldown}"
        )
        if warning not in warnings_out:
            warnings_out.append(warning)
    if pool_size <= 1 and total > 1 and warnings_out is not None:
        warning = f"broll_pool_single_item_repeat:pool={pool_size}"
        if warning not in warnings_out:
            warnings_out.append(warning)
    cycle = _broll_pool_cycle(pool, seed=seed)
    cycle_position = {
        str(
            item.get("local_path") or item.get("candidate_id") or ""
        ): index
        for index, item in enumerate(cycle)
    }
    recent: list[str] = []
    usage: dict[str, int] = {
        str(item.get("local_path") or item.get("candidate_id") or ""): 0
        for item in pool
    }
    requested_kinds = [
        str(item or "").strip().casefold()
        for item in (slot_kinds or ())
    ]
    result: list[dict[str, Any]] = []
    while len(result) < total:
        recent_set = set(recent[-cooldown:]) if cooldown > 0 else set()
        candidates = [
            item
            for item in cycle
            if str(item.get("local_path") or item.get("candidate_id") or "")
            not in recent_set
        ]
        if not candidates:
            candidates = list(cycle)
        if requested_kinds:
            desired = requested_kinds[
                min(len(result), len(requested_kinds) - 1)
            ]
            unused = [
                item
                for item in candidates
                if usage.get(
                    str(
                        item.get("local_path")
                        or item.get("candidate_id")
                        or ""
                    ),
                    0,
                )
                == 0
            ]
            matching = [
                item
                for item in unused
                if str(item.get("kind") or "video").casefold()
                == desired
            ]
            if not matching and desired in {"video", "image"}:
                complement = "image" if desired == "video" else "video"
                matching = [
                    item
                    for item in unused
                    if str(item.get("kind") or "video").casefold()
                    == complement
                ]
            if not matching:
                matching = unused
            if matching:
                candidates = matching
        seed_payload = hashlib.sha256(
            f"{int(seed)}:{len(result)}:{pool_size}".encode()
        ).hexdigest()

        def _rank(
            item: Mapping[str, Any],
            payload_token: str = seed_payload,
        ) -> tuple[int, int, str]:
            key = str(item.get("local_path") or item.get("candidate_id") or "")
            digest = hashlib.sha256(
                f"{payload_token}:{key}".encode()
            ).hexdigest()
            return (
                usage.get(key, 0),
                cycle_position.get(key, 0),
                digest,
            )

        chosen = min(candidates, key=_rank)
        chosen_key = str(
            chosen.get("local_path") or chosen.get("candidate_id") or ""
        )
        result.append(chosen)
        usage[chosen_key] = usage.get(chosen_key, 0) + 1
        recent.append(chosen_key)
        if len(recent) > max(cooldown, 1) * 2:
            recent = recent[-max(cooldown, 1) * 2 :]
    if warnings_out is not None and usage:
        max_uses = max(usage.values())
        if max_uses > 2 and total > pool_size * 2:
            warning = (
                f"broll_pool_reuse_cap_exceeded:pool={pool_size}:"
                f"slots={total}:max_uses={max_uses}"
            )
            if warning not in warnings_out:
                warnings_out.append(warning)
    return result

def enforce_broll_spacing(
    slots: Sequence[BrollSlotSuggestion],
    total_duration_sec: float,
    *,
    max_gap_sec: float = 35.0,
    min_gap_sec: float = 3.0,
    coverage_mode: str = "standard",
    blocked_ranges: Sequence[tuple[float, float]] | None = None,
    preserve_gap_below_sec: float = 0.0,
) -> list[BrollSlotSuggestion]:
    """Normalize B-roll slot rhythm against desert/micro-flash defects.

    Standard mode removes gaps in ``(0, min_gap_sec)`` and subdivides
    internal gaps larger than ``max_gap_sec``. Full coverage mode
    rebuilds contiguous slots using a 6.0 s target (5.0–7.5 s) with no
    blanks from 0 to ``total_duration_sec``.
    """
    duration = float(total_duration_sec)
    if duration <= 0.0 or not slots:
        return []
    max_gap = max(1.0, float(max_gap_sec))
    min_gap = max(0.0, float(min_gap_sec))
    preserve_below = max(0.0, float(preserve_gap_below_sec))
    normalized_mode = (
        str(coverage_mode or "standard")
        .strip()
        .lower()
        .replace("-", "_")
    )
    is_full = normalized_mode in {"full", "full_cover", "fullcover", "full_coverage"}
    normalized_mode = "full" if is_full else "standard"
    cleaned: list[Any] = []
    for raw in slots:
        try:
            start = max(0.0, float(getattr(raw, "start_sec", 0.0)))
            end = min(duration, float(getattr(raw, "end_sec", 0.0)))
        except (TypeError, ValueError):
            continue
        if end <= start + 1e-9:
            continue
        cleaned.append(
            _interval_slot_update(
                raw,
                start,
                end,
                transition="cut" if is_full else None,
            )
        )
    if not cleaned:
        return []
    cleaned.sort(key=lambda item: (float(item.start_sec), float(item.end_sec)))
    # Resolve any overlap while keeping input object types/counts.
    resolved: list[Any] = []
    for slot in cleaned:
        if resolved and float(slot.start_sec) < float(resolved[-1].end_sec) - 1e-9:
            new_start = float(resolved[-1].end_sec)
            if float(slot.end_sec) <= new_start + 1e-9:
                continue
            slot = _interval_slot_update(
                slot,
                new_start,
                float(slot.end_sec),
                transition="cut" if is_full else None,
            )
        resolved.append(slot)
    if not resolved:
        return []

    if is_full:
        boundaries = _full_coverage_boundaries(duration)
        donors = list(resolved)
        full_slots: list[Any] = []
        for index, (start, end) in enumerate(boundaries):
            donor = donors[index % len(donors)]
            if isinstance(donor, BrollSlotSuggestion):
                slot = _spacing_fill_slot(
                    donor,
                    start,
                    end,
                    index,
                    coverage_mode="full",
                )
                slot = slot.model_copy(
                    update={
                        "spoken_context": donor.spoken_context,
                        "score": donor.score,
                        "signals": list(donor.signals or ["full_cover"]),
                        "covered_text": donor.covered_text,
                        "transition": "cut",
                    }
                )
            else:
                slot = _interval_slot_update(
                    donor,
                    start,
                    end,
                    transition="cut",
                )
            full_slots.append(slot)
        return sorted(full_slots, key=lambda item: float(item.start_sec))

    def _overlaps_blocked(start: float, end: float) -> bool:
        if not blocked_ranges:
            return False
        for raw_start, raw_end in blocked_ranges:
            try:
                block_start = float(raw_start)
                block_end = float(raw_end)
            except (TypeError, ValueError):
                continue
            if start < block_end - 1e-9 and end > block_start + 1e-9:
                return True
        return False

    # Standard: keep leading gap bounded by max_gap_sec.
    first = resolved[0]
    first_start = float(first.start_sec)
    if first_start > max_gap + 1e-9:
        first_duration = float(first.end_sec) - first_start
        new_start = max(0.0, max_gap - first_duration)
        candidate = _interval_slot_update(
            first,
            new_start,
            min(duration, new_start + first_duration),
        )
        if not _overlaps_blocked(
            float(candidate.start_sec),
            float(candidate.end_sec),
        ):
            resolved[0] = candidate
            first = resolved[0]

    # Remove micro gaps by snapping the next slot back (gap = 0),
    # preserving its own duration; larger gaps stay untouched.
    absorbed: list[Any] = [resolved[0]]
    for slot in resolved[1:]:
        previous = absorbed[-1]
        gap = float(slot.start_sec) - float(previous.end_sec)
        if (
            preserve_below - 1e-9 <= gap < min_gap - 1e-9
            and gap > 0.0
        ):
            span = float(slot.end_sec) - float(slot.start_sec)
            new_start = float(previous.end_sec)
            slot = _interval_slot_update(
                slot,
                new_start,
                new_start + span,
            )
        absorbed.append(slot)
    resolved = absorbed

    # Subdivide internal gaps larger than max_gap_sec.
    fill_duration = min(4.0, max(1.0, max_gap / 8.0))
    result: list[Any] = [resolved[0]]
    insertion_index = 0
    for slot in resolved[1:]:
        previous = result[-1]
        gap = float(slot.start_sec) - float(previous.end_sec)
        if gap > max_gap + 1e-9:
            insert_duration = min(fill_duration, max(1.0, gap - 2.0 * min_gap))
            needed = max(
                1,
                int(
                    math.ceil(
                        (gap - max_gap) / (max_gap + insert_duration) - 1e-9
                    )
                ),
            )
            while needed * insert_duration + (needed + 1) * min_gap > gap + 1e-9 and needed > 1:
                needed -= 1
            spacing_gap = (
                gap - needed * insert_duration
            ) / float(needed + 1)
            if spacing_gap < min_gap - 1e-9:
                insert_duration = max(
                    0.5,
                    (gap - (needed + 1) * min_gap) / max(1, needed),
                )
                spacing_gap = (
                    gap - needed * insert_duration
                ) / float(needed + 1)
            spacing_gap = min(max_gap, max(0.0, spacing_gap))
            cursor = float(previous.end_sec) + spacing_gap
            inserted_placements: list[tuple[float, float]] = []
            for _ in range(needed):
                inserted_end = min(
                    float(slot.start_sec) - 1e-6,
                    cursor + insert_duration,
                )
                if inserted_end > cursor + 1e-6:
                    inserted_placements.append((cursor, inserted_end))
                cursor = inserted_end + spacing_gap
            if blocked_ranges and any(
                _overlaps_blocked(left, right)
                for left, right in inserted_placements
            ):
                extended_end = float(slot.start_sec) - max_gap
                if (
                    extended_end > float(previous.end_sec) + 1e-9
                    and extended_end - float(previous.end_sec) <= 5.0 + 1e-9
                    and not _overlaps_blocked(
                        float(previous.start_sec),
                        extended_end,
                    )
                ):
                    result[-1] = _interval_slot_update(
                        previous,
                        float(previous.start_sec),
                        extended_end,
                    )
                    inserted_placements = []
                else:
                    inserted_placements = _place_fills_in_free_ranges(
                        gap_start=float(previous.end_sec),
                        gap_end=float(slot.start_sec),
                        needed=needed,
                        fill_duration=insert_duration,
                        min_gap=min_gap,
                        max_gap=max_gap,
                        blocked_ranges=blocked_ranges,
                    )
            for inserted_start, inserted_end in inserted_placements:
                result.append(
                    _spacing_fill_slot(
                        previous,
                        inserted_start,
                        inserted_end,
                        insertion_index,
                        coverage_mode=normalized_mode,
                    )
                )
                insertion_index += 1
        result.append(slot)
    result.sort(key=lambda item: float(item.start_sec))

    def _fill_standard_gap(
        gap_start: float,
        gap_end: float,
        donor: Any,
    ) -> list[Any]:
        nonlocal insertion_index
        span = float(gap_end) - float(gap_start)
        if span <= max_gap + 1e-9:
            return []
        insert_duration = min(fill_duration, max(1.0, span / 2.0))
        needed = max(
            1,
            int(
                math.ceil(
                    (span - max_gap) / (max_gap + insert_duration) - 1e-9
                )
            ),
        )
        while (
            needed > 1
            and needed * insert_duration + (needed + 1) * min_gap
            > span + 1e-9
        ):
            needed -= 1
        spacing = (span - needed * insert_duration) / float(needed + 1)
        if spacing < min_gap - 1e-9:
            insert_duration = max(
                0.5,
                (span - (needed + 1) * min_gap) / max(1, needed),
            )
            spacing = (span - needed * insert_duration) / float(needed + 1)
        spacing = min(max_gap, max(0.0, spacing))
        placements: list[tuple[float, float]] = []
        cursor = float(gap_start) + spacing
        for _ in range(needed):
            end = min(float(gap_end), cursor + insert_duration)
            if end > cursor + 1e-6:
                placements.append((cursor, end))
            cursor = end + spacing
        if blocked_ranges and any(
            _overlaps_blocked(left, right) for left, right in placements
        ):
            placements = _place_fills_in_free_ranges(
                gap_start=float(gap_start),
                gap_end=float(gap_end),
                needed=needed,
                fill_duration=insert_duration,
                min_gap=min_gap,
                max_gap=max_gap,
                blocked_ranges=blocked_ranges,
            )
        filled_slots: list[Any] = []
        for inserted_start, inserted_end in placements:
            filled_slots.append(
                _spacing_fill_slot(
                    donor,
                    inserted_start,
                    inserted_end,
                    insertion_index,
                    coverage_mode=normalized_mode,
                )
            )
            insertion_index += 1
        return filled_slots

    if result:
        leading_gap = float(result[0].start_sec)
        if leading_gap > max_gap + 1e-9:
            leading_fills = _fill_standard_gap(0.0, leading_gap, result[0])
            if leading_fills:
                result = [*leading_fills, *result]
        result.sort(key=lambda item: float(item.start_sec))
    # Re-absorb any tiny gaps introduced by rounding/insertions.
    final: list[Any] = []
    for slot in result:
        if final:
            previous = final[-1]
            gap = float(slot.start_sec) - float(previous.end_sec)
            if (
                preserve_below - 1e-9 <= gap < min_gap - 1e-9
                and gap > 0.0
            ):
                final[-1] = _interval_slot_update(
                    previous,
                    float(previous.start_sec),
                    float(slot.start_sec),
                )
        final.append(slot)
    return sorted(final, key=lambda item: float(item.start_sec))


def _occupancy_blocked_ranges(
    occupancy: Any,
) -> list[tuple[float, float]]:
    if occupancy is None:
        return []
    ranges: list[tuple[float, float]] = []
    windows = getattr(occupancy, "windows", None)
    if windows is None and isinstance(occupancy, Mapping):
        windows = occupancy.get("windows")
    if isinstance(windows, Sequence):
        for window in windows:
            if isinstance(window, Mapping):
                start = window.get("start_sec")
                end = window.get("end_sec")
            else:
                start = getattr(window, "start_sec", None)
                end = getattr(window, "end_sec", None)
            try:
                start_value = float(start)
                end_value = float(end)
            except (TypeError, ValueError):
                continue
            if end_value > start_value:
                ranges.append((start_value, end_value))
    return ranges


def _validate_suggest_slots_bounds(
    transcript: EditedTranscript,
    *,
    max_slots: int,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    density_sec: float,
    pre_roll_sec: float,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> tuple[float, float, float, float] | None:
    if max_slots < 0:
        raise ValueError("invalid_max_slots")
    if not math.isfinite(float(min_gap_sec)) or min_gap_sec < 0:
        raise ValueError("invalid_min_gap")
    if (
        not math.isfinite(float(slot_duration_sec))
        or slot_duration_sec <= 0
    ):
        raise ValueError("invalid_slot_duration")
    if (
        not math.isfinite(float(skip_initial_sec))
        or skip_initial_sec < 0
    ):
        raise ValueError("invalid_skip_initial")
    if not math.isfinite(float(density_sec)) or density_sec <= 0:
        raise ValueError("invalid_density")
    raw_pre_roll = float(pre_roll_sec)
    if not math.isfinite(raw_pre_roll):
        raise ValueError("invalid_pre_roll")
    pre_roll = max(0.0, min(MAX_ANCHOR_LEAD_SEC, raw_pre_roll))
    min_duration = float(min_slot_duration_sec)
    max_duration = float(max_slot_duration_sec)
    if (
        not math.isfinite(min_duration)
        or not math.isfinite(max_duration)
        or min_duration < 0
        or max_duration <= 0
        or max_duration < min_duration
    ):
        raise ValueError("invalid_slot_duration_bounds")
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return None
    return (
        duration,
        pre_roll,
        min_slot_duration_sec,
        max_slot_duration_sec,
    )


def _normalize_coverage_mode(coverage_mode: str | None) -> str:
    normalized = (
        str(coverage_mode or "sparse").strip().lower().replace("-", "_")
    )
    if normalized in {"full", "full_coverage", "fullcover"}:
        normalized = "full_cover"
    if normalized not in {"off", "sparse", "dense", "full_cover"}:
        raise ValueError("invalid_coverage_mode")
    return normalized


def _dense_coverage_slots(
    transcript: EditedTranscript,
    *,
    duration: float,
    density_sec: float,
    slots_per_45s: int,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    max_slots: int,
    min_gap_sec: float,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None,
    occupancy: Any,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    dense_slots = _dense_slots(
        transcript,
        density_sec=density_sec,
        slots_per_45s=max(1, int(slots_per_45s)),
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        index=index,
    )
    dense_slots = _drop_screen_slots(
        dense_slots,
        scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
    )
    dense_slots = _drop_occupancy_slots(dense_slots, occupancy)
    dense_slots = _filter_min_slot_duration(dense_slots, duration)
    dense_slots = _truncate_balanced(dense_slots, max_slots)
    blocked_ranges = list(_occupancy_blocked_ranges(occupancy))
    if avoid_screen_recording:
        blocked_ranges.extend(_screen_windows(scene_map))
    return enforce_broll_spacing(
        dense_slots,
        duration,
        max_gap_sec=35.0,
        min_gap_sec=max(3.0, float(min_gap_sec)),
        coverage_mode="standard",
        blocked_ranges=blocked_ranges or None,
    )


def _paired_coverage_slots(
    transcript: EditedTranscript,
    *,
    duration: float,
    density_sec: float,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    max_slots: int,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None,
    occupancy: Any,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    slots = _paired_slots(
        transcript,
        duration=duration,
        density_sec=density_sec,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
        index=index,
    )
    slots = _drop_screen_slots(
        slots,
        scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
    )
    slots = _drop_occupancy_slots(slots, occupancy)
    slots = _filter_min_slot_duration(slots, duration)
    slots = _fill_paired_window_slots(
        transcript,
        slots,
        duration=duration,
        density_sec=density_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        occupancy=occupancy,
        warnings_out=warnings_out,
        index=index,
    )
    slots = _postprocess_sparse_pair_slots(
        slots,
        duration=duration,
        density_sec=density_sec,
        scene_map=scene_map,
        occupancy=occupancy,
        min_gap_sec=min_gap_sec,
    )
    slots = _truncate_balanced(slots, max_slots)
    blocked_ranges = list(_occupancy_blocked_ranges(occupancy))
    if avoid_screen_recording:
        blocked_ranges.extend(_screen_windows(scene_map))
    return enforce_broll_spacing(
        slots,
        duration,
        max_gap_sec=35.0,
        min_gap_sec=max(3.0, float(min_gap_sec)),
        coverage_mode="standard",
        blocked_ranges=blocked_ranges or None,
    )


def _legacy_coverage_slots(
    transcript: EditedTranscript,
    *,
    duration: float,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    max_slots: int,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None,
    occupancy: Any,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    legacy = _legacy_slots(
        transcript,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        index=index,
    )
    legacy = _drop_screen_slots(
        legacy,
        scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
    )
    legacy = _drop_occupancy_slots(legacy, occupancy)
    legacy = _filter_min_slot_duration(legacy, duration)
    blocked_ranges = list(_occupancy_blocked_ranges(occupancy))
    if avoid_screen_recording:
        blocked_ranges.extend(_screen_windows(scene_map))
    return enforce_broll_spacing(
        legacy,
        duration,
        max_gap_sec=35.0,
        min_gap_sec=max(3.0, float(min_gap_sec)),
        coverage_mode="standard",
        blocked_ranges=blocked_ranges or None,
    )


def _dispatch_coverage_slots(
    transcript: EditedTranscript,
    *,
    coverage_mode: str,
    duration: float,
    density_sec: float,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    max_slots: int,
    pair_video_and_image: bool,
    slots_per_45s: int,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None,
    occupancy: Any,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    if coverage_mode == "off":
        return []
    active = index if index is not None else _TranscriptIndex(transcript)
    if coverage_mode == "full_cover":
        return _full_cover_slots(
            transcript,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            index=active,
        )
    if coverage_mode == "dense":
        return _dense_coverage_slots(
            transcript,
            duration=duration,
            density_sec=density_sec,
            slots_per_45s=slots_per_45s,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            max_slots=max_slots,
            min_gap_sec=min_gap_sec,
            scene_map=scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
            occupancy=occupancy,
            index=active,
        )
    if pair_video_and_image:
        return _paired_coverage_slots(
            transcript,
            duration=duration,
            density_sec=density_sec,
            min_gap_sec=min_gap_sec,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            max_slots=max_slots,
            scene_map=scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
            occupancy=occupancy,
            index=active,
        )
    return _legacy_coverage_slots(
        transcript,
        duration=duration,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        max_slots=max_slots,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
        occupancy=occupancy,
        index=active,
    )


def suggest_broll_slots(
    transcript: EditedTranscript,
    *,
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    skip_initial_sec: float = 2.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    scene_map: SceneMap | None = None,
    avoid_screen_recording: bool = True,
    warnings_out: list[str] | None = None,
    occupancy: Any = None,
    coverage_mode: str = "sparse",
    slots_per_45s: int = 2,
) -> list[BrollSlotSuggestion]:
    """Suggest deterministic B-roll windows from edited sentences.

    With ``pair_video_and_image=True`` (default) every ``density_sec``
    window yields one ``video`` slot in its first half and one ``image``
    slot in its second half, guaranteeing at least that density.
    ``max_slots=0`` means unlimited (density-based); a positive value
    truncates keeping video/image balance.
    """
    bounds = _validate_suggest_slots_bounds(
        transcript,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        density_sec=density_sec,
        pre_roll_sec=pre_roll_sec,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    if bounds is None:
        return []
    duration, pre_roll_sec, min_slot_duration_sec, max_slot_duration_sec = bounds
    return _dispatch_coverage_slots(
        transcript,
        coverage_mode=_normalize_coverage_mode(coverage_mode),
        duration=duration,
        density_sec=density_sec,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        max_slots=max_slots,
        pair_video_and_image=pair_video_and_image,
        slots_per_45s=slots_per_45s,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
        occupancy=occupancy,
    )


def _dense_slots(
    transcript: EditedTranscript,
    *,
    density_sec: float,
    slots_per_45s: int,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    """2-3 slots of min..max seconds per density window."""
    active = index if index is not None else _TranscriptIndex(transcript)
    duration = float(transcript.edited_duration_sec)
    parts_n = max(1, min(4, int(slots_per_45s)))
    mid_duration = (min_slot_duration_sec + max_slot_duration_sec) / 2.0
    slots: list[BrollSlotSuggestion] = []
    window_start = 0.0
    window_index = 0
    while window_start < duration - 1e-9:
        window_end = min(duration, window_start + density_sec)
        window_len = window_end - window_start
        effective_parts = max(
            1,
            min(
                parts_n,
                int(window_len // max(1.0, min_slot_duration_sec)),
            ),
        )
        part_len = window_len / effective_parts
        for part in range(effective_parts):
            part_start = window_start + part * part_len
            part_end = window_start + (part + 1) * part_len
            kind: BrollKind = (
                "video" if (window_index * effective_parts + part) % 2 == 0 else "image"
            )
            motion = _MOTIONS[(window_index * effective_parts + part) % len(_MOTIONS)]
            slot = _best_slot_in_half(
                transcript,
                half_start=part_start,
                half_end=part_end,
                kind=kind,
                motion=motion,
                slot_duration_sec=mid_duration,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                window_index=window_index,
                index=active,
            )
            if slot is None:
                slot = _anchor_slot(
                    transcript,
                    half_start=part_start,
                    half_end=part_end,
                    kind=kind,
                    motion=motion,
                    slot_duration_sec=mid_duration,
                    skip_initial_sec=skip_initial_sec,
                    pre_roll_sec=pre_roll_sec,
                    variable_pacing=variable_pacing,
                    min_slot_duration_sec=min_slot_duration_sec,
                    max_slot_duration_sec=max_slot_duration_sec,
                    window_index=window_index,
                    index=active,
                )
            if slot is None:
                continue
            if slot.end_sec - slot.start_sec < min_slot_duration_sec - 1e-9:
                new_start = max(
                    part_start,
                    min(
                        slot.start_sec,
                        part_end - min_slot_duration_sec,
                    ),
                )
                new_end = min(part_end, new_start + min_slot_duration_sec)
                rounded_start = round(float(new_start), 6)
                rounded_end = round(float(new_end), 6)
                updated_anchor_sec = (
                    min(
                        max(
                            float(slot.anchor_word_sec),
                            rounded_start,
                        ),
                        rounded_end,
                    )
                    if slot.anchor_word
                    else float(slot.anchor_word_sec)
                )
                slot = slot.model_copy(
                    update={
                        "start_sec": rounded_start,
                        "end_sec": rounded_end,
                        "anchor_word_sec": updated_anchor_sec,
                        "anchor_lead_sec": _anchor_lead_for(
                            slot.anchor_word,
                            updated_anchor_sec,
                            rounded_start,
                        ),
                    }
                )
            if slot.end_sec <= slot.start_sec:
                continue
            slots.append(slot)
        window_start = window_end
        window_index += 1
    return sorted(slots, key=lambda item: item.start_sec)


def _sentence_at(
    transcript: EditedTranscript,
    at_sec: float,
    index: _TranscriptIndex | None = None,
) -> EditedSentence | None:
    active = index if index is not None else _TranscriptIndex(transcript)
    return active.sentence_at(at_sec)


def _full_cover_slots(
    transcript: EditedTranscript,
    *,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    index: _TranscriptIndex | None = None,
) -> list[BrollSlotSuggestion]:
    """Contiguous 100% coverage with 6.0 s target (5.0–7.5 s), zero gaps."""
    if (
        not math.isfinite(float(min_slot_duration_sec))
        or not math.isfinite(float(max_slot_duration_sec))
        or min_slot_duration_sec < 0
        or max_slot_duration_sec <= 0
        or max_slot_duration_sec < min_slot_duration_sec
    ):
        raise ValueError("invalid_slot_duration_bounds")
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    active = index if index is not None else _TranscriptIndex(transcript)
    boundaries = _full_coverage_boundaries(duration)
    slots: list[BrollSlotSuggestion] = []
    cursor = 0.0
    for index, (block_start, block_end) in enumerate(boundaries):
        if block_end <= cursor + 1e-9:
            raise ValueError("invalid_slot_duration_bounds")
        cursor = block_end
        kind: BrollKind = "video" if index % 2 == 0 else "image"
        motion = _MOTIONS[index % len(_MOTIONS)]
        midpoint = (block_start + block_end) / 2.0
        sentence = _sentence_at(transcript, midpoint, index=active)
        if sentence is not None:
            anchor_word, anchor_sec, covered = _anchor_fields(
                transcript,
                sentence,
                block_start,
                block_end,
                index=active,
            )
            text = _sentence_text(sentence)
            score, terms, signals = active.score(sentence)
        else:
            anchor_word, anchor_sec, covered = "", midpoint, ""
            text = _covered_text(
                transcript,
                block_start,
                block_end,
                index=active,
            )
            terms = _content_terms(text)
            score, signals = 0.5, ["full_cover"]
        slot = _make_slot(
            start=block_start,
            end=block_end,
            kind=kind,
            motion=motion,
            text=text,
            terms=terms,
            score=score,
            signals=signals,
            anchor_word=anchor_word,
            anchor_word_sec=anchor_sec,
            covered_text=covered,
            window_index=index,
        )
        slots.append(
            slot.model_copy(update={"transition": "cut"})
        )
    return slots
