"""Configuração central do PoC: chaves de API e parâmetros do modelo.

Nenhuma chave é hardcoded aqui -- tudo vem de variáveis de ambiente (via
poc/.env, que está no .gitignore). Isso permite trocar de provedor de IA sem
mexer no código: basta ajustar EXTRACTION_PROVIDER e as chaves correspondentes.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# Qual provedor usar para extração de texto/visão e reranking: "anthropic" ou "ollama".
EXTRACTION_PROVIDER = os.getenv("EXTRACTION_PROVIDER", "anthropic").strip().lower()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5")

# Ollama Cloud (https://ollama.com) -- os nomes de modelo variam por catálogo/conta;
# confirme os tags disponíveis na sua conta e ajuste no .env se necessário.
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "https://ollama.com").rstrip("/")
OLLAMA_CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:397b")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:397b")
# Modelo Kimi (Moonshot) na Ollama Cloud, oferecido como alternativa de chat no
# app (extração de texto, conferência e ranking). É só chat -- a extração de
# imagem continua no OLLAMA_VISION_MODEL. Confirme o tag exato na sua conta com
# GET /api/tags e ajuste aqui se necessário.
OLLAMA_KIMI_MODEL = os.getenv("OLLAMA_KIMI_MODEL", "kimi-k3:cloud")

# A Ollama Cloud (endpoint acima) não autoriza /api/embed com chave de API --
# só /api/chat para os modelos de nuvem (confirmado testando a chave real:
# /api/embed responde 401 para qualquer modelo, chave ou host). Embeddings
# rodam contra uma instância local do Ollama (sem chave), onde o modelo BGE-M3
# precisa estar "pullado": `ollama pull bge-m3`.
OLLAMA_EMBED_HOST = os.getenv("OLLAMA_EMBED_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")


def require_api_key() -> str:
    """Garante que a chave da Anthropic está configurada antes de uma chamada real."""
    if not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY não configurada. Copie poc/.env.example para poc/.env "
            "e preencha com sua chave antes de rodar chamadas reais à API."
        )
    return ANTHROPIC_API_KEY


def require_ollama_key() -> str:
    """Garante que a chave da Ollama Cloud está configurada antes de uma chamada real."""
    if not OLLAMA_API_KEY:
        raise RuntimeError(
            "OLLAMA_API_KEY não configurada. Copie poc/.env.example para poc/.env "
            "e preencha com sua chave da Ollama Cloud (https://ollama.com/settings/keys)."
        )
    return OLLAMA_API_KEY
