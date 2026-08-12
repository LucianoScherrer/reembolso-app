"""Extração estruturada do campo de texto livre do protocolo (CRM).

O campo "Informações Adicionais" do protocolo é semi-estruturado (linhas com
"*Pergunta: resposta") seguido de um trecho de texto livre com a manifestação
do segurado. Em vez de escrever um parser de regex frágil para esse formato
(que varia de atendente para atendente), usamos o modelo para extrair os
campos como um "tool call" -- isso força a saída a vir tipada em JSON, pronta
para virar um `PatientInfo`.
"""

from __future__ import annotations

import anthropic

from ..config import CLAUDE_MODEL, require_api_key
from ..models import PatientInfo, ProcedureRequest
from ..net import with_retry

_EXTRACTION_TOOL = {
    "name": "record_patient_info",
    "description": (
        "Registra os dados estruturados extraídos do campo de texto livre de um "
        "protocolo de atendimento de plano de saúde."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "city": {"type": ["string", "null"]},
            "state": {"type": ["string", "null"], "description": "Sigla da UF, ex: GO"},
            "accepts_reimbursement": {"type": ["boolean", "null"]},
            "is_pregnant": {"type": ["boolean", "null"]},
            "is_urgent": {
                "type": "boolean",
                "description": "true se houver qualquer sinal de urgência/prazo apertado",
            },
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
            "free_text_summary": {
                "type": "string",
                "description": "Resumo em 1-2 frases da manifestação do segurado",
            },
        },
        "required": ["is_urgent", "free_text_summary"],
    },
}

_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de protocolos de atendimento de plano de saúde. "
    "Use somente as informações presentes no texto -- nunca invente valores. Campos "
    "não mencionados devem ficar como null (ou lista vazia, no caso de excluded_cities). "
    "Preste atenção especial a qualquer cidade que o texto diga que o segurado NÃO pode "
    "ou não quer acessar (longe demais, sem condução, etc.) e registre em "
    "excluded_cities. Responda exclusivamente via a ferramenta record_patient_info."
)


def extract_patient_info_from_text(protocol_free_text: str) -> PatientInfo:
    """Extrai um `PatientInfo` a partir do texto livre do protocolo via Claude."""
    client = anthropic.Anthropic(api_key=require_api_key())

    response = with_retry(lambda: client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        tools=[_EXTRACTION_TOOL],
        tool_choice={"type": "tool", "name": "record_patient_info"},
        messages=[{"role": "user", "content": protocol_free_text}],
    ))

    tool_call = next(
        block for block in response.content if block.type == "tool_use"
    )
    return PatientInfo.model_validate(tool_call.input)


_PROCEDURE_TOOL = {
    "name": "record_procedure_request",
    "description": (
        "Registra os dados estruturados de um pedido médico (procedimento, código, "
        "indicação clínica) a partir de uma transcrição em texto da guia SP-SADT -- "
        "por exemplo, o texto já extraído por OCR ou digitado manualmente."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "procedure_name": {"type": ["string", "null"]},
            "procedure_code": {"type": ["string", "null"], "description": "Código TUSS, se houver"},
            "clinical_indication": {"type": ["string", "null"]},
            "requesting_professional": {"type": ["string", "null"]},
            "guide_validity_date": {"type": ["string", "null"]},
            "extraction_confidence": {
                "type": "number",
                "description": "Confiança de 0 a 1 -- 1.0 se o texto já vem limpo e completo",
            },
        },
        "required": ["extraction_confidence"],
    },
}

_PROCEDURE_SYSTEM_PROMPT = (
    "Você extrai dados estruturados de um pedido médico (guia SP-SADT) já transcrito em "
    "texto. Use somente o que está no texto -- nunca invente valores. Responda "
    "exclusivamente via a ferramenta record_procedure_request."
)


def extract_procedure_from_text(guide_text: str) -> ProcedureRequest:
    """Extrai um `ProcedureRequest` a partir da transcrição em texto do pedido médico.

    Complementa `vision_ocr.extract_guide_from_image`: usado quando o pedido já
    chega como texto (ex.: dados sintéticos, ou um OCR feito em outra etapa) em
    vez de uma foto/scan.
    """
    client = anthropic.Anthropic(api_key=require_api_key())

    response = with_retry(lambda: client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_PROCEDURE_SYSTEM_PROMPT,
        tools=[_PROCEDURE_TOOL],
        tool_choice={"type": "tool", "name": "record_procedure_request"},
        messages=[{"role": "user", "content": guide_text}],
    ))
    tool_call = next(block for block in response.content if block.type == "tool_use")
    return ProcedureRequest.model_validate(tool_call.input)
