"""Ferramenta visual do PoC de Garantia de Atendimento.

Mostra o pipeline ponta a ponta com dados sintéticos: texto do protocolo +
pedido médico (texto ou anexo em imagem) -> extração estruturada -> conferência
anexo x relato do segurado -> a IA lê a base de prestadores e ranqueia ->
rascunho de mensagem, com um botão de aprovação humana simulando o ponto de
supervisão real.

Além do fluxo, o painel deriva análises de negócio (analytics.py): tempo
economizado (ROI), risco de retenção, prioridade/SLA, evidência da extração no
texto e cobertura da rede -- e mantém um registro estruturado das tentativas de
contato na sessão (substitui o bloco de notas em texto livre do processo atual).

Rodar com:
    streamlit run app_streamlit.py
"""

from __future__ import annotations

import os
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import streamlit as st

# Streamlit Community Cloud não tem poc/.env: as chaves entram em Settings → Secrets.
# Trazemos os secrets para variáveis de ambiente ANTES de importar src.config (que lê
# os.getenv no momento do import). Rodando local (com .env), st.secrets não existe e o
# except silencia — o load_dotenv() do config cuida do resto.
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, str):
            os.environ.setdefault(_k, _v)
except Exception:  # noqa: BLE001
    pass

from sample_data.synthetic_cases import SYNTHETIC_CASES
from src import analytics
from src.config import OLLAMA_CHAT_MODEL, OLLAMA_KIMI_MODEL
from src.extraction import router
from src.extraction.reconcile import check_consistency
from src.models import CaseAnalysis, PatientInfo, ProcedureRequest
from src.notify.message_generator import build_email_draft, build_whatsapp_draft
from src.providers.base_loader import (
    DEFAULT_CSV_PATH,
    load_providers,
    parse_providers_csv,
    parse_providers_parquet,
)
from src.providers.geo import geocode_city
from src.providers.search import ai_match_providers

st.set_page_config(page_title="IA para Garantia de Atendimento", page_icon="⏱️", layout="wide")

# Quantas linhas mostrar no preview "Ver base atual" (a base nacional tem 300k+).
PREVIEW_MAX = 500


@st.cache_data(show_spinner="Carregando base…")
def _load_uploaded_base(name: str, data: bytes):
    """Parseia o arquivo enviado (CSV ou Parquet) e cacheia por conteúdo.

    A chave do cache é (name, data): re-runs do Streamlit não re-parseiam os
    mesmos bytes — importante para a base nacional em Parquet (~300k linhas,
    ~25 s para construir os objetos Provider).
    """
    if name.lower().endswith(".parquet"):
        return parse_providers_parquet(data)
    return parse_providers_csv(data.decode("utf-8"))


# Base nacional unificada (todas as 27 UFs), servida para download no sidebar.
NATIONAL_PARQUET_PATH = DEFAULT_CSV_PATH.parent / "prestadores_todas.parquet"


@st.cache_data(show_spinner=False)
def _file_bytes(path_str: str, mtime: float) -> bytes:
    """Lê os bytes de um arquivo, cacheados por (caminho, mtime).

    Evita reler os ~23 MB do Parquet nacional a cada rerun; o `mtime` na chave
    invalida o cache se o arquivo for regenerado.
    """
    return Path(path_str).read_bytes()


@st.cache_data(show_spinner=False)
def _national_stats(path_str: str, mtime: float):
    """Estatísticas baratas da base nacional (total + distribuição por UF), lendo
    só a coluna `uf` do Parquet — sem materializar os 312k objetos Provider (o que
    estouraria a memória em máquinas pequenas). Cacheado por (caminho, mtime)."""
    import pyarrow.parquet as pq

    uf = pq.read_table(path_str, columns=["uf"]).column("uf").to_pylist()
    return len(uf), Counter(u or "?" for u in uf).most_common()


@st.cache_data(show_spinner=False)
def _national_preview(path_str: str, mtime: float, n: int):
    """Primeiras `n` linhas da base nacional para exibição, como dicts (não Provider).
    Lê só o 1º lote do Parquet — barato em memória. Cacheado por (caminho, mtime, n)."""
    import pyarrow.parquet as pq

    for batch in pq.ParquetFile(path_str).iter_batches(batch_size=n):
        return [
            {
                "Prestador": r.get("nome", ""),
                "Cidade/UF": f"{r.get('cidade', '')}/{r.get('uf', '')}",
                "Telefone": r.get("telefone", ""),
                "Especialidades": r.get("especialidades", ""),
            }
            for r in batch.to_pylist()
        ]
    return []


