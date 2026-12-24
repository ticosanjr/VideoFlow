"""Deterministic B-roll slot suggestion from an edited transcript."""

from __future__ import annotations

import math
import re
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
    "água",
    "agua",
    "animal",
    "árvore",
    "arvore",
    "avião",
    "aviao",
    "barco",
    "bicicleta",
    "café",
    "cafe",
    "carro",
    "casa",
    "cachorro",
    "celular",
    "céu",
    "ceu",
    "chuva",
    "cidade",
    "comida",
    "computador",
    "corrida",
    "criança",
    "crianca",
    "dados",
    "dia",
    "dinheiro",
    "escritório",
    "escritorio",
    "esporte",
    "estrada",
    "floresta",
    "fogo",
    "gato",
    "gráfico",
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
    "música",
    "musica",
    "neve",
    "noite",
    "oceano",
    "parque",
    "pessoa",
    "pessoas",
    "praia",
    "prédio",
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
    visual = [term for term in terms if term in _VISUAL_TERMS]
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


_fold = fold_text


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


def _clean_token(word: str) -> str:
    return word.strip(".,;:!?\"'()[]{}")


_TECH_ACRONYMS = {"ia", "ai", "api", "gpu", "llm", "sql", "svg", "cli"}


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
        if word.word.casefold() in _STOPWORDS:
            continue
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
) -> str:
    words: list[str] = []
    for sentence in transcript.sentences:
        if sentence.edited_end_sec <= start or sentence.edited_start_sec >= end:
            continue
        for word in sentence.words:
            if word.edited_start_sec < end and word.edited_end_sec > start:
                words.append(word.word)
    return " ".join(words)


