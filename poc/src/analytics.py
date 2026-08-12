"""Análises derivadas para o painel de supervisão (etapas A-E do app Streamlit).

Funções puras, sem Streamlit, que transformam o resultado do pipeline em
métricas de negócio: tempo economizado (ROI), risco de retenção, prioridade/SLA,
evidência da extração no texto e cobertura da rede. Ficam separadas da UI para
serem testáveis e reutilizáveis (ex.: um relatório em lote, sem tela).

O registro estruturado de tentativas de contato (F) é essencialmente estado de
sessão da UI e vive no próprio app_streamlit.py; aqui ficam só as análises que
não dependem de estado.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field

from .models import PatientInfo, Provider

# --- A. Tempo economizado / ROI --------------------------------------------

# Baseline observado no processo manual (PROJETO.md: "1 a 2 horas por protocolo").
# Casos sem rede oficial na cidade puxam para o teto -- é quando a atendente sai
# do sistema e liga manualmente para clínicas, uma por uma.
_MANUAL_MINUTES_WITH_NETWORK = 75
_MANUAL_MINUTES_NO_NETWORK = 120
REVIEW_MINUTES_WITH_AI = 1  # alvo do projeto: revisão humana de ~1 minuto


@dataclass(frozen=True)
class TimeSaving:
    manual_minutes: int
    ai_seconds: float
    review_minutes: int
    saved_minutes: float


def estimate_time_saving(*, no_local_network: bool, ai_seconds: float) -> TimeSaving:
    """Estima o tempo economizado neste protocolo vs. o processo manual atual."""
    manual = _MANUAL_MINUTES_NO_NETWORK if no_local_network else _MANUAL_MINUTES_WITH_NETWORK
    ai_total_minutes = REVIEW_MINUTES_WITH_AI + ai_seconds / 60
    saved = manual - ai_total_minutes
    return TimeSaving(
        manual_minutes=manual,
        ai_seconds=round(ai_seconds, 1),
        review_minutes=REVIEW_MINUTES_WITH_AI,
        saved_minutes=round(max(saved, 0.0), 1),
    )


# --- B. Risco de retenção ---------------------------------------------------


@dataclass(frozen=True)
class RetentionRisk:
    level: str  # "Baixo" | "Médio" | "Alto"
    score: int
    factors: list[str] = field(default_factory=list)


def retention_risk(patient: PatientInfo, *, no_local_network: bool) -> RetentionRisk:
    """Sinaliza risco de perder o cliente na área crítica de retenção.

    O cenário de maior risco é justamente o caso que motivou o projeto: segurado
    que precisa do atendimento, não aceita reembolso e não tem rede oficial na
    cidade -- fica preso, e é aí que a experiência (e a retenção) despenca.
    """
    factors: list[str] = []
    score = 0
    if patient.accepts_reimbursement is False:
        score += 2
        factors.append("Não aceita reembolso")
    if no_local_network:
        score += 2
        factors.append("Sem rede oficial na cidade")
    if patient.is_urgent:
        score += 1
        factors.append("Caso urgente")
    if patient.stated_deadline:
        score += 1
        factors.append(f"Prazo declarado ({patient.stated_deadline})")
    if patient.excluded_cities:
        score += 1
        factors.append("Restrição de deslocamento")
    if patient.is_pregnant:
        score += 1
        factors.append("Gestante")

    level = "Alto" if score >= 4 else "Médio" if score >= 2 else "Baixo"
    return RetentionRisk(level=level, score=score, factors=factors)


# --- C. Triagem / prioridade / SLA ------------------------------------------


@dataclass(frozen=True)
class Priority:
    tier: str  # "Crítico" | "Alto" | "Normal"
    sla: str
    rationale: str


def triage_priority(patient: PatientInfo) -> Priority:
    """Classifica a prioridade do caso e sugere um SLA de primeiro contato."""
    aggravator = patient.is_pregnant or bool(patient.stated_deadline)
    if patient.is_urgent and aggravator:
        motivo = "gestante" if patient.is_pregnant else "prazo declarado"
        return Priority("Crítico", "Contato em até 2h", f"Urgência somada a agravante ({motivo}).")
    if patient.is_urgent:
        return Priority("Alto", "Contato no mesmo dia", "Caso marcado como urgente no relato.")
    return Priority("Normal", "Contato em até 48h", "Sem sinais de urgência no relato.")


# --- D. Explicabilidade da extração (evidência no texto) --------------------

_FIELD_COLORS: dict[str, str] = {
    "Cidade": "#d1fae5",
    "Cidade excluída": "#fee2e2",
    "Medicação": "#dbeafe",
    "Alergia": "#fce7f3",
    "Prazo": "#fef3c7",
}


def collect_evidence_terms(patient: PatientInfo) -> list[tuple[str, str]]:
    """Pares (rótulo do campo, valor extraído) que costumam aparecer literalmente
    no texto do protocolo -- base para realçar de onde a IA tirou cada dado."""
    terms: list[tuple[str, str]] = []
    if patient.city:
        terms.append(("Cidade", patient.city))
    for c in patient.excluded_cities:
        terms.append(("Cidade excluída", c))
    if patient.medication_in_use:
        terms.append(("Medicação", patient.medication_in_use))
    if patient.allergies:
        terms.append(("Alergia", patient.allergies))
    if patient.stated_deadline:
        terms.append(("Prazo", patient.stated_deadline))
    return terms


def highlight_evidence_html(protocol_text: str, patient: PatientInfo) -> tuple[str, list[str]]:
    """Retorna (HTML do protocolo com os trechos realçados, rótulos localizados).

    Realça, no texto original, os trechos de onde vieram os campos extraídos --
    dá rastreabilidade para a atendente aprovar com confiança. É best-effort por
    substring (case-insensitive); campos que a IA parafraseou e não aparecem
    literais simplesmente não são realçados (e não entram na lista de retorno).
    """
    terms = collect_evidence_terms(patient)
    low = protocol_text.lower()

    intervals: list[tuple[int, int, str]] = []
    for label, value in terms:
        needle = value.strip().lower()
        if not needle:
            continue
        start = 0
        while (idx := low.find(needle, start)) != -1:
            intervals.append((idx, idx + len(needle), label))
            start = idx + len(needle)

    # Resolve sobreposições: mais à esquerda primeiro; empate, o trecho mais longo.
    intervals.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    chosen: list[tuple[int, int, str]] = []
    last_end = -1
    for s, e, lab in intervals:
        if s >= last_end:
            chosen.append((s, e, lab))
            last_end = e

    out: list[str] = []
    cursor = 0
    for s, e, lab in chosen:
        out.append(html.escape(protocol_text[cursor:s]))
        color = _FIELD_COLORS.get(lab, "#e5e7eb")
        seg = html.escape(protocol_text[s:e])
        out.append(
            f'<mark style="background:{color};color:#111;padding:0 2px;border-radius:3px" '
            f'title="{html.escape(lab)}">{seg}</mark>'
        )
        cursor = e
    out.append(html.escape(protocol_text[cursor:]))

    html_text = "".join(out).replace("\n", "<br>")
    found = sorted({lab for _, _, lab in chosen})
    return html_text, found


# --- E. Cobertura da rede ----------------------------------------------------


@dataclass(frozen=True)
class CityCoverage:
    city: str
    state: str
    official: int
    partner: int
    specialties: list[str]


def network_coverage(providers: list[Provider]) -> list[CityCoverage]:
    """Resumo da base por cidade: quantos prestadores oficiais x parceiros e quais
    especialidades. Vira insight estratégico de onde a rede é fraca."""
    groups: dict[tuple[str, str], dict] = {}
    for p in providers:
        g = groups.setdefault((p.city, p.state), {"official": 0, "partner": 0, "specs": set()})
        if p.in_official_network:
            g["official"] += 1
        else:
            g["partner"] += 1
        g["specs"].update(p.specialties)

    coverage = [
        CityCoverage(city, state, g["official"], g["partner"], sorted(g["specs"]))
        for (city, state), g in groups.items()
    ]
    coverage.sort(key=lambda cc: (-(cc.official + cc.partner), cc.city))
    return coverage


def has_local_official(patient: PatientInfo, providers: list[Provider]) -> bool:
    """Há prestador de rede oficial na cidade do segurado? (base rígida por cidade)."""
    city = (patient.city or "").strip().lower()
    if not city:
        return False
    return any(
        p.in_official_network and p.city.strip().lower() == city for p in providers
    )
