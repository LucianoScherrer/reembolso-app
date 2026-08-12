"""Busca de prestadores: a IA lê o caso e a base inteira, e já devolve o ranking.

Para uma base pequena (dezenas de prestadores, como a rede real de uma
região), pedir para o modelo ler a lista inteira e devolver os melhores
candidatos direto é mais simples do que um pipeline de embedding + reranking
separado -- e não perde nuance nenhuma no meio do caminho (o modelo já vê
urgência, rede oficial e histórico junto com o texto do procedimento, em vez
de só um score de similaridade).
"""

from __future__ import annotations

import anthropic

from ..config import CLAUDE_MODEL, EXTRACTION_PROVIDER, OLLAMA_CHAT_MODEL, require_api_key
from ..models import CaseAnalysis, Provider, ProviderMatch
from ..net import with_retry
from .geo import geocode_city, haversine_km, normalize_city

# Acima deste tamanho, a base é grande demais para ir inteira no prompt (a IA lê
# a lista toda). Aí um pré-filtro geográfico reduz para os candidatos da região
# do beneficiário ANTES de chamar o modelo. Abaixo disso (a rede real de uma
# região, dezenas de prestadores), a base vai inteira, como antes.
PRESELECT_TETO = 40      # nº máximo de candidatos enviados ao modelo
PRESELECT_RAIO_KM = 60   # raio ao redor do beneficiário considerado "região"
PRESELECT_MIN = 12       # mínimo de candidatos, mesmo que fora do raio

