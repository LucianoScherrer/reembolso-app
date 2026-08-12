"""Junta todas as bases de prestadores (exceto a 100% sintética) num único
arquivo **Parquet**.

Por quê Parquet
---------------
As bases reais do CNES já somam dezenas de milhares de linhas (MG ~48k, SP+região
~39k). Em CSV isso é ~9 MB cada; em Parquet o mesmo conteúdo fica bem menor
(colunar + compressão) e carrega mais rápido no app. O Streamlit passa a aceitar
upload de `.parquet` além de `.csv` (ver `base_loader.parse_providers_parquet`).

O que entra
-----------
Junta, nesta ordem de prioridade (a 1ª ocorrência de cada prestador vence no
dedupe por chave natural nome+cidade+uf+endereço):

    prestadores.csv            # CNES SP capital, com procedimentos/tuss/histórico sintéticos (mais rico)
    prestadores_sp_regiao.csv  # CNES SP capital + cidades próximas
    prestadores_cnes_sp.csv    # CNES SP cru
    prestadores_mg.csv         # CNES MG inteiro
    prestadores_pr.csv         # CNES PR inteiro
    prestadores_sc.csv         # CNES SC inteiro
    prestadores_go.csv         # CNES GO inteiro
    prestadores_df.csv         # CNES DF inteiro

A base `prestadores_sintetico.csv` (100% fictícia) fica **de fora** de propósito.

Cada linha ganha uma coluna `fonte` com o nome do CSV de origem, para rastrear
sobreposições. As demais colunas são preservadas como texto (mesma semântica do
CSV que o `base_loader` já lê: listas separadas por "|", decimais com vírgula).

Uso
---
    cd poc
    python scripts/build_parquet_base.py
    python scripts/build_parquet_base.py --out sample_data/prestadores_todas.parquet
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "sample_data"

# Ordem = prioridade no dedupe (primeiro vence).
FONTES = [
    "prestadores.csv",
    "prestadores_sp_regiao.csv",
    "prestadores_cnes_sp.csv",
    "prestadores_mg.csv",
    "prestadores_pr.csv",
    "prestadores_sc.csv",
    "prestadores_go.csv",
    "prestadores_df.csv",
    "prestadores_rs.csv",
    "prestadores_rj.csv",
    "prestadores_es.csv",
    "prestadores_ms.csv",
    # Nordeste
    "prestadores_ba.csv",
    "prestadores_pe.csv",
    "prestadores_ce.csv",
    "prestadores_ma.csv",
    "prestadores_rn.csv",
    "prestadores_pb.csv",
    "prestadores_al.csv",
    "prestadores_se.csv",
    "prestadores_pi.csv",
    # Centro-Oeste restante
    "prestadores_mt.csv",
    # Norte
    "prestadores_ro.csv",
    "prestadores_ac.csv",
    "prestadores_am.csv",
    "prestadores_rr.csv",
    "prestadores_pa.csv",
    "prestadores_ap.csv",
    "prestadores_to.csv",
]

# Chave natural para deduplicar o mesmo estabelecimento entre bases que se
# sobrepõem (SP capital aparece em três das quatro).
CHAVE = ["nome", "cidade", "uf", "endereco"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--out", default=str(SAMPLE_DIR / "prestadores_todas.parquet"),
        help="caminho do Parquet de saída.",
    )
    args = ap.parse_args()

    frames = []
    for fonte in FONTES:
        caminho = SAMPLE_DIR / fonte
        if not caminho.exists():
            print(f"  aviso: {fonte} não encontrado, pulando.", file=sys.stderr)
            continue
        # dtype=str + keep_default_na=False: preserva tudo como texto e mantém
        # vazios como "" (não NaN), igual ao que o base_loader espera.
        df = pd.read_csv(caminho, sep=";", dtype=str, keep_default_na=False)
        df["fonte"] = fonte
        frames.append(df)
        print(f"  {fonte}: {len(df)} linhas", file=sys.stderr)

    if not frames:
        print("Nenhuma base encontrada para juntar.", file=sys.stderr)
        return 1

    todas = pd.concat(frames, ignore_index=True)
    antes = len(todas)
    # Mantém a 1ª ocorrência (ordem de prioridade das FONTES).
    todas = todas.drop_duplicates(subset=CHAVE, keep="first").reset_index(drop=True)
    removidas = antes - len(todas)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    todas.to_parquet(out, index=False)

    n_cidades = todas["cidade"].nunique()
    print(
        f"OK: {len(todas)} prestadores ({removidas} duplicados removidos) em "
        f"{n_cidades} cidades gravados em {out}",
        file=sys.stderr,
    )
    print("Distribuição por fonte:", file=sys.stderr)
    for fonte, n in todas["fonte"].value_counts().items():
        print(f"  {fonte}: {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
