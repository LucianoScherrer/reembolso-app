"""Carrega a base de prestadores de um CSV editável (Excel), com fallback.

A ideia é que qualquer pessoa da operação consiga trocar a base sem mexer em
código: basta editar `sample_data/prestadores.csv` no Excel. Se o CSV não
existir ou estiver vazio, cai para a lista fixa em `mock_data.py`.

Formato do CSV (delimitador ";", amigável ao Excel em português):
    nome;cidade;uf;especialidades;procedimentos;telefone;email;rede_oficial;historico_sucesso

- especialidades e procedimentos: vários itens separados por "|"
- rede_oficial: sim/nao (também aceita true/false, 1/0)
- historico_sucesso: número de 0 a 1 (aceita vírgula ou ponto decimal)
- email: pode ficar vazio
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ..models import Provider
from .mock_data import MOCK_PROVIDERS

DEFAULT_CSV_PATH = Path(__file__).resolve().parents[2] / "sample_data" / "prestadores.csv"

_TRUE_VALUES = {"sim", "s", "true", "1", "verdadeiro", "x"}


def _parse_list(raw: str) -> list[str]:
    return [item.strip() for item in (raw or "").split("|") if item.strip()]


def _parse_bool(raw: str) -> bool:
    return (raw or "").strip().lower() in _TRUE_VALUES


def _parse_float(raw: str, default: float = 0.5) -> float:
    raw = (raw or "").strip().replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return default


def _parse_coord(raw: str) -> float | None:
    raw = (raw or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _row_to_provider(row: dict[str, str]) -> Provider:
    email = (row.get("email") or "").strip()
    address = (row.get("endereco") or "").strip()
    return Provider(
        name=(row.get("nome") or "").strip(),
        city=(row.get("cidade") or "").strip(),
        state=(row.get("uf") or "").strip(),
        specialties=_parse_list(row.get("especialidades", "")),
        procedures=_parse_list(row.get("procedimentos", "")),
        tuss_codes=_parse_list(row.get("codigos_tuss", "")),
        phone=(row.get("telefone") or "").strip(),
        email=email or None,
        in_official_network=_parse_bool(row.get("rede_oficial", "")),
        past_success_rate=_parse_float(row.get("historico_sucesso", "")),
        address=address or None,
        latitude=_parse_coord(row.get("latitude", "")),
        longitude=_parse_coord(row.get("longitude", "")),
    )


def parse_providers_csv(text: str) -> list[Provider]:
    """Converte o conteúdo de um CSV (texto) em uma lista de `Provider`.

    Usado tanto pelo carregamento de arquivo quanto pelo upload no Streamlit.
    """
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    providers = [_row_to_provider(row) for row in reader if (row.get("nome") or "").strip()]
    if not providers:
        raise ValueError("CSV sem nenhuma linha de prestador válida.")
    return providers


def parse_providers_parquet(data: bytes) -> list[Provider]:
    """Converte os bytes de um arquivo Parquet em uma lista de `Provider`.

    Mesmo schema de colunas do CSV (nome, cidade, uf, especialidades, ...);
    colunas extras como `fonte` são ignoradas. Usado pelo upload no Streamlit e
    por `load_providers` quando o caminho termina em `.parquet`. `pyarrow` é
    importado aqui para não ser dependência do caminho CSV.
    """
    import pyarrow.parquet as pq  # import tardio: só quem usa parquet paga o custo.

    # Itera em lotes em vez de materializar a tabela inteira com to_pylist(): em
    # bases grandes (centenas de milhares de linhas) o to_pylist() de uma vez gera
    # um pico de memória enorme. O lote limita esse pico a `batch_size` linhas.
    pf = pq.ParquetFile(io.BytesIO(data))
    providers: list[Provider] = []
    for batch in pf.iter_batches(batch_size=20_000):
        for row in batch.to_pylist():
            if str(row.get("nome") or "").strip():
                providers.append(
                    _row_to_provider({k: ("" if v is None else str(v)) for k, v in row.items()})
                )
    if not providers:
        raise ValueError("Parquet sem nenhuma linha de prestador válida.")
    return providers


def load_providers(path: str | Path | None = None) -> list[Provider]:
    """Carrega a base de um CSV ou Parquet; se não houver, usa a lista fixa (mock_data)."""
    base_path = Path(path) if path else DEFAULT_CSV_PATH
    if not base_path.exists():
        return MOCK_PROVIDERS
    try:
        if base_path.suffix.lower() == ".parquet":
            return parse_providers_parquet(base_path.read_bytes())
        return parse_providers_csv(base_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return MOCK_PROVIDERS