_MATCH_TOOL = {
    "name": "record_matches",
    "description": "Registra os prestadores recomendados para o caso, do melhor para o pior.",
    "input_schema": {
        "type": "object",
        "properties": {
            "matches": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "provider_name": {"type": "string"},
                        "fit_score": {
                            "type": "number",
                            "description": "0 a 1, o quanto o prestador atende ao caso",
                        },
                        "procedure_availability": {
                            "type": "string",
                            "enum": ["confirmado", "provavel", "incerto"],
                            "description": (
                                "O prestador realiza o procedimento pedido? 'confirmado' se "
                                "o código pedido está nos códigos do prestador; 'provavel' se "
                                "o nome do procedimento é claramente equivalente; 'incerto' "
                                "se não dá para ter certeza pelos dados."
                            ),
                        },
                        "reason": {"type": "string"},
                    },
                    "required": ["provider_name", "fit_score", "procedure_availability", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["matches"],
        "additionalProperties": False,
    },
}

_SYSTEM_PROMPT = (
    "Você ajuda o time de Garantia de Atendimento de um plano de saúde a escolher "
    "prestadores para atender um pedido médico. Priorize sempre a rede oficial quando "
    "disponível na cidade do segurado; só recomende fora da rede quando não há opção "
    "oficial próxima. Considere a especialidade, os procedimentos que o prestador "
    "realiza, a cidade e a urgência do caso. Nunca recomende um prestador em uma cidade "
    "que o segurado não pode acessar, mesmo que seja rede oficial -- prefira uma opção "
    "mais distante da lista antes de violar essa restrição. Para cada prestador, avalie se "
    "ele realiza o procedimento pedido: se o código TUSS do pedido estiver entre os códigos "
    "do prestador, é 'confirmado'; se só o nome bate de forma clara, é 'provavel'; se não "
    "dá para ter certeza, é 'incerto'. Liste só prestadores que fazem sentido para o caso, "
    "do melhor para o pior. Responda apenas via a ferramenta record_matches."
)


def compute_distances(
    case: CaseAnalysis, providers: list[Provider]
) -> dict[str, float | None]:
    """Distância (km) do cliente a cada prestador, quando há coordenadas dos dois.

    O cliente é geocodificado pelo centroide da sua cidade (offline). Prestador
    sem lat/long, ou cidade do cliente fora da tabela de centroides, fica com
    distância None (não atrapalha o ranking, só não entra no cálculo).
    """
    origin = geocode_city(case.patient.city, case.patient.state)
    distances: dict[str, float | None] = {}
    for p in providers:
        if origin and p.latitude is not None and p.longitude is not None:
            distances[p.name] = round(
                haversine_km(origin[0], origin[1], p.latitude, p.longitude), 1
            )
        else:
            distances[p.name] = None
    return distances


def _provider_catalog_desc(providers: list[Provider], distances: dict[str, float | None]) -> str:
    def dist_txt(name: str) -> str:
        km = distances.get(name)
        return f" | distância aprox.: {km} km" if km is not None else ""

    return "\n".join(
        f"- {p.name} | cidade: {p.city}/{p.state} | especialidades: {', '.join(p.specialties)} | "
        f"procedimentos: {', '.join(p.procedures)} | códigos TUSS: {', '.join(p.tuss_codes) or '—'} | "
        f"rede oficial: {p.in_official_network} | "
        f"histórico de sucesso: {p.past_success_rate}{dist_txt(p.name)}"
        for p in providers
    )


def _case_desc(case: CaseAnalysis) -> str:
    excluded = ", ".join(case.patient.excluded_cities) if case.patient.excluded_cities else "nenhuma"
    return (
        f"Procedimento pedido: {case.procedure.procedure_name}\n"
        f"Código TUSS do pedido: {case.procedure.procedure_code or 'não informado'}\n"
        f"Indicação clínica: {case.procedure.clinical_indication}\n"
        f"Cidade do segurado: {case.patient.city}/{case.patient.state}\n"
        f"Cidades que o segurado NÃO pode acessar: {excluded}\n"
        f"Urgente: {case.patient.is_urgent}\n"
        f"Aceita reembolso: {case.patient.accepts_reimbursement}\n"
        f"Resumo do relato do segurado: {case.patient.free_text_summary}\n"
        "Quando houver distância aproximada, prefira o prestador mais próximo entre "
        "os que atendem o caso (respeitando a prioridade de rede oficial)."
    )


def _filter_excluded_cities(providers: list[Provider], excluded_cities: list[str]) -> list[Provider]:
    """Remove prestadores em cidades que o segurado não pode acessar.

    Aplicado em código, não só pedido ao modelo via prompt -- é uma restrição
    rígida (o caso real que motivou este projeto era exatamente isso: o Guia
    Médico sugeriu uma cidade que a segurada não podia acessar).
    """
    if not excluded_cities:
        return providers
    excluded_lower = {c.strip().lower() for c in excluded_cities}
    return [p for p in providers if p.city.strip().lower() not in excluded_lower]


def _city_centroid(city: str | None, providers: list[Provider]) -> tuple[float, float] | None:
    """Centro aproximado de uma cidade a partir das coordenadas reais dos
    prestadores dela na própria base.

    Serve de origem para o pré-filtro quando a cidade do beneficiário não está
    na tabela de centroides de `geo.py` -- o que é o caso da base estadual do
    CNES (MG inteiro), onde cada prestador já traz lat/long real.
    """
    if not city:
        return None
    alvo = normalize_city(city)
    coords = [
        (p.latitude, p.longitude)
        for p in providers
        if normalize_city(p.city) == alvo and p.latitude is not None and p.longitude is not None
    ]
    if not coords:
        return None
    return sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords)


def preselect_by_location(
    case: CaseAnalysis,
    providers: list[Provider],
    raio_km: float = PRESELECT_RAIO_KM,
    min_candidatos: int = PRESELECT_MIN,
    teto: int = PRESELECT_TETO,
) -> list[Provider]:
    """Reduz uma base grande aos prestadores da cidade/região do beneficiário.

    Só age quando a base é maior que `teto` -- para as bases pequenas das demos
    (rede de uma região), devolve tudo e o comportamento é idêntico ao anterior
    (a IA vê a lista inteira). Numa base estadual (CNES MG), corta para os
    candidatos próximos, para caber no contexto do modelo sem perder os da
    cidade do segurado.

    A origem é o centroide da cidade em `geo.py` ou, se ela não estiver lá, o
    centro derivado dos próprios prestadores daquela cidade na base.
    """
    if len(providers) <= teto:
        return providers

    city, state = case.patient.city, case.patient.state
    alvo = normalize_city(city)
    mesma_cidade = [p for p in providers if alvo and normalize_city(p.city) == alvo]

    origem = geocode_city(city, state) or _city_centroid(city, providers)
    if origem is None:
        # Sem como geolocalizar a cidade do segurado: fica com os da mesma cidade
        # (se houver) ou uma amostra da base, para não estourar o prompt.
        return mesma_cidade[:teto] if mesma_cidade else providers[:teto]

    com_dist = sorted(
        (
            (haversine_km(origem[0], origem[1], p.latitude, p.longitude), p)
            for p in providers
            if p.latitude is not None and p.longitude is not None
        ),
        key=lambda t: t[0],
    )
    dentro = [p for d, p in com_dist if d <= raio_km]
    # Garante um mínimo de candidatos mesmo em região de baixa densidade.
    selecionados = dentro if len(dentro) >= min_candidatos else [p for _, p in com_dist[:min_candidatos]]

    # Prestadores da própria cidade entram sempre, mesmo sem coordenada.
    nomes = {p.name for p in selecionados}
    for p in mesma_cidade:
        if p.name not in nomes:
            selecionados.append(p)
            nomes.add(p.name)

    return selecionados[:teto]


