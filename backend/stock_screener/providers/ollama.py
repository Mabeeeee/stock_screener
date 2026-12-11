"""Modèle local servi par Ollama (`ollama serve`), pour le développement : aucun coût d'API.

- `POST /api/chat` en flux : une ligne JSON par morceau (`message.thinking` pendant le
  raisonnement, `message.content` pour la réponse, `done: true` à la fin) ;
- contexte élargi (`num_ctx`, 32k par défaut : sans lui, Ollama coupe le début du prompt sans
  prévenir) et température basse (réponses factuelles et stables) ;
- `keep_alive` : le modèle reste chargé entre deux questions ; le début du prompt (consigne et
  dossier, identiques d'une question à l'autre) est réutilisé par Ollama ;
- **réflexion** : demandée seulement si le modèle sait réfléchir (`capabilities` de
  `/api/show`). Un modèle « thinking » (qwen3:30b, version 2507) réfléchit toujours, même
  avec `think: false` : sa réflexion arriverait alors mêlée à la réponse. Pour lui, on
  demande donc toujours `think: true`, ce qui la sépare (champ `message.thinking`).

Voir docs/ia.md.
"""

import json
from collections.abc import Iterator

from stock_screener import config
from stock_screener.providers.llm import Chunk, LLMError, LLMStatus, Message

CONNECT_TIMEOUT_S = 5.0
# Premier morceau : chargement du modèle en mémoire (~20 s) et lecture d'un long dossier
READ_TIMEOUT_S = 300.0
KEEP_ALIVE = "15m"


class Ollama:
    name = "ollama"

    def __init__(
        self,
        model: str = config.LLM_MODEL,
        host: str = config.OLLAMA_HOST,
        context: int = config.LLM_CONTEXT,
        temperature: float = config.LLM_TEMPERATURE,
        transport=None,  # httpx.BaseTransport simulé en test
    ):
        self.model = model
        self.host = host.rstrip("/")
        self.context = context
        self.temperature = temperature
        self._transport = transport
        self._thinking: bool | None = None  # le modèle sait-il réfléchir ? (lu une fois)

    def _client(self):
        import httpx

        timeout = httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
        return httpx.Client(base_url=self.host, timeout=timeout, transport=self._transport)

    def status(self) -> LLMStatus:
        import httpx

        try:
            with self._client() as client:
                response = client.get("/api/tags", timeout=CONNECT_TIMEOUT_S)
                response.raise_for_status()
                models = {m.get("name") for m in response.json().get("models", [])}
        except (httpx.HTTPError, ValueError):
            return LLMStatus(
                False,
                False,
                f"Ollama ne répond pas sur {self.host} : lance l'application Ollama "
                "ou `ollama serve`.",
            )
        wanted = {self.model, f"{self.model}:latest"}
        if not models & wanted:
            return LLMStatus(
                True, False, f"Modèle {self.model} absent : `ollama pull {self.model}`."
            )
        return LLMStatus(True, True, None)

    def supports_thinking(self) -> bool:
        """Capacité « thinking » du modèle ; False si Ollama ne répond pas (lu une fois)."""
        import httpx

        if self._thinking is None:
            try:
                with self._client() as client:
                    response = client.post(
                        "/api/show", json={"model": self.model}, timeout=CONNECT_TIMEOUT_S
                    )
                    response.raise_for_status()
                    self._thinking = "thinking" in (response.json().get("capabilities") or [])
            except (httpx.HTTPError, ValueError):
                return False
        return self._thinking

    def chat(self, messages: list[Message]) -> Iterator[Chunk]:
        import httpx

        # Un modèle qui sait réfléchir le fait souvent de toute façon : on sépare toujours
        # sa réflexion de la réponse (voir le docstring du module).
        body = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "think": self.supports_thinking(),
            "keep_alive": KEEP_ALIVE,
            "options": {"num_ctx": self.context, "temperature": self.temperature},
        }
        try:
            with self._client() as client, client.stream("POST", "/api/chat", json=body) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise LLMError(_error_text(resp.text) or f"Ollama : erreur {resp.status_code}")
                for line in resp.iter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise LLMError(f"Ollama : {data['error']}")
                    message = data.get("message") or {}
                    if message.get("thinking"):
                        yield Chunk("thinking", message["thinking"])
                    if message.get("content"):
                        yield Chunk("text", message["content"])
                    if data.get("done"):
                        return
        except httpx.HTTPError as exc:
            raise LLMError(
                f"Ollama injoignable sur {self.host} ({exc.__class__.__name__})."
            ) from exc
        except json.JSONDecodeError as exc:
            raise LLMError("Réponse d'Ollama illisible.") from exc


def _error_text(body: str) -> str | None:
    try:
        error = json.loads(body).get("error")
    except (ValueError, AttributeError):
        return None
    return f"Ollama : {error}" if error else None
