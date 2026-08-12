"""Geração de rascunhos de mensagem para o prestador escolhido.

O rascunho é sempre um ponto de partida para revisão humana -- o pipeline
nunca envia nada sozinho (ver `pipeline.py`, etapa de aprovação).
"""

from __future__ import annotations

from ..models import CaseAnalysis, DraftMessage, Provider

_EMAIL_TEMPLATE = """Prezados, {provider_name},

Escrevo em nome da Seguros Unimed para verificar disponibilidade de agendamento
do procedimento abaixo para um segurado nosso.

Procedimento: {procedure_name}
Indicação clínica: {clinical_indication}
Cidade do segurado: {city}/{state}
Urgência: {urgency_label}

Poderiam confirmar a data mais próxima disponível para este atendimento?

Atenciosamente,
Equipe de Garantia de Atendimento
"""

_WHATSAPP_TEMPLATE = (
    "Olá, {provider_name}! Aqui é da Seguros Unimed. Temos um segurado em "
    "{city}/{state} precisando agendar: {procedure_name}"
    "{urgency_suffix} Vocês têm disponibilidade? Podemos enviar a guia por e-mail."
)


def _urgency_label(is_urgent: bool) -> str:
    return "Sim - prioridade" if is_urgent else "Não"


def build_email_draft(case: CaseAnalysis, provider: Provider) -> DraftMessage:
    body = _EMAIL_TEMPLATE.format(
        provider_name=provider.name,
        procedure_name=case.procedure.procedure_name or "(ver guia anexa)",
        clinical_indication=case.procedure.clinical_indication or "não informado",
        city=case.patient.city or "não informado",
        state=case.patient.state or "-",
        urgency_label=_urgency_label(case.patient.is_urgent),
    )
    return DraftMessage(
        channel="email",
        to=provider.email or "(sem e-mail cadastrado -- usar telefone)",
        subject=f"Solicitação de agendamento - {case.procedure.procedure_name or 'procedimento'}",
        body=body,
    )


def build_whatsapp_draft(case: CaseAnalysis, provider: Provider) -> DraftMessage:
    urgency_suffix = " (caso urgente)." if case.patient.is_urgent else "."
    body = _WHATSAPP_TEMPLATE.format(
        provider_name=provider.name,
        city=case.patient.city or "não informado",
        state=case.patient.state or "-",
        procedure_name=case.procedure.procedure_name or "ver guia em anexo",
        urgency_suffix=urgency_suffix,
    )
    return DraftMessage(channel="whatsapp", to=provider.phone, body=body)
