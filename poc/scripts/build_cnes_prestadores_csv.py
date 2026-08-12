"""Gera um `prestadores.csv` real a partir do CNES (Cadastro Nacional de
Estabelecimentos de Saúde), via API pública de Dados Abertos do Ministério da
Saúde.

Motivação
---------
A base de demo em `sample_data/prestadores.csv` é 100% sintética. O CNES é a
base pública definitiva de "quem existe e onde" no Brasil: nome, endereço,
município, telefone, e-mail e (quando cadastrado) latitude/longitude reais.
Este script baixa os estabelecimentos de um ou mais municípios -- ou de um
estado inteiro (`--uf`) -- e os converte para o MESMO schema que o app já lê
(`base_loader.py`).

O que é real x sintético
------------------------
- REAL (vem do CNES): nome, cidade, uf, telefone, email, endereço, lat/long,
  e a "especialidade" derivada do tipo de unidade.
- SINTÉTICO (o CNES não expõe isso por estabelecimento): `procedimentos`,
  `codigos_tuss` e `historico_sucesso`. Por padrão `codigos_tuss` fica VAZIO
  (o matching cai no palpite da IA, como já previsto no código). Use
  `--tuss-sintetico` para preencher um TUSS plausível por tipo de unidade,
  só para deixar a demo mais rica -- deixando claro que é fabricado.

`rede_oficial` sai como "nao" por padrão: o CNES não é a rede credenciada da
operadora, então tratamos esses prestadores como "base própria/expandida".

Nomes de município
------------------
A API do CNES devolve só o `codigo_municipio` (6 dígitos IBGE), nunca o nome.
Para o modo `--uf` (estado inteiro), o nome de cada cidade é resolvido baixando
a lista de municípios do estado da API pública do IBGE -- assim não é preciso
manter um dicionário manual de centenas de municípios.

Uso
---
    cd poc
    python scripts/build_cnes_prestadores_csv.py                     # SP capital, ate 200
    python scripts/build_cnes_prestadores_csv.py --municipios sp-capital,campinas,santos
    python scripts/build_cnes_prestadores_csv.py --municipios 355030 --max 500
    python scripts/build_cnes_prestadores_csv.py --uf mg              # MG INTEIRO (base completa)
    python scripts/build_cnes_prestadores_csv.py --uf mg --max 2000   # MG, mas limitado
    python scripts/build_cnes_prestadores_csv.py --tuss-sintetico --out sample_data/prestadores.csv

Depois é só apontar o app/pipeline para o CSV gerado:
    python main.py --prestadores sample_data/prestadores_mg.csv
    streamlit run app_streamlit.py            # se voce sobrescreveu o prestadores.csv

Base grande (estado inteiro): o pipeline pré-filtra os prestadores pela cidade
do beneficiário antes de chamar a IA (ver `providers/search.py`), então uma
base estadual não estoura o contexto do modelo -- a IA só vê os candidatos da
região do segurado.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos"
IBGE_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios"
PAGE_SIZE = 20  # a API ignora limit>20; a página real é sempre 20.

# Municípios por apelido -> código IBGE de 6 dígitos (o que o CNES usa).
# Atalhos para os municípios mais usados nas demos; qualquer outro pode ser
# passado direto pelo código de 6 dígitos, ou via `--uf` (estado inteiro).
MUNICIPIOS = {
    # SP
    "sp-capital": "355030",
    "sao-paulo": "355030",
    "campinas": "350950",
    "santos": "354850",
    "guarulhos": "351880",
    "ribeirao-preto": "354340",
    "sjc": "354990",
    "sao-jose-dos-campos": "354990",
    "sorocaba": "355220",
    "osasco": "353440",
    # MG
    "bh": "310620",
    "belo-horizonte": "310620",
    "uberlandia": "317020",
    "contagem": "311860",
    "juiz-de-fora": "313670",
    "betim": "310670",
    "montes-claros": "314330",
    "uberaba": "317010",
    # GO (casos de demo)
    "goiania": "520870",
    "goianesia": "520880",
    "ceres": "520520",
}

# Código IBGE -> nome canônico da cidade, para os atalhos acima. No modo `--uf`,
# este mapa é COMPLETADO em runtime com a lista do IBGE (todos os municípios do
# estado), então não precisa ser exaustivo.
CODIGO_NOME = {
    "355030": "São Paulo",
    "350950": "Campinas",
    "354850": "Santos",
    "351880": "Guarulhos",
    "354340": "Ribeirão Preto",
    "354990": "São José dos Campos",
    "355220": "Sorocaba",
    "353440": "Osasco",
    "310620": "Belo Horizonte",
    "317020": "Uberlândia",
    "311860": "Contagem",
    "313670": "Juiz de Fora",
    "310670": "Betim",
    "314330": "Montes Claros",
    "317010": "Uberaba",
    "520870": "Goiânia",
    "520880": "Goianésia",
    "520520": "Ceres",
}

# codigo_uf (IBGE, 2 dígitos) -> sigla da UF (as 27 unidades da federação).
UF_SIGLA = {
    11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO",
    21: "MA", 22: "PI", 23: "CE", 24: "RN", 25: "PB", 26: "PE", 27: "AL",
    28: "SE", 29: "BA", 31: "MG", 32: "ES", 33: "RJ", 35: "SP",
    41: "PR", 42: "SC", 43: "RS", 50: "MS", 51: "MT", 52: "GO", 53: "DF",
}
# Sigla -> código de UF (para aceitar `--uf mg` além de `--uf 31`).
SIGLA_UF = {sigla: cod for cod, sigla in UF_SIGLA.items()}

# codigo_tipo_unidade (CNES) -> (especialidade, procedimentos genéricos, tuss plausível).
# A especialidade/procedimento são uma leitura grosseira do TIPO de unidade --
# o CNES não traz a lista fina de procedimentos por estabelecimento.
TIPO_UNIDADE = {
    2:  ("Atenção Básica",            ["Consulta clínica geral"],                 ["10101012"]),
    4:  ("Policlínica",               ["Consulta de especialidades"],             ["10101039"]),
    5:  ("Hospital Geral",            ["Internação", "Pronto atendimento"],       ["10101012"]),
    7:  ("Hospital Especializado",    ["Internação especializada"],               ["10101039"]),
    15: ("Unidade Mista",             ["Consulta", "Pronto atendimento"],         ["10101012"]),
    20: ("Pronto-Socorro Geral",      ["Pronto atendimento"],                     ["10101012"]),
    21: ("Pronto-Socorro Especializado", ["Pronto atendimento especializado"],    ["10101039"]),
    22: ("Consultório Isolado",       ["Consulta em consultório"],                ["10101012"]),
    36: ("Clínica/Centro de Especialidade", ["Consulta de especialidade"],        ["10101039"]),
    39: ("Apoio Diagnóstico/SADT",    ["Exames de imagem", "Exames laboratoriais"], ["40901220"]),
    40: ("Unidade Móvel",             ["Atendimento móvel"],                      []),
    43: ("Farmácia",                  ["Dispensação"],                            []),
    45: ("Unidade de Saúde da Família", ["Consulta de família"],                 ["10101012"]),
    62: ("Hospital-Dia",             ["Procedimentos em hospital-dia"],          ["10101039"]),
    69: ("Hemoterapia/Hematologia",   ["Hemoterapia"],                            []),
    70: ("CAPS (Saúde Mental)",       ["Atendimento psicossocial"],               []),
    73: ("Pronto Atendimento",        ["Pronto atendimento"],                     ["10101012"]),
}

# Conjunto padrão de tipos "úteis" para o caso de regulação/SADT do projeto.
TIPOS_PADRAO = {4, 5, 7, 20, 21, 22, 36, 39, 62, 73}


def _get_json(url: str, timeout: int, tentativas: int = 4) -> dict | list:
    """GET com backoff simples e descompressão gzip (o IBGE responde comprimido)."""
    req = urllib.request.Request(
        url, headers={"accept": "application/json", "Accept-Encoding": "identity"}
    )
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            if raw[:2] == b"\x1f\x8b":  # magic gzip -- alguns endpoints ignoram identity
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
            return json.loads(raw)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if i == tentativas - 1:
                raise
            espera = 2 ** i
            print(f"  ! falha ({exc}); tentando de novo em {espera}s", file=sys.stderr)
            time.sleep(espera)
    return {}


def _get_page(filtro: str, offset: int, timeout: int) -> list[dict]:
    """Uma página (20 itens) da API. `filtro` é o par de query (codigo_municipio/uf)."""
    url = f"{API}?{filtro}&limit={PAGE_SIZE}&offset={offset}"
    data = _get_json(url, timeout)
    return data.get("estabelecimentos", []) if isinstance(data, dict) else []


def carregar_nomes_ibge(uf_cod: int, timeout: int) -> dict[str, str]:
    """Mapa código IBGE de 6 dígitos -> nome do município, para um estado inteiro.

    A API do IBGE devolve o id de 7 dígitos (com dígito verificador); o CNES usa
    os 6 primeiros. Truncamos para casar os dois.
    """
    url = IBGE_MUNICIPIOS.format(uf=uf_cod)
    municipios = _get_json(url, timeout)
    nomes = {str(m["id"])[:6]: m["nome"] for m in municipios}
    print(f"  IBGE: {len(nomes)} municípios de {UF_SIGLA.get(uf_cod, uf_cod)}", file=sys.stderr)
    return nomes


def _ativo(est: dict) -> bool:
    return not (est.get("codigo_motivo_desabilitacao_estabelecimento") or "").strip()


def _coord(valor) -> str:
    """Formata coordenada com vírgula decimal (padrão do CSV pt-BR); vazio se nula."""
    if valor in (None, ""):
        return ""
    return str(valor).replace(".", ",")


def _nome(est: dict) -> str:
    return (est.get("nome_fantasia") or est.get("nome_razao_social") or "").strip().title()


def _endereco(est: dict) -> str:
    partes = [
        (est.get("endereco_estabelecimento") or "").strip(),
        (est.get("numero_estabelecimento") or "").strip(),
        (est.get("bairro_estabelecimento") or "").strip(),
    ]
    return ", ".join(p for p in partes if p)


def _sucesso_sintetico(codigo_cnes) -> str:
    """Histórico de sucesso fabricado, porém estável por estabelecimento (0,55-0,90)."""
    base = 0.55 + (int(codigo_cnes) % 36) / 100.0
    return f"{base:.2f}".replace(".", ",")


def _cidade(est: dict, nomes: dict[str, str]) -> str:
    codigo = str(est.get("codigo_municipio") or "")
    return nomes.get(codigo) or CODIGO_NOME.get(codigo) or f"Município {codigo}"


def coletar(
    filtro: str,
    tipos: set[int],
    somente_com_geo: bool,
    max_itens: int | None,
    timeout: int,
    pausa: float,
    rotulo: str,
):
    """Pagina um filtro (município ou UF) e vai *gerando* os estabelecimentos
    válidos, um a um -- para que o chamador possa gravar em disco de forma
    incremental (uma base estadual é grande; assim um kill no meio não perde o
    que já foi coletado, e dá para acompanhar o arquivo crescer)."""
    total = 0
    offset = 0
    vazias = 0
    while max_itens is None or total < max_itens:
        pagina = _get_page(filtro, offset, timeout)
        if not pagina:
            vazias += 1
            if vazias >= 2:  # duas páginas vazias seguidas = fim
                break
            offset += PAGE_SIZE
            continue
        vazias = 0
        for est in pagina:
            if not _ativo(est):
                continue
            if est.get("codigo_tipo_unidade") not in tipos:
                continue
            if somente_com_geo and not est.get("latitude_estabelecimento_decimo_grau"):
                continue
            yield est
            total += 1
            if max_itens is not None and total >= max_itens:
                break
        offset += PAGE_SIZE
        print(f"  {rotulo}: {total} selecionados (offset {offset})", file=sys.stderr)
        time.sleep(pausa)


def para_linha(est: dict, nomes: dict[str, str], tuss_sintetico: bool, rede_oficial: str) -> dict:
    tipo = est.get("codigo_tipo_unidade")
    especialidade, procedimentos, tuss = TIPO_UNIDADE.get(
        tipo, ("Estabelecimento de Saúde", ["Atendimento"], [])
    )
    return {
        "nome": _nome(est),
        "cidade": _cidade(est, nomes),
        "uf": UF_SIGLA.get(est.get("codigo_uf"), ""),
        "especialidades": especialidade,
        "procedimentos": "|".join(procedimentos),
        "codigos_tuss": "|".join(tuss) if tuss_sintetico else "",
        "telefone": (est.get("numero_telefone_estabelecimento") or "").strip(),
        "email": (est.get("endereco_email_estabelecimento") or "").strip().lower(),
        "rede_oficial": rede_oficial,
        "historico_sucesso": _sucesso_sintetico(est.get("codigo_cnes", 0)),
        "endereco": _endereco(est),
        "latitude": _coord(est.get("latitude_estabelecimento_decimo_grau")),
        "longitude": _coord(est.get("longitude_estabelecimento_decimo_grau")),
    }


CAMPOS = [
    "nome", "cidade", "uf", "especialidades", "procedimentos", "codigos_tuss",
    "telefone", "email", "rede_oficial", "historico_sucesso", "endereco",
    "latitude", "longitude",
]


def _resolver_uf(valor: str) -> int:
    """Aceita `--uf mg`, `--uf MG` ou `--uf 31`."""
    valor = valor.strip().lower()
    if valor.upper() in SIGLA_UF:
        return SIGLA_UF[valor.upper()]
    if valor.isdigit() and int(valor) in UF_SIGLA:
        return int(valor)
    raise SystemExit(f"UF inválida: {valor!r}. Use sigla (mg) ou código IBGE (31).")


def _saida_padrao(uf_cod: int | None) -> Path:
    base = Path(__file__).resolve().parents[1] / "sample_data"
    nome = f"prestadores_{UF_SIGLA[uf_cod].lower()}.csv" if uf_cod else "prestadores_cnes_sp.csv"
    return base / nome


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera prestadores.csv a partir do CNES.")
    ap.add_argument(
        "--municipios", default="sp-capital",
        help="apelidos (sp-capital,bh,...) ou códigos IBGE de 6 dígitos, separados por vírgula.",
    )
    ap.add_argument(
        "--uf", default="",
        help="estado inteiro: sigla (mg) ou código IBGE (31). Ignora --municipios.",
    )
    ap.add_argument(
        "--max", type=int, default=None,
        help="máximo de prestadores no total. Vazio = sem limite (base completa).",
    )
    ap.add_argument(
        "--tipos", default="",
        help="códigos de tipo de unidade a incluir (ex.: 22,36,39). Vazio = conjunto padrão.",
    )
    ap.add_argument(
        "--todos-tipos", action="store_true",
        help="incluir TODOS os tipos de unidade (farmácia, unidade móvel, etc.).",
    )
    ap.add_argument(
        "--com-geo", dest="com_geo", action="store_true", default=True,
        help="manter só estabelecimentos com latitude/longitude (padrão).",
    )
    ap.add_argument(
        "--sem-geo", dest="com_geo", action="store_false",
        help="incluir também estabelecimentos sem coordenadas.",
    )
    ap.add_argument(
        "--tuss-sintetico", action="store_true",
        help="preencher codigos_tuss com um valor plausível por tipo (FABRICADO).",
    )
    ap.add_argument("--rede-oficial", default="nao", help='valor da coluna rede_oficial (default "nao").')
    ap.add_argument("--timeout", type=int, default=40, help="timeout por requisição (s).")
    ap.add_argument("--pausa", type=float, default=0.3, help="pausa entre páginas (s), para não martelar a API.")
    ap.add_argument("--out", default="", help="caminho do CSV de saída.")
    args = ap.parse_args()

    if args.todos_tipos:
        tipos = set(TIPO_UNIDADE) | {int(t) for t in args.tipos.split(",") if t.strip()}
    else:
        tipos = {int(t) for t in args.tipos.split(",") if t.strip()} or TIPOS_PADRAO

    uf_cod = _resolver_uf(args.uf) if args.uf else None
    out = Path(args.out) if args.out else _saida_padrao(uf_cod)

    # Mapa código -> nome do município. No modo UF, vem completo do IBGE.
    nomes = dict(CODIGO_NOME)
    if uf_cod is not None:
        nomes.update(carregar_nomes_ibge(uf_cod, args.timeout))

    print(f"Modo: {'UF ' + UF_SIGLA[uf_cod] if uf_cod else 'municípios'} | tipos: {sorted(tipos)} "
          f"| max: {args.max or 'sem limite'} | com_geo: {args.com_geo} "
          f"| tuss_sintetico: {args.tuss_sintetico}", file=sys.stderr)

    linhas: list[dict] = []
    if uf_cod is not None:
        ests = coletar(
            f"codigo_uf={uf_cod}", tipos, args.com_geo,
            max_itens=args.max, timeout=args.timeout, pausa=args.pausa,
            rotulo=UF_SIGLA[uf_cod],
        )
        linhas.extend(para_linha(e, nomes, args.tuss_sintetico, args.rede_oficial) for e in ests)
    else:
        municipios = []
        for item in args.municipios.split(","):
            item = item.strip().lower()
            if item:
                municipios.append(MUNICIPIOS.get(item, item))
        for municipio in municipios:
            if args.max is not None and len(linhas) >= args.max:
                break
            restante = None if args.max is None else args.max - len(linhas)
            ests = coletar(
                f"codigo_municipio={municipio}", tipos, args.com_geo,
                max_itens=restante, timeout=args.timeout, pausa=args.pausa,
                rotulo=municipio,
            )
            linhas.extend(para_linha(e, nomes, args.tuss_sintetico, args.rede_oficial) for e in ests)

    if not linhas:
        print("Nenhum estabelecimento passou nos filtros. Ajuste --tipos ou use --sem-geo.", file=sys.stderr)
        return 1

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS, delimiter=";")
        writer.writeheader()
        writer.writerows(linhas)

    com_geo = sum(1 for l in linhas if l["latitude"])
    cidades = len({l["cidade"] for l in linhas})
    print(f"\nOK: {len(linhas)} prestadores em {cidades} cidades gravados em {out}", file=sys.stderr)
    print(f"    {com_geo} com coordenadas | rede_oficial={args.rede_oficial} | "
          f"tuss {'preenchido (sintético)' if args.tuss_sintetico else 'vazio'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
