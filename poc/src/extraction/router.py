"""Escolhe o provedor de extração (Anthropic ou Ollama).

Ponto único de decisão "qual provedor usar": `main.py`, o pipeline e o app
Streamlit passam por aqui em vez de importar `text_parser` / `vision_ocr` /
`ollama_client` diretamente. O provedor vem de EXTRACTION_PROVIDER (.env) por
padrão, mas pode ser sobreposto por chamada via o argumento `provider` -- é
assim que o app Streamlit deixa o usuário escolher na tela sem mexer no .env.
"""

from __future__ import annotations

from pathlib import Path

from ..config import EXTRACTION_PROVIDER
from ..models import PatientInfo, ProcedureRequest


def _is_ollama(provider: str | None) -> bool:
    return (provider or EXTRACTION_PROVIDER) == "ollama"


def extract_patient_info_from_text(
    protocol_free_text: str, provider: str | None = None, chat_model: str | None = None
) -> PatientInfo:
    if _is_ollama(provider):
        from . import ollama_client as impl

        return impl.extract_patient_info_from_text(protocol_free_text, chat_model=chat_model)
    from . import text_parser as impl

    return impl.extract_patient_info_from_text(protocol_free_text)


def extract_guide_from_image(image_path: str | Path, provider: str | None = None) -> ProcedureRequest:
    if _is_ollama(provider):
        from . import ollama_client as impl
    else:
        from . import vision_ocr as impl
    return impl.extract_guide_from_image(image_path)


def extract_procedure_from_text(
    guide_text: str, provider: str | None = None, chat_model: str | None = None
) -> ProcedureRequest:
    if _is_ollama(provider):
        from . import ollama_client as impl

        return impl.extract_procedure_from_text(guide_text, chat_model=chat_model)
    from . import text_parser as impl

    return impl.extract_procedure_from_text(guide_text)
