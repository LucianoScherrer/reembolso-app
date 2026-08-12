"""Extração estruturada do anexo (Guia SP/SADT) via Claude Vision.

Recebe o caminho de uma imagem (foto ou scan da guia) e devolve um
`ProcedureRequest` já tipado, sem a atendente precisar abrir e decifrar a
imagem manualmente.
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

import anthropic

from ..config import CLAUDE_MODEL, require_api_key
from ..models import ProcedureRequest
from ..net import with_retry

_SUPPORTED_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

_EXTRACTION_TOOL = {
    "name": "record_procedure_request",
    "description": (
        "Registra os dados estruturados extraídos de uma Guia de Serviço "
        "Profissional / SP-SADT (pedido médico de exame ou terapia)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "procedure_name": {"type": ["string", "null"]},
            "procedure_code": {
                "type": ["string", "null"],
                "description": "Código TUSS do procedimento, se legível",
            },
            "clinical_indication": {
                "type": ["string", "null"],
                "description": "CID ou indicação clínica informada na guia",
            },
            "requesting_professional": {"type": ["string", "null"]},
            "guide_validity_date": {"type": ["string", "null"]},
            "extraction_confidence": {
                "type": "number",
                "description": (
                    "Confiança de 0 a 1 na extração, considerando legibilidade da "
                    "imagem e ambiguidade dos campos"
                ),
            },
        },
        "required": ["extraction_confidence"],
    },
}

_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de guias médicas (SP-SADT) fotografadas ou "
    "escaneadas, muitas vezes com qualidade de imagem ruim. Use somente o que "
    "está legível na imagem -- nunca invente valores. Se um campo não estiver "
    "legível, retorne null para ele e reduza extraction_confidence de acordo. "
    "Responda exclusivamente via a ferramenta record_procedure_request."
)


def _encode_image(image_path: str | Path) -> tuple[str, str]:
    path = Path(image_path)
    media_type = _SUPPORTED_MEDIA_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path)[0]
    if not media_type:
        raise ValueError(f"Tipo de imagem não suportado: {path.suffix}")
    data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    return media_type, data


def extract_guide_from_image(image_path: str | Path) -> ProcedureRequest:
    """Extrai um `ProcedureRequest` a partir da foto/scan da guia via Claude Vision."""
    client = anthropic.Anthropic(api_key=require_api_key())
    media_type, image_b64 = _encode_image(image_path)

    response = with_retry(lambda: client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        tools=[_EXTRACTION_TOOL],
        tool_choice={"type": "tool", "name": "record_procedure_request"},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_b64,
                        },
                    },
                    {
                        "type": "text",
                        "text": "Extraia os dados desta guia SP-SADT.",
                    },
                ],
            }
        ],
    ))

    tool_call = next(
        block for block in response.content if block.type == "tool_use"
    )
    return ProcedureRequest.model_validate(tool_call.input)