def _anchor_fields(
    transcript: EditedTranscript,
    sentence: EditedSentence,
    start: float,
    end: float,
) -> tuple[str, float, str]:
    covered = _covered_text(transcript, start, end)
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
    for sentence_item in transcript.sentences:
        if (
            sentence_item.edited_end_sec <= start
            or sentence_item.edited_start_sec >= end
        ):
            continue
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
    "café": "coffee",
    "carro": "car",
    "carros": "cars",
    "casa": "house",
    "cachorro": "dog",
    "celular": "smartphone",
    "ceu": "sky",
    "céu": "sky",
    "chuva": "rain",
    "cidade": "city",
    "codigo": "code",
    "comida": "food",
    "computador": "computer",
    "corrida": "running",
    "crianca": "child",
    "criança": "child",
    "dados": "data",
    "dia": "person working desk morning laptop",
    "manha": "person working desk morning laptop",
    "manhã": "person working desk morning laptop",
    "dinheiro": "money",
    "drone": "drone",
    "equipe": "team",
    "escritorio": "office",
    "escritório": "office",
    "esporte": "sport",
    "estrada": "road",
    "floresta": "forest",
    "fogo": "fire",
    "gato": "cat",
    "grafico": "chart",
    "gráfico": "chart",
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
    "música": "music",
    "neve": "snow",
    "notebook": "laptop",
    "noite": "night",
    "oceano": "ocean",
    "parque": "park",
    "pessoa": "person",
    "pessoas": "people",
    "praia": "beach",
    "predio": "building",
    "prédio": "building",
    "programacao": "programming",
    "robo": "robot",
    "robô": "robot",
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
) -> BrollSlotSuggestion | None:
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    best: tuple[float, EditedSentence, list[str], list[str]] | None = None
    fallback: tuple[float, EditedSentence, list[str], list[str]] | None = None
    for sentence in transcript.sentences:
        if sentence.edited_end_sec <= allow_start:
            continue
        if sentence.edited_start_sec >= half_end:
            continue
        score, terms, signals = _score(sentence)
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
    sentence_floor = float(sentence.edited_start_sec)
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
        start = _clamp_start(
            max(sentence_floor, lower_bound),
            half_start=lower_bound,
            half_end=half_end,
            slot_duration_sec=slot_duration_sec,
        )
    effective = _effective_slot_duration(
        start,
        anchor,
        slot_duration_sec=slot_duration_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    end = min(half_end, start + effective)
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
    if float(transcript.edited_duration_sec) >= 2.0 and end - start < 2.0 - 1e-9:
        return None
    if anchor_word and anchor_sec_value is not None:
        covered = _covered_text(transcript, start, end)
    else:
        anchor_word, anchor_sec_value, covered = _anchor_fields(transcript, sentence, start, end)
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
        anchor_word_sec=(
            float(anchor_sec_value) if anchor_sec_value is not None else (start + end) / 2.0
        ),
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
) -> BrollSlotSuggestion | None:
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    if half_end <= allow_start:
        return None
    center = (half_start + half_end) / 2.0
    overlapping = [
        sentence
        for sentence in transcript.sentences
        if sentence.edited_start_sec <= center < sentence.edited_end_sec
    ]
    sentence = overlapping[0] if overlapping else None
    anchor = _pick_anchor_word(sentence, window=(allow_start, half_end)) if sentence else None
    sentence_floor = float(sentence.edited_start_sec) if sentence is not None else allow_start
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
        start = _clamp_start(
            max(center - slot_duration_sec / 2.0, lower_bound),
            half_start=lower_bound,
            half_end=half_end,
            slot_duration_sec=slot_duration_sec,
        )
    effective = _effective_slot_duration(
        start,
        anchor,
        slot_duration_sec=slot_duration_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    end = min(half_end, start + effective)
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
    if float(transcript.edited_duration_sec) >= 2.0 and end - start < 2.0 - 1e-9:
        return None
    text = _sentence_text(sentence) if sentence else ""
    terms = _content_terms(text)
    if anchor_word and anchor_sec_value is not None:
        covered = _covered_text(transcript, start, end)
    elif sentence is not None:
        anchor_word, anchor_sec_value, covered = _anchor_fields(transcript, sentence, start, end)
    else:
        anchor_word, anchor_sec_value, covered = "", center, ""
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
        anchor_word_sec=(float(anchor_sec_value) if anchor_sec_value is not None else center),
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
) -> list[BrollSlotSuggestion]:
    paired: list[BrollSlotSuggestion] = []
    screen_windows = _screen_windows(scene_map) if avoid_screen_recording else []
    for window, (window_start, window_end) in enumerate(
        _window_bounds(duration, density_sec)
    ):
        midpoint = (window_start + window_end) / 2.0
        halves: list[tuple[BrollKind, float, float, KenBurnsMotion]] = [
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
        _avoid_start: float | None = None
        for kind, half_start, half_end, motion in halves:
            slot = _best_slot_in_half(
                transcript,
                avoid_sentence_start=_avoid_start,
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
                window_index=window * 2 + (0 if kind == "video" else 1),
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
                    window_index=window * 2 + (0 if kind == "video" else 1),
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
                # Shift inside the same density window: search the
                # free (non-screen, unoccupied) sub-intervals before
                # giving up on this half's slot.
                occupied = [
                    (float(item.start_sec), float(item.end_sec))
                    for item in paired
                    if item.end_sec > window_start and item.start_sec < window_end
                ]
                replacement: BrollSlotSuggestion | None = None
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
                        avoid_sentence_start=_avoid_start,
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
                        window_index=window,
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
                            window_index=window,
                        )
                    if replacement is not None and not _hits_windows(
                        float(replacement.start_sec),
                        float(replacement.end_sec),
                        screen_windows,
                    ):
                        break
                    replacement = None
                slot = replacement
                if slot is None and warnings_out is not None:
                    _warning = "broll_skipped_screen_recording_windows"
                    if _warning not in warnings_out:
                        warnings_out.append(_warning)
            if slot is None:
                continue
            if kind == "video":
                _anchor_sentence = _sentence_at(transcript, float(slot.anchor_word_sec))
                if _anchor_sentence is not None:
                    _avoid_start = float(_anchor_sentence.edited_start_sec)
            if paired:
                previous = paired[-1]
                distance = _interval_distance(
                    previous.start_sec,
                    previous.end_sec,
                    slot.start_sec,
                    slot.end_sec,
                )
                if distance < min_gap_sec:
                    shifted_start = previous.end_sec + min_gap_sec
                    shifted_end = shifted_start + (slot.end_sec - slot.start_sec)
                    if shifted_end <= half_end:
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
                        slot = slot.model_copy(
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
                                    transcript, shifted_start, shifted_end
                                ),
                            }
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
) -> list[BrollSlotSuggestion]:
    duration = transcript.edited_duration_sec
    candidates: list[BrollSlotSuggestion] = []
    for sentence in transcript.sentences:
        if sentence.edited_start_sec < skip_initial_sec:
            continue
        allow_start = max(float(sentence.edited_start_sec), float(skip_initial_sec))
        anchor = _pick_anchor_word(sentence, window=(allow_start, duration))
        sentence_floor = float(sentence.edited_start_sec)
        lower_bound = max(allow_start, sentence_floor)
        anchor_word = ""
        anchor_sec_value: float | None = None
        if anchor is not None:
            anchor_word = anchor.word
            anchor_sec_value = min(
                max(float(anchor.edited_start_sec), allow_start),
                duration,
            )
            start = max(
                lower_bound,
                round(anchor_sec_value - pre_roll_sec, 3),
            )
        else:
            start = min(max(lower_bound, sentence_floor), duration)
        effective = _effective_slot_duration(
            start,
            anchor,
            slot_duration_sec=slot_duration_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
        )
        end = min(duration, start + effective)
        if end <= start:
            continue
        text = _sentence_text(sentence)
        score, terms, signals = _score(sentence)
        kind = "video" if "visual_term" in signals or score >= 3.0 else "image"
        if anchor_word and anchor_sec_value is not None:
            covered = _covered_text(transcript, start, end)
        else:
            anchor_word, anchor_sec_value, covered = _anchor_fields(
                transcript, sentence, start, end
            )
        anchor_sec = (
            float(anchor_sec_value) if anchor_sec_value is not None else (start + end) / 2.0
        )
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
) -> BrollSlotSuggestion:
    sentence = _sentence_at(transcript, (start + end) / 2.0)
    if sentence is not None:
        text = _sentence_text(sentence)
        terms = _content_terms(text)
        score, _terms2, signals = _score(sentence)
        anchor_word, anchor_sec, covered = _anchor_fields(transcript, sentence, start, end)
    else:
        text = _covered_text(transcript, start, end)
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
) -> list[BrollSlotSuggestion]:
    """Second pass: close 1 video + 1 image per eligible window."""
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
            blockers = list(base_blockers)
            for existing in filled:
                blockers.append(
                    (
                        float(existing.start_sec) - fill_gap,
                        float(existing.end_sec) + fill_gap,
                    )
                )
            motion = _MOTIONS[(window_index * 2 + (0 if kind == "video" else 1)) % len(_MOTIONS)]
            chosen: BrollSlotSuggestion | None = None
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
                    )
                valid = (
                    slot is not None
                    and slot.end_sec - slot.start_sec >= required - 1e-9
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
                if not valid and slot is not None:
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
                    if span >= required - 1e-9:
                        forced = _forced_fill_slot(
                            transcript,
                            start=gap_start,
                            end=gap_start + span,
                            kind=kind,
                            motion=motion,
                            window_index=window_index,
                        )
                        if (
                            forced.end_sec - forced.start_sec >= required - 1e-9
                            and not _hits_windows(
                                float(forced.start_sec),
                                float(forced.end_sec),
                                base_blockers,
                            )
                        ):
                            slot = forced
                            valid = True
                if valid and slot is not None:
                    chosen = slot
                    break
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
    counter = max(1, int(start_index))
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
    if len(ordered) < 2:
        return ordered
    windows = _window_bounds(duration, density_sec)
    previous_kind: str | None = None
    for window_start, window_end in windows:
        indexes = [
            index
            for index, slot in enumerate(ordered)
            if window_start - 1e-9 <= slot.start_sec < window_end - 1e-9
        ]
        if not indexes:
            continue
        for offset, index in enumerate(indexes):
            expected = (
                "video"
                if previous_kind is None
                else ("image" if previous_kind == "video" else "video")
            )
            current = ordered[index]
            if current.recommended_kind == expected:
                previous_kind = expected
                continue
            swap_index = next(
                (
                    candidate_index
                    for candidate_index in indexes[offset + 1 :]
                    if ordered[candidate_index].recommended_kind == expected
                ),
                None,
            )
            if swap_index is not None:
                other = ordered[swap_index]
                ordered[index] = current.model_copy(
                    update={"recommended_kind": expected}
                )
                ordered[swap_index] = other.model_copy(
                    update={"recommended_kind": current.recommended_kind}
                )
                previous_kind = expected
            else:
                ordered[index] = current.model_copy(
                    update={"recommended_kind": expected}
                )
                previous_kind = expected
    return ordered


def _repair_sparse_min_gaps(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    blockers: list[tuple[float, float]],
    min_gap_sec: float,
) -> list[BrollSlotSuggestion]:
    required_gap = max(3.0, float(min_gap_sec))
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
        chosen: float | None = None
        while search <= limit + 1e-6:
            candidate_end = min(float(duration), search + slot_duration)
            if not _hits_windows(search, candidate_end, blockers):
                chosen = round(search, 6)
                break
            search = round(search + 0.25, 6)
        if chosen is None:
            continue
        ordered[index] = _slot_shift(current, chosen)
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
    # Stratified rhythm: keep the opening slot inside [12, 25] s
    # unless blockers (screen recording / occupancy) occupy that band.
    if duration >= 30.0:
        first = ordered[0]
        if not (12.0 - 1e-9 <= first.start_sec <= 25.0 + 1e-9):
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
    ordered = _repair_sparse_min_gaps(
        ordered,
        duration=duration,
        blockers=blockers,
        min_gap_sec=min_gap_sec,
    )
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
        if target_start + (float(current.end_sec) - float(current.start_sec)) > duration + 1e-6:
            continue
        shifted = _slot_shift(current, target_start)
        if _hits_windows(shifted.start_sec, shifted.end_sec, blockers):
            continue
        if target_start < float(previous.end_sec) + 0.8:
            continue
        ordered[index] = shifted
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
    if max_slots < 0:
        raise ValueError("invalid_max_slots")
    if slot_duration_sec <= 0:
        raise ValueError("invalid_slot_duration")
    if min_gap_sec < 0:
        raise ValueError("invalid_min_gap")
    if density_sec <= 0:
        raise ValueError("invalid_density")
    pre_roll_sec = max(0.0, min(MAX_ANCHOR_LEAD_SEC, float(pre_roll_sec)))
    if min_slot_duration_sec < 0 or max_slot_duration_sec < min_slot_duration_sec:
        raise ValueError("invalid_slot_duration_bounds")
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    normalized_coverage = (
        str(coverage_mode or "sparse").strip().lower().replace("-", "_")
    )
    if normalized_coverage in {"full", "full_coverage", "fullcover"}:
        normalized_coverage = "full_cover"
    coverage_mode = normalized_coverage
    if coverage_mode == "off":
        return []
    if coverage_mode == "full_cover":
        return _filter_min_slot_duration(
            _full_cover_slots(
                transcript,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
            ),
            duration,
        )
    if coverage_mode == "dense":
        dense_slots = _dense_slots(
            transcript,
            density_sec=density_sec,
            slots_per_45s=max(1, int(slots_per_45s)),
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
        )
        dense_slots = _drop_screen_slots(
            dense_slots,
            scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
        )
        dense_slots = _drop_occupancy_slots(dense_slots, occupancy)
        dense_slots = _filter_min_slot_duration(dense_slots, duration)
        return _truncate_balanced(dense_slots, max_slots)
    if pair_video_and_image:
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
        )
        slots = _postprocess_sparse_pair_slots(
            slots,
            duration=duration,
            density_sec=density_sec,
            scene_map=scene_map,
            occupancy=occupancy,
            min_gap_sec=min_gap_sec,
        )
        return _truncate_balanced(slots, max_slots)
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
    )
    legacy = _drop_screen_slots(
        legacy,
        scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
    )
    legacy = _drop_occupancy_slots(legacy, occupancy)
    return _filter_min_slot_duration(legacy, duration)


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
) -> list[BrollSlotSuggestion]:
    """2-3 slots of min..max seconds per density window."""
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
) -> EditedSentence | None:
    for sentence in transcript.sentences:
        if sentence.edited_start_sec <= at_sec < sentence.edited_end_sec:
            return sentence
    return None


