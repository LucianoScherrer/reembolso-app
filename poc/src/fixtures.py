"""Dados fixos para rodar o pipeline em modo --offline (sem chamar a API).

Simula a saída que `extraction/text_parser.py` e `extraction/vision_ocr.py`
dariam para o protocolo de exemplo em `sample_data/protocolo_exemplo.txt`.
Útil para demonstrar e testar busca de prestadores + geração de mensagens
sem gastar chamadas de API.
"""

from __future__ import annotations

from .models import CaseAnalysis, PatientInfo, ProcedureRequest, Provider, ProviderMatch


def fixture_patient_info(_free_text: str) -> PatientInfo:
    return PatientInfo(
        city="Goianésia",
        state="GO",
        accepts_reimbursement=False,
        is_pregnant=True,
        is_urgent=True,
        stated_deadline="prazo do processo seletivo encerra em breve",
        medication_in_use="Ácido fólico",
        allergies=None,
        excluded_cities=["Goiânia"],
        free_text_summary=(
            "Segurada gestante precisa de teste ergométrico com urgência para "
            "concluir exames admissionais antes do fim do prazo do processo seletivo."
        ),
    )


def fixture_procedure_request(_image_path) -> ProcedureRequest:
    return ProcedureRequest(
        procedure_name="Teste ergométrico computadorizado",
        procedure_code="40101037",
        clinical_indication="Avaliação pré-admissional",
        requesting_professional="Dr. Fictício da Silva - CRM 00000",
        guide_validity_date="2026-09-08",
        extraction_confidence=0.9,
    )


def fixture_rank_providers(case: CaseAnalysis, providers: list[Provider], top_k: int = 5) -> list[ProviderMatch]:
    """Ranking por regra simples, sem IA -- só para o `main.py --offline` rodar
    sem nenhuma chamada de rede. O caminho real é `providers.search.ai_match_providers`.
    """
    excluded = {c.strip().lower() for c in case.patient.excluded_cities}
    providers = [p for p in providers if p.city.strip().lower() not in excluded]
    procedure_name = (case.procedure.procedure_name or "").lower()

    def score(p: Provider) -> float:
        city_match = 1.0 if p.city == case.patient.city else 0.0
        keyword_match = 1.0 if any(
            procedure_name and (procedure_name in proc.lower() or proc.lower() in procedure_name)
            for proc in p.procedures
        ) else 0.0
        return city_match * 0.5 + keyword_match * 0.35 + p.past_success_rate * 0.15

    from .providers.search import compute_distances

    distances = compute_distances(case, providers)
    requested_code = (case.procedure.procedure_code or "").strip()

    def availability(p: Provider) -> str | None:
        if requested_code and requested_code in p.tuss_codes:
            return "confirmado"
        if any(procedure_name and (procedure_name in proc.lower() or proc.lower() in procedure_name)
               for proc in p.procedures):
            return "provavel"
        return "incerto"

    ranked = sorted(providers, key=score, reverse=True)[:top_k]
    return [
        ProviderMatch(
            provider=p,
            semantic_score=score(p),
            final_score=score(p),
            reason="ranking fixo por regra (modo offline, sem IA)",
            distance_km=distances.get(p.name),
            procedure_availability=availability(p),
        )
        for p in ranked
    ]
