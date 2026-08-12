"""Orquestração ponta a ponta do PoC de Garantia de Atendimento.

Fluxo:
    texto do protocolo + anexo
        -> extração (LLM + Vision)
        -> a IA lê a base de prestadores e já devolve o ranking
        -> rascunho de mensagem para o melhor candidato
        -> ponto de aprovação humana (nada é "enviado" sem confirmação)

Este módulo não faz nenhuma chamada de rede por conta própria: cada etapa é
injetada, o que permite tanto rodar com a API real quanto testar com dados
fixos (ver `main.py --offline`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .models import CaseAnalysis, DraftMessage, PatientInfo, ProcedureRequest, Provider, ProviderMatch
from .notify.message_generator import build_email_draft, build_whatsapp_draft
from .providers.search import ai_match_providers

ExtractTextFn = Callable[[str], PatientInfo]
ExtractImageFn = Callable[[str | Path], ProcedureRequest]
MatchFn = Callable[[CaseAnalysis, list[Provider]], list[ProviderMatch]]


@dataclass
class PipelineResult:
    case: CaseAnalysis
    ranked_providers: list[ProviderMatch]
    drafts: list[DraftMessage]


def build_case(
    protocol_id: str,
    protocol_free_text: str,
    extract_text_fn: ExtractTextFn,
    image_path: str | Path | None = None,
    extract_image_fn: ExtractImageFn | None = None,
) -> CaseAnalysis:
    """Etapas 1-3: extrai texto do protocolo e, se houver, o anexo."""
    patient = extract_text_fn(protocol_free_text)

    if image_path is not None and extract_image_fn is not None:
        procedure = extract_image_fn(image_path)
    else:
        procedure = ProcedureRequest(extraction_confidence=0.0)

    discrepancies: list[str] = []
    if procedure.extraction_confidence < 0.5:
        discrepancies.append(
            "Baixa confiança na leitura do anexo -- revisar procedimento manualmente."
        )
    if patient.city is None:
        discrepancies.append("Cidade do segurado não identificada no texto do protocolo.")

    return CaseAnalysis(
        protocol_id=protocol_id,
        patient=patient,
        procedure=procedure,
        discrepancies=discrepancies,
    )


def find_best_providers(
    case: CaseAnalysis,
    providers: list[Provider],
    match_fn: MatchFn = ai_match_providers,
) -> list[ProviderMatch]:
    """Etapa 4: a IA lê o caso e a base inteira, e devolve o ranking.

    Se não houver prestador na cidade do segurado entre os retornados, sinaliza
    no caso -- é exatamente o ponto onde, hoje, a atendente sai do sistema e
    começa a ligar manualmente.
    """
    matches = match_fn(case, providers)

    local_matches = [m for m in matches if m.provider.city == case.patient.city]
    if not local_matches:
        case.discrepancies.append(
            f"Nenhum prestador oficial encontrado em {case.patient.city}/{case.patient.state}; "
            "busca expandida para a região."
        )

    return matches


def draft_messages_for_top_candidate(
    case: CaseAnalysis, ranked_providers: list[ProviderMatch]
) -> list[DraftMessage]:
    """Etapa 5: gera rascunhos de e-mail e WhatsApp para o melhor candidato."""
    if not ranked_providers:
        return []
    top_provider = ranked_providers[0].provider
    return [
        build_email_draft(case, top_provider),
        build_whatsapp_draft(case, top_provider),
    ]


def run_pipeline(
    protocol_id: str,
    protocol_free_text: str,
    providers: list[Provider],
    extract_text_fn: ExtractTextFn,
    image_path: str | Path | None = None,
    extract_image_fn: ExtractImageFn | None = None,
    match_fn: MatchFn = ai_match_providers,
) -> PipelineResult:
    case = build_case(
        protocol_id, protocol_free_text, extract_text_fn, image_path, extract_image_fn
    )
    ranked_providers = find_best_providers(case, providers, match_fn=match_fn)
    drafts = draft_messages_for_top_candidate(case, ranked_providers)
    return PipelineResult(case=case, ranked_providers=ranked_providers, drafts=drafts)