def _full_cover_slots(
    transcript: EditedTranscript,
    *,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> list[BrollSlotSuggestion]:
    """Contiguous 100% coverage in min..max blocks (zero gaps)."""
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    target = min(
        max(
            (min_slot_duration_sec + max_slot_duration_sec) / 2.0,
            min_slot_duration_sec,
        ),
        max_slot_duration_sec,
    )
    boundaries = [0.0]
    cursor = 0.0
    sentence_starts = sorted(float(sentence.edited_start_sec) for sentence in transcript.sentences)
    while cursor < duration - 1e-9:
        remaining = duration - cursor
        if remaining <= max_slot_duration_sec:
            end = duration
        else:
            end = cursor + target
            snapped = [
                point
                for point in sentence_starts
                if abs(point - end) <= 1.0
                and point > cursor + min_slot_duration_sec * 0.5
                and point < cursor + max_slot_duration_sec
            ]
            if snapped:
                end = min(
                    snapped,
                    key=lambda point: abs(point - end),
                )
            if duration - end < 3.0:
                end = duration
            end = max(end, cursor + min_slot_duration_sec)
            end = min(end, cursor + max_slot_duration_sec)
            if duration - end < 3.0:
                end = duration
        boundaries.append(round(float(end), 6))
        cursor = float(end)
    slots: list[BrollSlotSuggestion] = []
    for index in range(len(boundaries) - 1):
        block_start = boundaries[index]
        block_end = boundaries[index + 1]
        if block_end <= block_start:
            continue
        kind: BrollKind = "video" if index % 2 == 0 else "image"
        motion = _MOTIONS[index % len(_MOTIONS)]
        midpoint = (block_start + block_end) / 2.0
        sentence = _sentence_at(transcript, midpoint)
        if sentence is not None:
            anchor_word, anchor_sec, covered = _anchor_fields(
                transcript, sentence, block_start, block_end
            )
            text = _sentence_text(sentence)
            terms = _content_terms(text)
            score, _terms2, signals = _score(sentence)
        else:
            anchor_word, anchor_sec, covered = "", midpoint, ""
            text = _covered_text(transcript, block_start, block_end)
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
        slots.append(slot.model_copy(update={"transition": "cut"}))
    return slots
