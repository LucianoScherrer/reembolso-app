"""Estruturas de dados do pipeline de Garantia de Atendimento."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PatientInfo(BaseModel):
    """Dados extraídos do campo de texto livre do protocolo (CRM)."""

    city: str | None = Field(default=None, description="Cidade de residência do segurado")
    state: str | None = Field(default=None, description="UF de residência do segurado")
    accepts_reimbursement: bool | None = Field(
        default=None, description="Se o segurado aceita reembolso"
    )
    is_pregnant: bool | None = Field(default=None)
    is_urgent: bool = Field(default=False, description="Se há sinal de urgência no relato")
    stated_deadline: str | None = Field(
        default=None, description="Prazo mencionado pelo segurado, se houver, em texto livre"
    )
    medication_in_use: str | None = Field(default=None)
    allergies: str | None = Field(default=None)
    excluded_cities: list[str] = Field(
        default_factory=list,
        description=(
            "Cidades que o segurado explicitamente não pode ou não quer acessar "
            "(ex.: longe demais, sem condução) -- a busca de prestadores não deve "
            "recomendar nada nessas cidades, mesmo que sejam rede oficial."
        ),
    )
    free_text_summary: str = Field(
        description="Resumo em 1-2 frases da manifestação do segurado"
    )


class ProcedureRequest(BaseModel):
    """Dados extraídos do anexo (Guia SP/SADT) via visão computacional."""

    procedure_name: str | None = Field(default=None)
    procedure_code: str | None = Field(default=None, description="Código TUSS, se legível")
    clinical_indication: str | None = Field(default=None, description="CID / indicação clínica")
    requesting_professional: str | None = Field(default=None)
    guide_validity_date: str | None = Field(default=None)
    extraction_confidence: float = Field(
        default=0.0, ge=0.0, le=1.0, description="Confiança do modelo na extração (0-1)"
    )


class CaseAnalysis(BaseModel):
    """Consolidação da análise automática de um protocolo."""

    protocol_id: str
    patient: PatientInfo
    procedure: ProcedureRequest
    discrepancies: list[str] = Field(default_factory=list)


class Provider(BaseModel):
    """Registro de um prestador (rede oficial ou base própria)."""

    name: str
    city: str
    state: str
    specialties: list[str]
    procedures: list[str]
    tuss_codes: list[str] = Field(
        default_factory=list, description="Códigos TUSS dos procedimentos que o prestador faz"
    )
    phone: str
    email: str | None = None
    in_official_network: bool = True
    past_success_rate: float = Field(
        default=0.5, ge=0.0, le=1.0, description="Histórico de sucesso em atendimentos anteriores"
    )
    address: str | None = Field(default=None, description="Endereço do prestador")
    latitude: float | None = None
    longitude: float | None = None


class ProviderMatch(BaseModel):
    """Resultado ranqueado de um prestador para um caso."""

    provider: Provider
    semantic_score: float
    final_score: float
    reason: str
    distance_km: float | None = Field(
        default=None, description="Distância aproximada (linha reta) do cliente ao prestador"
    )
    procedure_availability: str | None = Field(
        default=None,
        description="Disponibilidade do procedimento: confirmado / provavel / incerto",
    )


class DraftMessage(BaseModel):
    """Rascunho de mensagem de contato para revisão humana."""

    channel: str  # "email" ou "whatsapp"
    to: str
    subject: str | None = None
    body: str