@st.cache_data(show_spinner=False)
def _coverage_cached(_providers, cache_key: str):
    """Cobertura da rede, cacheada. `_providers` (com "_") não entra na hash do
    cache; a chave é `cache_key` (fonte + tamanho), barata. Evita recomputar
    ~0,6 s sobre a base nacional a cada rerun do Streamlit."""
    return analytics.network_coverage(_providers)

PROVIDER_LABELS = {
    "Ollama (nuvem)": "ollama",
    "Claude (Anthropic)": "anthropic",
}
# Modelos de chat do Ollama oferecidos na tela (texto: extração, conferência,
# ranking). A leitura de imagem usa sempre o OLLAMA_VISION_MODEL do .env.
OLLAMA_MODEL_OPTIONS = {
    f"Qwen 3.5 · {OLLAMA_CHAT_MODEL}": OLLAMA_CHAT_MODEL,
    f"Kimi K3 cloud · {OLLAMA_KIMI_MODEL}": OLLAMA_KIMI_MODEL,
    "Outro (digitar tag)…": None,
}
_AVAIL_ICON = {"confirmado": "✅ confirmado", "provavel": "🟡 provável", "incerto": "⚠️ incerto"}

# Estado de sessão: resultado atual + acumuladores da demo (ROI e tentativas).
st.session_state.setdefault("result", None)
st.session_state.setdefault("attempts", [])
st.session_state.setdefault("saved_minutes_total", 0.0)
st.session_state.setdefault("cases_analyzed", 0)


def _case_options() -> dict[str, object]:
    options = {c.title: c for c in SYNTHETIC_CASES}
    options["✍️ Personalizado (colar texto / subir anexo)"] = None
    return options


def _fmt_minutes(total: float) -> str:
    return f"{total / 60:.1f} h" if total >= 90 else f"{total:.0f} min"


# Rótulos em português para os campos extraídos (os modelos Pydantic usam nomes
# em inglês internamente; aqui só a apresentação muda).
_PATIENT_LABELS = {
    "city": "Cidade",
    "state": "UF",
    "accepts_reimbursement": "Aceita reembolso",
    "is_pregnant": "Gestante",
    "is_urgent": "Urgente",
    "stated_deadline": "Prazo declarado",
    "medication_in_use": "Medicação em uso",
    "allergies": "Alergias",
    "excluded_cities": "Cidades que não pode acessar",
    "free_text_summary": "Resumo do relato",
}
_PROCEDURE_LABELS = {
    "procedure_name": "Procedimento",
    "procedure_code": "Código (TUSS)",
    "clinical_indication": "Indicação clínica",
    "requesting_professional": "Profissional solicitante",
    "guide_validity_date": "Validade da guia",
}


def _fmt_field(value) -> str:
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if value is None or value == "":
        return "—"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else "—"
    return str(value)


def _labeled_markdown(data: dict, labels: dict[str, str]) -> str:
    """Monta um bloco markdown 'rótulo PT: valor' na ordem dos rótulos."""
    return "\n".join(
        f"- **{labels[key]}:** {_fmt_field(data.get(key))}" for key in labels
    )


def _is_pdf(uploaded) -> bool:
    return Path(uploaded.name).suffix.lower() == ".pdf"


def _pdf_first_page_png(data: bytes) -> tuple[bytes, int]:
    """Renderiza a 1ª página de um PDF como PNG (bytes) e devolve (png, nº páginas).

    Guias SP-SADT costumam ter uma página; a Visão lê a imagem renderizada, o que
    funciona tanto para PDF digital quanto para PDF escaneado (só imagem)."""
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    pix = doc.load_page(0).get_pixmap(dpi=200)
    return pix.tobytes("png"), doc.page_count


def _uploaded_to_image_path(uploaded) -> str:
    """Materializa o anexo enviado como um arquivo de imagem e devolve o caminho.

    A extração de imagem (Claude Vision / Ollama) lê a guia de um caminho no
    disco. PDF é convertido para PNG (1ª página) antes; imagens são gravadas
    como estão.
    """
    if _is_pdf(uploaded):
        data, _ = _pdf_first_page_png(uploaded.getvalue())
        suffix = ".png"
    else:
        data = uploaded.getvalue()
        suffix = Path(uploaded.name).suffix or ".png"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(data)
    tmp.close()
    return tmp.name