def _prompt(case: CaseAnalysis, providers: list[Provider], distances: dict[str, float | None]) -> str:
    return (
        f"Caso:\n{_case_desc(case)}\n\n"
        f"Prestadores disponíveis:\n{_provider_catalog_desc(providers, distances)}"
    )


def _match_via_anthropic(
    case: CaseAnalysis, providers: list[Provider], distances: dict[str, float | None]
) -> list[dict]:
    client = anthropic.Anthropic(api_key=require_api_key())
    response = with_retry(lambda: client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        tools=[_MATCH_TOOL],
        tool_choice={"type": "tool", "name": "record_matches"},
        messages=[{"role": "user", "content": _prompt(case, providers, distances)}],
    ))
    tool_call = next(block for block in response.content if block.type == "tool_use")
    return tool_call.input["matches"]


def _match_via_ollama(
    case: CaseAnalysis,
    providers: list[Provider],
    distances: dict[str, float | None],
    chat_model: str | None = None,
) -> list[dict]:
    from ..extraction.ollama_client import chat_json

    data = chat_json(
        model=chat_model or OLLAMA_CHAT_MODEL,
        system=_SYSTEM_PROMPT,
        user_content=_prompt(case, providers, distances),
        schema=_MATCH_TOOL["input_schema"],
    )
    return data["matches"]


def ai_match_providers(
    case: CaseAnalysis,
    providers: list[Provider],
    provider: str | None = None,
    top_k: int = 5,
    chat_model: str | None = None,
) -> list[ProviderMatch]:
    """Pede para a IA escolher e ranquear os prestadores mais adequados ao caso.

    `provider` sobrepõe EXTRACTION_PROVIDER do .env para esta chamada (usado
    pelo app Streamlit, onde o usuário escolhe o provedor na tela). `chat_model`
    sobrepõe o modelo do Ollama (ex.: Kimi K2 em vez de Qwen), também por chamada.
    """
    providers = _filter_excluded_cities(providers, case.patient.excluded_cities)
    if not providers:
        return []

    # Base grande (ex.: CNES estadual): recorta para a região do beneficiário
    # antes de mandar a lista ao modelo. Inócuo para as bases pequenas das demos.
    providers = preselect_by_location(case, providers)

    distances = compute_distances(case, providers)
    provider = provider or EXTRACTION_PROVIDER
    raw_matches = (
        _match_via_ollama(case, providers, distances, chat_model=chat_model)
        if provider == "ollama"
        else _match_via_anthropic(case, providers, distances)
    )

    requested_code = (case.procedure.procedure_code or "").strip()
    by_name = {p.name: p for p in providers}
    matches: list[ProviderMatch] = []
    for item in raw_matches:
        prov = by_name.get(item["provider_name"])
        if prov is None:
            continue
        score = float(item["fit_score"])
        # Disponibilidade: match exato por código TUSS vence a opinião da IA
        # (é determinístico). Só cai no palpite do modelo quando não há código.
        if requested_code and requested_code in prov.tuss_codes:
            availability = "confirmado"
        else:
            availability = item.get("procedure_availability")
        matches.append(
            ProviderMatch(
                provider=prov,
                semantic_score=score,
                final_score=score,
                reason=item["reason"],
                distance_km=distances.get(prov.name),
                procedure_availability=availability,
            )
        )
    return matches[:top_k]
