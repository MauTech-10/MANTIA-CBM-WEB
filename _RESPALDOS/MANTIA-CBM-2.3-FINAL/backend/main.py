from typing import Literal

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

app = FastAPI(title="MANTIA-CBM")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
MODEL = "mantia-cbm"


@app.get("/api/status")
def status():
    try:
        result = requests.get("http://localhost:11434/api/tags", timeout=2)
        result.raise_for_status()
        models = result.json()["models"]
        available = isinstance(models, list) and any(
            isinstance(item, dict) and item.get("name") in (MODEL, f"{MODEL}:latest")
            for item in models
        )
    except (requests.RequestException, KeyError, TypeError, ValueError):
        available = False
    return {"model": MODEL, "available": available}


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str

    @field_validator("content")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El mensaje debe contener texto.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1, description="Historial en orden, incluida la nueva consulta.")

    @field_validator("messages")
    @classmethod
    def require_user_turn(cls, messages: list[Message]) -> list[Message]:
        if messages[-1].role != "user":
            raise ValueError("El último mensaje debe ser del usuario.")
        return messages


class ChatResponse(BaseModel):
    message: Message


@app.post("/api/chat", response_model=ChatResponse)
def chat(body: ChatRequest):
    try:
        result = requests.post(
            "http://localhost:11434/api/chat",
            json={"model": MODEL, "messages": [m.model_dump() for m in body.messages], "stream": False},
            timeout=(2, 240),
        )
        result.raise_for_status()
    except requests.Timeout as exc:
        raise HTTPException(504, "Ollama tardó demasiado en responder.") from exc
    except requests.ConnectionError as exc:
        raise HTTPException(503, "No se pudo conectar con Ollama.") from exc
    except requests.RequestException as exc:
        raise HTTPException(502, "Ollama no pudo procesar la consulta.") from exc

    try:
        content = result.json()["message"]["content"]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Respuesta de Ollama no válida.") from exc
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(502, "Ollama devolvió una respuesta sin texto.")
    return ChatResponse(message=Message(role="assistant", content=content))
