"""Casos sintéticos de protocolo, para o app Streamlit e para testes.

Cada caso simula dois textos que hoje a atendente lê manualmente:
`protocol_text` (o campo de texto livre do CRM) e `guide_text` (o pedido
médico já transcrito -- em produção viria de OCR/visão sobre a guia
fotografada; aqui simulamos como texto para não depender de imagens reais).

Nomes, telefones e e-mails são fictícios.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class SyntheticCase:
    id: str
    title: str
    protocol_text: str
    guide_text: str = ""
    image_path: str | None = None


SYNTHETIC_CASES: list[SyntheticCase] = [
    SyntheticCase(
        id="gestante-goianesia",
        title="Gestante em Goianésia — teste ergométrico urgente",
        protocol_text="""\
*Solicitação de medicação: ( ) SIM (X) NÃO
*Cidade / UF em que reside o segurado: Goianésia (também aceita Ceres) - Goiânia não pois é longe
*Aceita reembolso: ( ) SIM (X) NÃO

** INFORMAÇÕES IMPORTANTES **
*Peso paciente? 68kg
*Altura paciente? 1,60
*Faz uso de Medicação? (X) SIM Qual? Ácido fólico
*Gestante ( X ) SIM Quantas Semanas? 24

*Manifestação do Segurado: Prezados, a segurada informa que está grávida e com
urgência para fazer o exame de teste ergométrico em razão de acompanhamento
pré-admissional. Precisa concluir os exames o quanto antes pois o prazo do
processo seletivo encerra em breve. Não tem condições de arcar com o exame
particular. Poderiam priorizar a tratativa, por gentileza?
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Teste ergométrico computadorizado (inclui ECG basal)
Código do procedimento: 40101037
Indicação clínica: Avaliação pré-admissional
Profissional solicitante: Dr. Paulo Eduardo Silva Souza - CRM GO 27778
Validade da guia: 30 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="crianca-joinville",
        title="Criança em Joinville — ecocardiograma pediátrico urgente",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Joinville
*Aceita reembolso: (X) SIM ( ) NÃO

** INFORMAÇÕES IMPORTANTES **
*Peso paciente? 18kg
*Idade? 4 anos
*Alérgico a medicação? ( ) SIM Qual?

*Manifestação do Segurado: A mãe relata que o pediatra encaminhou a criança com
urgência para um ecocardiograma após identificar um sopro cardíaco na consulta
de rotina. Está bastante preocupada e pede que o exame seja feito o quanto
antes.
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Ecocardiograma pediátrico
Indicação clínica: Investigação de sopro cardíaco em consulta de rotina
Profissional solicitante: Dra. Fernanda Lima Costa - CRM SC 19042
Validade da guia: 30 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="idoso-goiania",
        title="Idoso em Goiânia — ressonância de joelho, sem urgência",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Goiânia
*Aceita reembolso: (X) SIM ( ) NÃO

** INFORMAÇÕES IMPORTANTES **
*Idade? 71 anos
*Faz uso de Medicação? (X) SIM Qual? Losartana

*Manifestação do Segurado: Segurado relata dor crônica no joelho direito há
meses, sem piora recente. O ortopedista pediu uma ressonância magnética para
avaliar antes de decidir sobre cirurgia. Não há pressa, mas gostaria de
resolver ainda este mês.
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Ressonância magnética de joelho direito
Indicação clínica: Dor crônica, avaliação pré-cirúrgica
Profissional solicitante: Dr. Marcelo Andrade Reis - CRM GO 33190
Validade da guia: 60 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="fisio-ceres",
        title="Paciente em Ceres — fisioterapia pós-cirúrgica",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Ceres
*Aceita reembolso: ( ) SIM (X) NÃO

** INFORMAÇÕES IMPORTANTES **
*Manifestação do Segurado: Paciente fez cirurgia no ombro há 3 semanas e o
médico liberou o início da fisioterapia. Pede para começar essa semana porque
já está sentindo perda de mobilidade por falta de movimentação.
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Sessão de fisioterapia motora (ombro)
Indicação clínica: Pós-operatório de cirurgia de ombro
Profissional solicitante: Dr. Henrique Vaz Moreira - CRM GO 28850
Validade da guia: 15 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="ortopedia-goianesia",
        title="Paciente em Goianésia — avaliação ortopédica, sem urgência",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Goianésia
*Aceita reembolso: ( ) SIM (X) NÃO

** INFORMAÇÕES IMPORTANTES **
*Manifestação do Segurado: Segurado sentiu uma dor leve no tornozelo após uma
caminhada e quer uma avaliação ortopédica só para checar, sem urgência nenhuma.
Pode ser encaixado quando houver disponibilidade.
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Avaliação ortopédica
Indicação clínica: Dor leve em tornozelo após esforço físico
Profissional solicitante: Dra. Camila Torres Nunes - CRM GO 30410
Validade da guia: 30 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="viagem-goiania",
        title="Paciente em Goiânia — check-up antes de viagem, urgente",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Goiânia
*Aceita reembolso: (X) SIM ( ) NÃO

** INFORMAÇÕES IMPORTANTES **
*Manifestação do Segurado: Segurado viaja em 3 dias a trabalho e a empresa
exige um atestado de aptidão com eletrocardiograma recente. Pede prioridade
porque não pode remarcar a viagem.
""",
        guide_text="""\
GUIA DE SERVIÇO PROFISSIONAL / SP-SADT
Procedimento solicitado: Consulta clínica geral com eletrocardiograma
Indicação clínica: Atestado de aptidão para viagem a trabalho
Profissional solicitante: Dr. Ricardo Bittencourt Alves - CRM GO 25510
Validade da guia: 10 dias a partir da emissão
""",
    ),
    SyntheticCase(
        id="divergencia-anexo-joelho-lombar",
        title="⚠️ Goiânia — anexo (imagem) diverge do que o segurado descreveu",
        protocol_text="""\
*Cidade / UF em que reside o segurado: Goiânia
*Aceita reembolso: (X) SIM ( ) NÃO

** INFORMAÇÕES IMPORTANTES **
*Manifestação do Segurado: Segurado relata dor no joelho há semanas e pede
autorização para uma ressonância magnética do joelho, conforme conversou com
o médico na última consulta. Pede para ser encaixado essa semana.
""",
        # Sem guide_text: este caso usa a imagem gerada em
        # scripts/build_synthetic_guide_image.py como anexo. Nela, o pedido
        # médico real é de ressonância de COLUNA LOMBAR -- não de joelho --
        # simulando o segurado descrevendo errado o que acha que precisa.
        image_path=str(_HERE / "synthetic_guide_lombar.png"),
    ),
]
