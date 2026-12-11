"""Interface `LLMProvider` : modèle de langage de l'analyse IA (Recherche avancée).

Le reste de l'application ne connaît que cette interface : passer du modèle local (Ollama,
`providers/ollama.py`) à une API (Claude) ne demande qu'une autre implémentation, passée à
`create_app(llm_provider=...)`. Voir docs/ia.md.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class Chunk:
    """Morceau de réponse en flux : raisonnement (mode réflexion) ou texte de la réponse."""

    kind: Literal["thinking", "text"]
    text: str


@dataclass(frozen=True)
class LLMStatus:
    reachable: bool  # le service répond
    model_ready: bool  # le modèle est installé
    detail: str | None  # quoi faire sinon (texte pour l'utilisateur)


class LLMError(RuntimeError):
    """Le modèle n'a pas répondu (service arrêté, modèle absent, réponse coupée…)."""


class LLMProvider(Protocol):
    name: str  # « ollama »
    model: str  # « qwen3:30b »

    def status(self) -> LLMStatus: ...

    def chat(self, messages: list[Message]) -> Iterator[Chunk]:
        """Réponse en flux, raisonnement compris si le modèle en produit. Lève `LLMError` si
        le modèle ne répond pas.

        Arrêter d'itérer (et fermer le générateur) interrompt la génération.
        """
        ...