_CSS = """
<style>
/* Paleta Seguros Unimed */
:root {
  --unimed: #00995D;
  --unimed-dark: #00694a;
  --ink-soft: rgba(11,11,11,0.06);
  --ink-line: rgba(11,11,11,0.10);
}
/* Menos espaço morto no topo */
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1200px; }

/* Cabeçalho (hero) com gradiente da marca */
.hero {
  background: linear-gradient(135deg, var(--unimed) 0%, var(--unimed-dark) 100%);
  color: #fff; border-radius: 16px; padding: 22px 26px; margin-bottom: 18px;
  box-shadow: 0 6px 20px rgba(0,105,74,0.25);
}
.hero h1 { margin: 0; font-size: 1.6rem; font-weight: 700; letter-spacing: -0.01em; }
.hero p { margin: 6px 0 0; opacity: 0.92; font-size: 0.95rem; }
.hero .pills { margin-top: 12px; display: flex; gap: 8px; flex-wrap: wrap; }
.hero .pill {
  background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.28);
  padding: 3px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
}

/* Cards (containers com borda) mais modernos: cantos, sombra suave */
div[data-testid="stVerticalBlockBorderWrapper"] {
  border-radius: 14px; border: 1px solid var(--ink-line);
  box-shadow: 0 1px 3px rgba(11,11,11,0.05), 0 1px 2px rgba(11,11,11,0.04);
}

/* KPIs em tiles com faixa verde no topo */
div[data-testid="stMetric"] {
  background: rgba(128,128,128,0.05); border: 1px solid var(--ink-soft);
  border-top: 3px solid var(--unimed); border-radius: 12px; padding: 12px 16px;
}
div[data-testid="stMetricValue"] { font-weight: 700; }

/* Botões arredondados */
div[data-testid="stButton"] > button,
div[data-testid="stDownloadButton"] > button { border-radius: 10px; font-weight: 600; }

/* Abas com sublinhado verde na ativa */
button[data-baseweb="tab"][aria-selected="true"] { color: var(--unimed) !important; }
div[data-baseweb="tab-highlight"] { background-color: var(--unimed) !important; }

/* Subheaders um pouco mais compactos */
h3 { letter-spacing: -0.01em; }
</style>
"""
st.markdown(_CSS, unsafe_allow_html=True)

