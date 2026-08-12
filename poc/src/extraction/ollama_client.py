"""Extração estruturada via Ollama Cloud (alternativa ao Claude).

Mesma ideia de `text_parser.py` e `vision_ocr.py`, mas usando o endpoint
/api/chat da Ollama Cloud com `format` como JSON Schema para forçar saída
tipada -- equivalente ao tool use da Anthropic, só que na API da Ollama.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import requests

from ..config import OLLAMA_CHAT_MODEL, OLLAMA_HOST, OLLAMA_VISION_MODEL, require_ollama_key
from ..models import PatientInfo, ProcedureRequest
from ..net import with_retry

_TIMEOUT_SECONDS = 120

_PATIENT_INFO_SCHEMA = {
    "type": "object",
    "properties": {
        "city": {"type": ["string", "null"]},
        "state": {"type": ["string", "null"]},
        "accepts_reimbursement": {"type": ["boolean", "null"]},
        "is_pregnant": {"type": ["boolean", "null"]},
        "is_urgent": {"type": "boolean"},
        "stated_deadline": {"type": ["string", "null"]},
        "medication_in_use": {"type": ["string", "null"]},
        "allergies": {"type": ["string", "null"]},
        "excluded_cities": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Cidades que o segurado explicitamente não pode ou não quer acessar "
                "(ex.: longe demais, sem condução). Lista vazia se nada foi dito."
            ),
        },
        "free_text_summary": {"type": "string"},
    },
    # Todas as chaves em "required" (mesmo as anuláveis) + additionalProperties
    # false -- sem isso, testamos e o modelo às vezes inventa nomes de campo
    # em português (ex.: "solicitacao_medicao") em vez de seguir o schema.
    "required": [
        "city", "state", "accepts_reimbursement", "is_pregnant", "is_urgent",
        "stated_deadline", "medication_in_use", "allergies", "excluded_cities",
        "free_text_summary",
    ],
    "additionalProperties": False,
}

_PROCEDURE_REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        "procedure_name": {"type": ["string", "null"]},
        "procedure_code": {"type": ["string", "null"]},
        "clinical_indication": {"type": ["string", "null"]},
        "requesting_professional": {"type": ["string", "null"]},
        "guide_validity_date": {"type": ["string", "null"]},
        "extraction_confidence": {"type": "number"},
    },
    "required": [
        "procedure_name", "procedure_code", "clinical_indication",
        "requesting_professional", "guide_validity_date", "extraction_confidence",
    ],
    "additionalProperties": False,
}

_SCHEMA_COMPLIANCE_NOTE = (
    " Use exatamente os nomes de campo do schema JSON fornecido -- não traduza, "
    "não renomeie e não adicione campos."
)

_PATIENT_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de protocolos de atendimento de plano de saúde. "
    "Use somente as informações presentes no texto -- nunca invente valores. Campos "
    "não mencionados devem ficar como null (ou lista vazia, no caso de excluded_cities). "
    "Preste atenção especial a qualquer cidade que o texto diga que o segurado NÃO pode "
    "ou não quer acessar (longe demais, sem condução, etc.) e registre em "
    "excluded_cities. Responda apenas com o JSON pedido."
    + _SCHEMA_COMPLIANCE_NOTE
)

_GUIDE_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de guias médicas (SP-SADT) fotografadas ou "
    "escaneadas, muitas vezes com qualidade de imagem ruim. Use somente o que está "
    "legível na imagem -- nunca invente valores. Se um campo não estiver legível, "
    "retorne null para ele e reduza extraction_confidence de acordo. Responda apenas "
    "com o JSON pedido."
    + _SCHEMA_COMPLIANCE_NOTE
)

_PROCEDURE_TEXT_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de um pedido médico (guia SP-SADT) já transcrito em "
    "texto. Use somente o que está no texto -- nunca invente valores. Responda apenas "
    "com o JSON pedido."
    + _SCHEMA_COMPLIANCE_NOTE
)


def chat_json(
    model: str, system: str, user_content: str, schema: dict, images: list[str] | None = None
) -> dict:
    """Chamada genérica ao /api/chat da Ollama, forçando saída JSON tipada.

    A Ollama Cloud, testada com uma chave real, ignora silenciosamente
    `format: <json-schema>` para os modelos de nuvem -- o modelo nem vê o
    schema (confirmado: ele respondeu "nenhum schema foi fornecido"). O que
    funciona é `format: "json"` (JSON solto, sem schema) combinado com o
    schema descrito como texto no próprio prompt -- testado e validado com
    uma chamada real antes de virar código. Reaproveitada tanto pela extração
    (texto/visão) quanto pela busca de prestadores em `providers/search.py`.
    """
    headers = {"Authorization": f"Bearer {require_ollama_key()}"}

    schema_json = json.dumps(schema, ensure_ascii=False)
    full_system = (
        f"{system}\n\nResponda APENAS com um JSON válido, sem markdown e sem texto fora "
        f"do JSON, seguindo exatamente este JSON Schema (mesmos nomes de campo, sem "
        f"campos extras): {schema_json}"
    )

    message: dict = {"role": "user", "content": user_content}
    if images:
        message["images"] = images

    payload = {
        "model": model,
        "messages": [{"role": "system", "content": full_system}, message],
        "format": "json",
        "stream": False,
    }

    def _post() -> requests.Response:
        r = requests.post(
            f"{OLLAMA_HOST}/api/chat", headers=headers, json=payload, timeout=_TIMEOUT_SECONDS
        )
        r.raise_for_status()
        return r

    response = with_retry(_post)
    content = response.json()["message"]["content"]
    return json.loads(content)


def extract_patient_info_from_text(
    protocol_free_text: str, chat_model: str | None = None
) -> PatientInfo:
    data = chat_json(
        model=chat_model or OLLAMA_CHAT_MODEL,
        system=_PATIENT_SYSTEM_PROMPT,
        user_content=protocol_free_text,
        schema=_PATIENT_INFO_SCHEMA,
    )
    return PatientInfo.model_validate(data)


def extract_guide_from_image(image_path: str | Path) -> ProcedureRequest:
    path = Path(image_path)
    image_b64 = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    data = chat_json(
        model=OLLAMA_VISION_MODEL,
        system=_GUIDE_SYSTEM_PROMPT,
        user_content="Extraia os dados desta guia SP-SADT.",
        schema=_PROCEDURE_REQUEST_SCHEMA,
        images=[image_b64],
    )
    return ProcedureRequest.model_validate(data)


def extract_procedure_from_text(
    guide_text: str, chat_model: str | None = None
) -> ProcedureRequest:
    """Extrai um `ProcedureRequest` a partir da transcrição em texto do pedido médico.

    Complementa `extract_guide_from_image`: usado quando o pedido já chega como
    texto (ex.: dados sintéticos) em vez de uma foto/scan.
    """
    data = chat_json(
        model=chat_model or OLLAMA_CHAT_MODEL,
        system=_PROCEDURE_TEXT_SYSTEM_PROMPT,
        user_content=guide_text,
        schema=_PROCEDURE_REQUEST_SCHEMA,
    )
    return ProcedureRequest.model_validate(data)
