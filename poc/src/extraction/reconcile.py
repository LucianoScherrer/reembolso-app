"""Confere se o que foi extraído do anexo bate com o relato do segurado.

Hoje a atendente faz essa conferência de cabeça, lendo os dois textos. Aqui a
IA faz uma primeira leitura e sinaliza divergência -- a decisão final continua
sendo da atendente, isto só evita que uma divergência óbvia passe batido.
"""

from __future__ import annotations

import anthropic

from ..config import CLAUDE_MODEL, EXTRACTION_PROVIDER, OLLAMA_CHAT_MODEL, require_api_key
from ..models import PatientInfo, ProcedureRequest
from ..net import with_retry

_SCHEMA = {
    "type": "object",
    "properties": {
        "consistent": {"type": "boolean"},
        "explanation": {"type": "string"},
    },
    "required": ["consistent", "explanation"],
    "additionalProperties": False,
}

_TOOL = {
    "name": "record_consistency_check",
    "description": "Registra se o procedimento do anexo é consistente com o relato do segurado.",
    "input_schema": _SCHEMA,
}

_SYSTEM_PROMPT = (
    "Você confere se o procedimento médico extraído de um anexo (guia SP-SADT) é "
    "consistente com o que o segurado relatou precisar no texto do protocolo. "
    "Pequenas diferenças de nome são normais (sinônimos médicos, nível de detalhe); "
    "sinalize inconsistente só quando o anexo pede algo claramente diferente do que "
    "o segurado descreveu -- por exemplo, região do corpo diferente ou tipo de "
    "procedimento diferente. Explique em 1-2 frases. Use exatamente os nomes de "
    "campo do schema fornecido."
)


def _prompt(patient: PatientInfo, procedure: ProcedureRequest) -> str:
    return (
        f"Relato do segurado no protocolo: {patient.free_text_summary}\n"
        f"Procedimento extraído do anexo: {procedure.procedure_name}\n"
        f"Indicação clínica do anexo: {procedure.clinical_indication}"
    )


def check_consistency(
    patient: PatientInfo,
    procedure: ProcedureRequest,
    provider: str | None = None,
    chat_model: str | None = None,
) -> tuple[bool, str]:
    """Retorna (consistente, explicação) comparando anexo e relato do segurado."""
    provider = provider or EXTRACTION_PROVIDER
    prompt = _prompt(patient, procedure)

    if provider == "ollama":
        from .ollama_client import chat_json

        data = chat_json(
            model=chat_model or OLLAMA_CHAT_MODEL, system=_SYSTEM_PROMPT, user_content=prompt, schema=_SCHEMA
        )
        return bool(data["consistent"]), data["explanation"]

    client = anthropic.Anthropic(api_key=require_api_key())
    response = with_retry(lambda: client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=512,
        system=_SYSTEM_PROMPT,
        tools=[_TOOL],
        tool_choice={"type": "tool", "name": "record_consistency_check"},
        messages=[{"role": "user", "content": prompt}],
    ))
    tool_call = next(block for block in response.content if block.type == "tool_use")
    return bool(tool_call.input["consistent"]), tool_call.input["explanation"]