st.markdown(
    """
<div class="hero">
  <h1>⏱️ IA para Garantia de Atendimento</h1>
  <p>Pré-análise assistida por IA para a Regulação da Seguros Unimed — revisão humana em ~1 minuto.</p>
  <div class="pills">
    <span class="pill">Protótipo · dados sintéticos</span>
    <span class="pill">Nenhum envio real</span>
    <span class="pill">Human-in-the-loop</span>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------- #
# Sidebar: configuração, base de prestadores e ROI acumulado da sessão.
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("⚙️ Configuração")
    provider_label = st.radio("Provedor de IA", list(PROVIDER_LABELS))
    provider_key = PROVIDER_LABELS[provider_label]

    chat_model: str | None = None
    if provider_key == "ollama":
        model_label = st.selectbox("Modelo Ollama (chat)", list(OLLAMA_MODEL_OPTIONS))
        chat_model = OLLAMA_MODEL_OPTIONS[model_label]
        if chat_model is None:
            chat_model = (
                st.text_input("Tag do modelo", value=OLLAMA_CHAT_MODEL).strip() or OLLAMA_CHAT_MODEL
            )
        provider_label = f"Ollama · {chat_model}"
        st.caption(
            "O modelo escolhido (Qwen/Kimi) vale para texto: extração, conferência e "
            "ranking. A leitura de imagem usa sempre o modelo de visão do `.env`."
        )
    else:
        st.caption(
            "A mesma IA faz a extração, a conferência anexo x relato e a busca de "
            "prestadores — sem etapa separada de embedding/reranking."
        )

    st.divider()
    st.subheader("📈 ROI da sessão")
    roi_a, roi_b = st.columns(2)
    roi_a.metric("Casos analisados", st.session_state["cases_analyzed"])
    roi_b.metric("Tempo economizado", _fmt_minutes(st.session_state["saved_minutes_total"]))
    if st.button("Zerar contadores da sessão"):
        st.session_state["saved_minutes_total"] = 0.0
        st.session_state["cases_analyzed"] = 0
        st.session_state["attempts"] = []
        st.rerun()

    st.divider()
    st.subheader("🏥 Base de prestadores")
    st.caption(
        "**Base de trabalho** (usada na análise): a padrão de demonstração, ou suba um "
        "**CSV/Parquet** para trocar. A **base nacional do CNES (27 UFs)** aparece logo abaixo "
        "para **visualizar e baixar** (grande demais para rodar inteira nesta máquina)."
    )

    uploaded = st.file_uploader("Subir base de prestadores (CSV ou Parquet)", type=["csv", "parquet"])
    if uploaded is not None:
        fmt = "Parquet" if uploaded.name.lower().endswith(".parquet") else "CSV"
        try:
            # Cacheado por conteúdo: não re-parseia a cada rerun (ver _load_uploaded_base).
            providers_base = _load_uploaded_base(uploaded.name, uploaded.getvalue())
            st.success(f"{fmt} carregado: {len(providers_base)} prestadores.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"{fmt} inválido ({exc}). Usando a base padrão.")
            providers_base = load_providers()
    else:
        providers_base = load_providers()

    source_label = uploaded.name if uploaded is not None else (
        "sample_data/prestadores.csv" if DEFAULT_CSV_PATH.exists() else "lista fixa (mock_data)"
    )
    with st.expander(f"Ver base atual — {len(providers_base)} prestadores ({source_label})"):
        if len(providers_base) > PREVIEW_MAX:
            st.caption(f"Mostrando as primeiras {PREVIEW_MAX} de {len(providers_base)} linhas.")
        st.dataframe(
            [
                {
                    "Prestador": p.name,
                    "Cidade/UF": f"{p.city}/{p.state}",
                    "Especialidades": ", ".join(p.specialties),
                    "Rede oficial": "Sim" if p.in_official_network else "Não",
                }
                for p in providers_base[:PREVIEW_MAX]
            ],
            hide_index=True,
            use_container_width=True,
        )
    if DEFAULT_CSV_PATH.exists():
        st.download_button(
            "Baixar CSV modelo",
            data=DEFAULT_CSV_PATH.read_bytes(),
            file_name="prestadores.csv",
            mime="text/csv",
        )
    if NATIONAL_PARQUET_PATH.exists():
        _p, _mt = str(NATIONAL_PARQUET_PATH), NATIONAL_PARQUET_PATH.stat().st_mtime
        size_mb = NATIONAL_PARQUET_PATH.stat().st_size / 1_048_576
        total, uf_dist = _national_stats(_p, _mt)
        st.markdown(f"**🇧🇷 Base nacional (CNES · 27 UFs):** {total:,} prestadores".replace(",", "."))
        st.download_button(
            f"⬇️ Baixar base nacional (Parquet · {size_mb:.0f} MB)",
            data=_file_bytes(_p, _mt),
            file_name="prestadores_todas.parquet",
            mime="application/octet-stream",
            help="Todas as 27 UFs do CNES num arquivo só. Abre em pandas/pyarrow "
            "(pd.read_parquet). Dados públicos do CNES.",
            use_container_width=True,
        )
        with st.expander("Ver base nacional (distribuição por UF + amostra)"):
            st.caption("Prestadores por UF:")
            st.dataframe(
                [{"UF": uf, "Prestadores": n} for uf, n in uf_dist],
                hide_index=True, use_container_width=True, height=240,
            )
            st.caption(f"Amostra — primeiras {PREVIEW_MAX} de {total:,} linhas.".replace(",", "."))
            st.dataframe(
                _national_preview(_p, _mt, PREVIEW_MAX),
                hide_index=True, use_container_width=True,
            )

# --------------------------------------------------------------------------- #
# E. Cobertura da rede (base-wide, independe do caso) — sempre disponível.
# --------------------------------------------------------------------------- #
coverage = _coverage_cached(providers_base, f"{source_label}:{len(providers_base)}")
gaps = [cc for cc in coverage if cc.official == 0]
with st.expander(
    f"📊 Cobertura da rede — {len(coverage)} cidade(s)"
    + (f" · ⚠️ {len(gaps)} sem rede oficial" if gaps else " · todas com rede oficial")
):
    st.dataframe(
        [
            {
                "Cidade/UF": f"{cc.city}/{cc.state}",
                "Rede oficial": cc.official,
                "Parceiros": cc.partner,
                "Cobertura": "⚠️ só parceiros" if cc.official == 0 else "✅ oficial",
                "Especialidades": ", ".join(cc.specialties),
            }
            for cc in coverage
        ],
        hide_index=True,
        use_container_width=True,
    )
    if gaps:
        st.warning(
            "Cidades sem prestador de rede oficial (dependem de clínica parceira / "
            "expansão regional): "
            + ", ".join(f"{cc.city}/{cc.state}" for cc in gaps)
        )
    st.caption(
        "Insight estratégico: onde a rede oficial não cobre é onde a atendente hoje "
        "perde mais tempo ligando manualmente — candidatos a novo credenciamento."
    )

# --------------------------------------------------------------------------- #
# Entrada do caso: protocolo (texto) + pedido médico (anexo em imagem OU texto).
# --------------------------------------------------------------------------- #
with st.container(border=True):
    st.subheader("📥 Protocolo e pedido médico")
    case_options = _case_options()
    selected_label = st.selectbox("Caso", list(case_options))
    selected_case = case_options[selected_label]
    synthetic_image = selected_case.image_path if selected_case is not None else None

    col_a, col_b = st.columns(2)
    with col_a:
        default_protocol = selected_case.protocol_text if selected_case is not None else ""
        protocol_text = st.text_area(
            "Texto do protocolo (campo livre do CRM)",
            value=default_protocol,
            height=300,
            placeholder="Cole aqui o texto livre do protocolo...",
        )

    # Pedido médico: 3 origens possíveis — imagem do caso sintético, imagem
    # enviada pelo usuário (anexo) ou texto transcrito.
    uploaded_guide = None
    guide_text = None
    with col_b:
        if synthetic_image is not None:
            st.markdown("**Anexo (pedido médico fotografado)**")
            st.image(synthetic_image, use_container_width=True)
            st.caption("Este caso usa uma guia sintética como anexo — a IA fará OCR/Visão nela.")
        else:
            st.markdown("**Pedido médico** — suba a foto/scan/PDF da guia (anexo) *ou* cole o texto")
            uploaded_guide = st.file_uploader(
                "Anexo: imagem ou PDF da guia SP-SADT", type=["png", "jpg", "jpeg", "pdf"]
            )
            if uploaded_guide is not None:
                if _is_pdf(uploaded_guide):
                    try:
                        png_preview, n_pages = _pdf_first_page_png(uploaded_guide.getvalue())
                        st.image(
                            png_preview,
                            caption=f"Anexo PDF — 1ª de {n_pages} página(s)",
                            use_container_width=True,
                        )
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Não consegui ler o PDF: {exc}")
                else:
                    st.image(uploaded_guide, caption="Anexo enviado", use_container_width=True)
                st.caption("A IA fará OCR/Visão neste anexo (ignora o campo de texto abaixo).")
            guide_text = st.text_area(
                "Pedido médico transcrito (usado se nenhum anexo for enviado)",
                value=(selected_case.guide_text if selected_case is not None else ""),
                height=150,
                disabled=uploaded_guide is not None,
                placeholder="Cole aqui o texto do pedido médico...",
            )

    use_image = synthetic_image is not None or uploaded_guide is not None
    run = st.button(
        "▶️ Analisar protocolo e buscar prestadores", type="primary", use_container_width=True
    )

# --------------------------------------------------------------------------- #
# Execução do pipeline (só no clique). Persiste tudo em session_state para que a
# etapa de aprovação, a troca de prestador e o registro de tentativas funcionem
# nos reruns do Streamlit sem re-chamar a IA.
# --------------------------------------------------------------------------- #
if run:
    if not protocol_text.strip() or (not use_image and not (guide_text or "").strip()):
        st.error("Preencha o protocolo e o pedido médico (suba um anexo ou cole o texto) antes de analisar.")
        st.stop()

    # Resolve a origem do pedido médico.
    if synthetic_image is not None:
        guide_image_path: str | None = synthetic_image
    elif uploaded_guide is not None:
        guide_image_path = _uploaded_to_image_path(uploaded_guide)
    else:
        guide_image_path = None

    timings: dict[str, float] = {}
    try:
        with st.spinner(f"Extraindo dados via {provider_label}..."):
            t0 = time.perf_counter()
            patient = router.extract_patient_info_from_text(
                protocol_text, provider=provider_key, chat_model=chat_model
            )
            if guide_image_path is not None:
                procedure = router.extract_guide_from_image(
                    guide_image_path, provider=provider_key
                )
            else:
                procedure = router.extract_procedure_from_text(
                    guide_text, provider=provider_key, chat_model=chat_model
                )
            timings["extração"] = time.perf_counter() - t0

        case = CaseAnalysis(
            protocol_id=selected_case.id if selected_case else "CUSTOM-0001",
            patient=patient,
            procedure=procedure,
        )

        with st.spinner("Conferindo consistência anexo × relato..."):
            t0 = time.perf_counter()
            try:
                consistent, explanation = check_consistency(
                    patient, procedure, provider=provider_key, chat_model=chat_model
                )
            except Exception as exc:  # noqa: BLE001
                consistent, explanation = None, f"Conferência indisponível: {exc}"
            timings["conferência"] = time.perf_counter() - t0

        with st.spinner(f"Buscando prestadores via {provider_label}..."):
            t0 = time.perf_counter()
            matches = ai_match_providers(
                case, providers_base, provider=provider_key, chat_model=chat_model
            )
            timings["ranking"] = time.perf_counter() - t0
    except Exception as exc:  # noqa: BLE001 - qualquer falha de IA aparece na UI
        st.error(f"Falha ao processar via {provider_label}: {exc}")
        st.stop()

    # Análises derivadas (A/B/C) — puras, sem rede.
    no_local_network = not analytics.has_local_official(patient, providers_base)
    ai_seconds = sum(timings.values())
    time_saving = analytics.estimate_time_saving(
        no_local_network=no_local_network, ai_seconds=ai_seconds
    )
    risk = analytics.retention_risk(patient, no_local_network=no_local_network)
    priority = analytics.triage_priority(patient)

    st.session_state["result"] = {
        "protocol_id": case.protocol_id,
        "protocol_text": protocol_text,
        "used_image": guide_image_path is not None,
        "provider_label": provider_label,
        "patient": patient,
        "procedure": procedure,
        "case": case,
        "consistent": consistent,
        "explanation": explanation,
        "matches": matches,
        "timings": timings,
        "no_local_network": no_local_network,
        "time_saving": time_saving,
        "risk": risk,
        "priority": priority,
    }
    st.session_state["saved_minutes_total"] += time_saving.saved_minutes
    st.session_state["cases_analyzed"] += 1


# --------------------------------------------------------------------------- #
# Render do resultado (a partir do session_state — sobrevive aos reruns).
# Layout linear em cards: tudo visível ao rolar, sem esconder nada em abas.
# --------------------------------------------------------------------------- #
res = st.session_state["result"]

if res is None:
    st.info(
        "**Como usar:** escolha um caso (ou selecione *Personalizado* para colar um "
        "protocolo e **subir a foto da guia**), selecione o provedor de IA à esquerda e "
        "clique em **Analisar**. O painel mostra, para revisão em ~1 minuto: veredito, "
        "tempo economizado, prioridade/SLA, risco de retenção, os dados extraídos com "
        "evidência no texto, a conferência anexo × relato, o ranking de prestadores **no "
        "mapa** e o rascunho de contato para aprovação humana."
    )
    st.stop()

patient: PatientInfo = res["patient"]
procedure: ProcedureRequest = res["procedure"]
case: CaseAnalysis = res["case"]
matches = res["matches"]
consistent = res["consistent"]
explanation = res["explanation"]
time_saving: analytics.TimeSaving = res["time_saving"]
risk: analytics.RetentionRisk = res["risk"]
priority: analytics.Priority = res["priority"]

# -- Resumo executivo: veredito + métricas (A/B/C) --------------------------- #
with st.container(border=True):
    if consistent is False:
        st.error("🔴 **Requer atenção** — possível divergência entre o anexo e o relato do segurado.")
    elif procedure.extraction_confidence < 0.5:
        st.warning("🟠 **Requer atenção** — baixa confiança na leitura do anexo; confira o procedimento.")
    else:
        st.success("🟢 **Pronto para aprovar** — dados consistentes e leitura confiável.")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(
        "Tempo economizado",
        f"{time_saving.saved_minutes:.0f} min",
        delta=f"vs. ~{time_saving.manual_minutes} min manual",
        delta_color="off",
    )
    m2.metric(
        "Tempo de IA (req + resposta)",
        f"{time_saving.ai_seconds:.1f} s",
        delta="chamadas à IA",
        delta_color="off",
    )
    m3.metric("Prioridade", priority.tier, delta=priority.sla, delta_color="off")
    m4.metric("Risco de retenção", risk.level, delta=f"score {risk.score}", delta_color="off")
    m5.metric("Confiança da extração", f"{procedure.extraction_confidence:.0%}")

    cap = (
        f"Protocolo `{res['protocol_id']}` · {res['provider_label']} · tempo de IA por etapa: "
        + " · ".join(f"{k} {v:.1f}s" for k, v in res["timings"].items())
        + f" (total {time_saving.ai_seconds:.1f}s) + ~{time_saving.review_minutes} min de revisão humana."
    )
    st.caption(cap)
    if risk.factors:
        st.caption("Fatores de risco de retenção: " + " · ".join(risk.factors) + f". {priority.rationale}")

# -- 1. Dados extraídos + D. evidência no texto ------------------------------ #
with st.container(border=True):
    st.subheader("1 · Dados extraídos")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Segurado** (do texto do protocolo)")
        st.markdown(_labeled_markdown(patient.model_dump(), _PATIENT_LABELS))
        with st.expander("JSON bruto"):
            st.json(patient.model_dump(), expanded=False)
        badges = []
        if patient.is_urgent:
            badges.append(":orange-badge[Urgente]")
        if patient.is_pregnant:
            badges.append(":orange-badge[Gestante]")
        if patient.accepts_reimbursement is False:
            badges.append(":red-badge[Não aceita reembolso]")
        for city in patient.excluded_cities:
            badges.append(f":red-badge[Não acessa {city}]")
        if badges:
            st.markdown(" ".join(badges))
    with c2:
        st.markdown(f"**Procedimento** (do {'anexo/imagem' if res['used_image'] else 'pedido médico'})")
        st.markdown(_labeled_markdown(procedure.model_dump(), _PROCEDURE_LABELS))
        with st.expander("JSON bruto"):
            st.json(procedure.model_dump(), expanded=False)
        st.progress(
            procedure.extraction_confidence,
            text=f"Confiança da extração: {procedure.extraction_confidence:.0%}",
        )

    with st.expander("🔎 Evidência: de onde a IA tirou cada dado (realçado no protocolo)"):
        html_text, found = analytics.highlight_evidence_html(res["protocol_text"], patient)
        if found:
            chips = " ".join(
                f'<span style="background:{analytics._FIELD_COLORS.get(lab, "#e5e7eb")};'
                f'color:#111;padding:1px 6px;border-radius:8px;margin-right:4px;font-size:0.85em">'
                f"{lab}</span>"
                for lab in found
            )
            st.markdown("Campos localizados no texto: " + chips, unsafe_allow_html=True)
        else:
            st.caption("Nenhum campo casou literalmente com o texto (a IA pode ter parafraseado).")
        st.markdown(
            f'<div style="line-height:1.6;font-size:0.92em;border:1px solid rgba(128,128,128,.25);'
            f'border-radius:8px;padding:12px">{html_text}</div>',
            unsafe_allow_html=True,
        )

# -- 2. Conferência anexo x relato ------------------------------------------- #
with st.container(border=True):
    st.subheader("2 · Conferência: anexo × relato do segurado")
    if consistent is True:
        st.success(f"Consistente — {explanation}")
    elif consistent is False:
        st.error(f"⚠️ Possível divergência entre o anexo e o relato do segurado — {explanation}")
    else:
        st.warning(explanation)

# -- 3. Prestadores + mapa (visível, logo abaixo da tabela) ------------------ #
with st.container(border=True):
    st.subheader("3 · Prestadores (a IA lê a base e ranqueia)")
    if not matches:
        st.error("Nenhum prestador recomendado pela IA para este caso.")
    else:
        if res["no_local_network"]:
            st.info(
                f"Nenhum prestador de rede oficial em {patient.city}/{patient.state or ''} — "
                "busca expandida para a região (é aqui que hoje começa a busca manual por telefone)."
            )
        st.dataframe(
            [
                {
                    "#": i + 1,
                    "Prestador": m.provider.name,
                    "Cidade/UF": f"{m.provider.city}/{m.provider.state}",
                    "Distância (km)": m.distance_km if m.distance_km is not None else "—",
                    "Procedimento": _AVAIL_ICON.get(m.procedure_availability or "", "—"),
                    "Rede oficial": "Sim" if m.provider.in_official_network else "Não",
                    "Fit score (IA)": round(m.final_score, 2),
                    "Motivo": m.reason,
                }
                for i, m in enumerate(matches)
            ],
            hide_index=True,
            use_container_width=True,
        )
        st.caption(
            "Coluna **Procedimento**: ✅ confirmado = código TUSS do pedido bate com o do "
            "prestador · 🟡 provável = nome equivalente · ⚠️ incerto = sem certeza pelos dados."
        )

        client_coords = geocode_city(patient.city, patient.state)
        points = []
        for i, m in enumerate(matches):
            p = m.provider
            if p.latitude is not None and p.longitude is not None:
                points.append({
                    "lat": p.latitude, "lon": p.longitude,
                    "nome": f"{i + 1}. {p.name}",
                    "info": f"{p.city}/{p.state}" + (f" · {m.distance_km} km" if m.distance_km is not None else ""),
                    "color": [0, 153, 93],  # verde Unimed (prestador)
                })
        if client_coords:
            points.append({
                "lat": client_coords[0], "lon": client_coords[1],
                "nome": "Cliente", "info": f"{patient.city}/{patient.state or ''}",
                "color": [42, 120, 214],  # azul (cliente) — contraste seguro p/ daltonismo
            })

        st.markdown("**🗺️ Mapa** — 🟢 prestadores sugeridos · 🔵 cliente (centroide da cidade)")
        if points:
            import pydeck as pdk

            lats = [pt["lat"] for pt in points]
            lons = [pt["lon"] for pt in points]
            span = max(max(lats) - min(lats), max(lons) - min(lons))
            zoom = 11 if span < 0.1 else 9 if span < 0.6 else 7 if span < 3 else 5
            view = pdk.ViewState(
                latitude=sum(lats) / len(lats), longitude=sum(lons) / len(lons), zoom=zoom
            )
            layer = pdk.Layer(
                "ScatterplotLayer",
                data=points,
                get_position="[lon, lat]",
                get_fill_color="color",
                get_radius=140,
                radius_min_pixels=8,
                radius_max_pixels=22,
                pickable=True,
            )
            st.pydeck_chart(pdk.Deck(
                layers=[layer],
                initial_view_state=view,
                map_style=None,
                tooltip={"text": "{nome}\n{info}"},
            ))
        else:
            st.caption(
                "Sem coordenadas para este caso (cidade fora da tabela de centroides ou "
                "prestadores sem lat/long no CSV) — o mapa aparece quando há coordenadas."
            )

# -- 4. Rascunho (prestador escolhível) -------------------------------------- #
with st.container(border=True):
    st.subheader("4 · Rascunho de contato (aguardando aprovação humana)")
    if not matches:
        st.caption("Sem prestador para gerar rascunho.")
    else:
        names = [f"{i + 1}. {m.provider.name} — {m.provider.city}/{m.provider.state}"
                 for i, m in enumerate(matches)]
        chosen_idx = st.selectbox(
            "Prestador a contatar", range(len(matches)),
            format_func=lambda i: names[i], key="chosen_provider",
        )
        chosen = matches[chosen_idx].provider
        email_draft = build_email_draft(case, chosen)
        whatsapp_draft = build_whatsapp_draft(case, chosen)
        sub_email, sub_whatsapp = st.tabs(["E-mail", "WhatsApp"])
        with sub_email:
            st.text(f"Para: {email_draft.to}\nAssunto: {email_draft.subject}")
            st.code(email_draft.body, language=None)
        with sub_whatsapp:
            st.text(f"Para: {whatsapp_draft.to}")
            st.code(whatsapp_draft.body, language=None)

# -- 5. Aprovação humana + F. registro de tentativas ------------------------- #
with st.container(border=True):
    st.subheader("5 · Aprovação humana")
    if not matches:
        st.caption("Sem prestador para aprovar contato.")
    else:
        chosen = matches[st.session_state.get("chosen_provider", 0)].provider
        st.markdown(f"Prestador selecionado: **{chosen.name}** — {chosen.city}/{chosen.state}")

        def _log_attempt(channel: str, status: str) -> None:
            st.session_state["attempts"].append({
                "Hora": datetime.now().strftime("%H:%M:%S"),
                "Protocolo": res["protocol_id"],
                "Prestador": chosen.name,
                "Cidade/UF": f"{chosen.city}/{chosen.state}",
                "Canal": channel,
                "Status": status,
            })

        b1, b2, b3 = st.columns(3)
        if b1.button("✅ Aprovar e enviar (simulado)", use_container_width=True):
            _log_attempt("e-mail/WhatsApp", "enviado (simulado)")
            st.success(
                f"[SIMULADO] Mensagem enviada para {chosen.name}. Em produção, aqui entra a "
                "integração real de e-mail/WhatsApp. Tentativa registrada abaixo."
            )
        if b2.button("📵 Registrar tentativa sem sucesso", use_container_width=True):
            _log_attempt("telefone", "sem sucesso")
            st.info(f"Tentativa sem sucesso registrada para {chosen.name}. Selecione o próximo prestador.")
        if b3.button("✋ Cancelar", use_container_width=True):
            st.info("Envio cancelado. Nenhuma mensagem foi enviada.")

# --------------------------------------------------------------------------- #
# F. Registro estruturado de tentativas (sessão) — substitui o bloco de notas.
# --------------------------------------------------------------------------- #
if st.session_state["attempts"]:
    with st.container(border=True):
        st.subheader("🗂️ Registro de tentativas de contato (sessão)")
        st.caption(
            "Substitui o bloco de notas em texto livre do processo atual: cada tentativa "
            "fica estruturada e rastreável, e pode retroalimentar o histórico do prestador."
        )
        st.dataframe(st.session_state["attempts"], hide_index=True, use_container_width=True)

        header = "Hora;Protocolo;Prestador;Cidade/UF;Canal;Status\n"
        rows = "\n".join(
            ";".join(str(a[k]) for k in ["Hora", "Protocolo", "Prestador", "Cidade/UF", "Canal", "Status"])
            for a in st.session_state["attempts"]
        )
        st.download_button(
            "Baixar registro (CSV)",
            data=(header + rows).encode("utf-8"),
            file_name="tentativas_contato.csv",
            mime="text/csv",
        )
