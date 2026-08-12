"""CLI de demonstração do PoC de Garantia de Atendimento.

Uso:
    python main.py --offline
        Roda busca de prestadores + geração de mensagens com dados fixos,
        sem chamar nenhuma API (não precisa de chave).

    python main.py --protocol sample_data/protocolo_exemplo.txt [--image caminho/da/guia.jpg]
        Roda o pipeline completo com chamadas reais de IA: extração do texto do
        protocolo, extração do anexo (se houver --image) e a IA lendo a base de
        prestadores para ranquear. O provedor (Anthropic ou Ollama) e a chave
        correspondente vêm de poc/.env (EXTRACTION_PROVIDER).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from src.models import DraftMessage, ProviderMatch
from src.pipeline import PipelineResult, run_pipeline
from src.providers.base_loader import load_providers


def _print_case_summary(result: PipelineResult) -> None:
    case = result.case
    print("=" * 70)
    print(f"Protocolo: {case.protocol_id}")
    print("-" * 70)
    print(f"Cidade/UF do segurado: {case.patient.city}/{case.patient.state}")
    print(f"Urgente: {case.patient.is_urgent}  |  Gestante: {case.patient.is_pregnant}")
    print(f"Aceita reembolso: {case.patient.accepts_reimbursement}")
    print(f"Resumo: {case.patient.free_text_summary}")
    print(f"Procedimento: {case.procedure.procedure_name} ({case.procedure.procedure_code})")
    print(f"Confiança da extração do anexo: {case.procedure.extraction_confidence:.0%}")
    if case.discrepancies:
        print("Alertas para revisão humana:")
        for d in case.discrepancies:
            print(f"  ! {d}")


def _print_ranking(ranked: list[ProviderMatch]) -> None:
    print("-" * 70)
    print("Prestadores sugeridos (ordem de recomendação):")
    for i, match in enumerate(ranked, start=1):
        p = match.provider
        dist = f", {match.distance_km} km" if match.distance_km is not None else ""
        avail = f" [procedimento: {match.procedure_availability}]" if match.procedure_availability else ""
        print(
            f"  {i}. {p.name} - {p.city}/{p.state}{dist}{avail} "
            f"(score {match.final_score:.2f}) - {match.reason}"
        )


def _print_drafts(drafts: list[DraftMessage]) -> None:
    print("-" * 70)
    print("Rascunhos de contato (aguardando aprovação humana):")
    for draft in drafts:
        print(f"\n[{draft.channel.upper()}] para {draft.to}")
        if draft.subject:
            print(f"Assunto: {draft.subject}")
        print(draft.body)


def _human_approval_gate(result: PipelineResult) -> None:
    print("=" * 70)
    if not result.drafts:
        print("Nenhum prestador encontrado -- escalar manualmente para o time de "
              "Garantia de Atendimento.")
        return
    answer = input(
        "Aprovar e enviar mensagem para o prestador top-1? (s/N): "
    ).strip().lower()
    if answer == "s":
        print("[SIMULADO] Mensagem enviada. Em produção, aqui entra a integração "
              "real de e-mail/WhatsApp.")
    else:
        print("Envio cancelado pela atendente. Nenhuma mensagem foi enviada.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Roda com dados fixos (sample_data), sem chamar a API.",
    )
    parser.add_argument(
        "--protocol",
        type=Path,
        default=Path("sample_data/protocolo_exemplo.txt"),
        help="Caminho do arquivo de texto do protocolo.",
    )
    parser.add_argument("--image", type=Path, default=None, help="Caminho da imagem da guia.")
    parser.add_argument(
        "--prestadores",
        type=Path,
        default=None,
        help="Caminho de um CSV de prestadores (padrão: sample_data/prestadores.csv).",
    )
    args = parser.parse_args()

    protocol_text = args.protocol.read_text(encoding="utf-8")
    providers = load_providers(args.prestadores)
    print(f"Base de prestadores: {len(providers)} carregados.")

    if args.offline:
        from src.fixtures import fixture_patient_info, fixture_procedure_request, fixture_rank_providers

        result = run_pipeline(
            protocol_id="OFFLINE-DEMO-0001",
            protocol_free_text=protocol_text,
            providers=providers,
            extract_text_fn=fixture_patient_info,
            image_path=args.image or "fixture.jpg",
            extract_image_fn=fixture_procedure_request,
            match_fn=fixture_rank_providers,
        )
    else:
        from src.extraction.router import extract_guide_from_image, extract_patient_info_from_text

        result = run_pipeline(
            protocol_id="LIVE-DEMO-0001",
            protocol_free_text=protocol_text,
            providers=providers,
            extract_text_fn=extract_patient_info_from_text,
            image_path=args.image,
            extract_image_fn=extract_guide_from_image if args.image else None,
        )

    _print_case_summary(result)
    _print_ranking(result.ranked_providers)
    _print_drafts(result.drafts)
    _human_approval_gate(result)


if __name__ == "__main__":
    sys.exit(main())
