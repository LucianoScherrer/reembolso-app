"""Gera PROPOSTA_APRESENTACAO.pptx a partir do mesmo conteúdo do deck HTML.

Uso:
    python scripts/build_pptx.py

Mesma paleta e hierarquia do artifact HTML (ver conversa/`garantia-atendimento-deck.html`):
serif (Georgia) para manchete, Segoe UI para corpo, Consolas para dados/mono.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

OUTPUT_PATH = Path(__file__).resolve().parents[2] / "PROPOSTA_APRESENTACAO.pptx"

# --- Paleta (mesmos tokens do deck HTML, tema claro) ---
GROUND = RGBColor(0xF2, 0xF5, 0xF4)
GROUND_RAISED = RGBColor(0xE7, 0xEC, 0xEA)
INK = RGBColor(0x14, 0x25, 0x23)
INK_SOFT = RGBColor(0x3E, 0x53, 0x50)
INK_MUTE = RGBColor(0x6B, 0x7C, 0x79)
LINE = RGBColor(0xD9, 0xDF, 0xDD)
ACCENT = RGBColor(0xB9, 0x6A, 0x22)
ACCENT_INK = RGBColor(0x7A, 0x44, 0x15)
ACCENT_TINT = RGBColor(0xEF, 0xDE, 0xC4)
GOOD = RGBColor(0x3E, 0x7A, 0x69)
GOOD_TINT = RGBColor(0xD9, 0xE8, 0xE1)
WARN = RGBColor(0xA8, 0x3E, 0x2C)
WARN_TINT = RGBColor(0xEF, 0xDA, 0xD2)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_DISPLAY = "Georgia"
FONT_BODY = "Segoe UI"
FONT_MONO = "Consolas"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN = Inches(0.85)


def new_presentation() -> Presentation:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    return prs


def add_slide(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    bg = slide.shapes.add_shape(1, 0, 0, SLIDE_W, SLIDE_H)  # rectangle
    bg.fill.solid()
    bg.fill.fore_color.rgb = GROUND
    bg.line.fill.background()
    bg.shadow.inherit = False
    # manda pro fundo
    bg._element.addprevious(bg._element)
    return slide


def add_rect(slide, left, top, width, height, fill=None, line_color=None, line_w=None):
    shape = slide.shapes.add_shape(1, left, top, width, height)
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line_color is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line_color
        shape.line.width = line_w or Pt(0.75)
    shape.shadow.inherit = False
    return shape


def add_text(slide, left, top, width, height, text, *, font=FONT_BODY, size=14, color=INK,
             bold=False, italic=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             line_spacing=1.15, letter_spacing=None):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    return box


def add_eyebrow(slide, text, top=Inches(0.7)):
    add_rect(slide, MARGIN, top + Inches(0.1), Inches(0.32), Pt(1.2), fill=ACCENT)
    add_text(
        slide, MARGIN + Inches(0.45), top, Inches(9), Inches(0.35), text.upper(),
        font=FONT_MONO, size=11, color=ACCENT, bold=False,
    )


def add_headline(slide, text, top=Inches(1.15), size=32, width=Inches(11.2)):
    add_text(slide, MARGIN, top, width, Inches(1.6), text, font=FONT_DISPLAY, size=size,
              color=INK, line_spacing=1.05)


def add_footer(slide, index, total, section):
    add_text(slide, MARGIN, SLIDE_H - Inches(0.55), Inches(4), Inches(0.35),
              f"{index:02d} / {total:02d}", font=FONT_MONO, size=9, color=INK_MUTE)
    add_text(slide, SLIDE_W - MARGIN - Inches(4), SLIDE_H - Inches(0.55), Inches(4), Inches(0.35),
              section, font=FONT_MONO, size=9, color=INK_MUTE, align=PP_ALIGN.RIGHT)


def add_bullets(slide, left, top, width, height, items, *, size=13, color=INK_SOFT,
                 marker_color=ACCENT, gap=0.14, title_size=None, title_color=INK):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap * 72)
        if isinstance(item, tuple):
            title, desc = item
            run = p.add_run()
            run.text = f"{title}  "
            run.font.name = FONT_BODY
            run.font.size = Pt(title_size or size)
            run.font.bold = True
            run.font.color.rgb = title_color
            run2 = p.add_run()
            run2.text = desc
            run2.font.name = FONT_BODY
            run2.font.size = Pt(size)
            run2.font.color.rgb = color
        else:
            run = p.add_run()
            run.text = f"—  {item}"
            run.font.name = FONT_BODY
            run.font.size = Pt(size)
            run.font.color.rgb = color
    return box


def add_numbered_steps(slide, left, top, width, items, *, num_color=ACCENT):
    y = top
    row_h = Inches(0.62)
    for i, (title, desc) in enumerate(items, start=1):
        add_rect(slide, left, y, width, Pt(0.75), fill=LINE)
        add_text(slide, left, y + Inches(0.08), Inches(0.55), Inches(0.5), f"{i:02d}",
                  font=FONT_MONO, size=13, color=num_color)
        add_text(slide, left + Inches(0.6), y + Inches(0.04), width - Inches(0.6), Inches(0.28),
                  title, font=FONT_BODY, size=14, color=INK, bold=True)
        add_text(slide, left + Inches(0.6), y + Inches(0.32), width - Inches(0.6), Inches(0.3),
                  desc, font=FONT_BODY, size=11, color=INK_MUTE)
        y += row_h
    add_rect(slide, left, y, width, Pt(0.75), fill=LINE)
    return y


def add_pill(slide, left, top, text, *, fill=WARN_TINT, color=WARN):
    width = Inches(0.35 + 0.115 * len(text))
    height = Inches(0.32)
    shape = add_rect(slide, left, top, width, height, fill=fill)
    tf = shape.text_frame
    tf.word_wrap = False
    tf.margin_left = Inches(0.12)
    tf.margin_right = Inches(0.12)
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text.upper()
    run.font.name = FONT_MONO
    run.font.size = Pt(9)
    run.font.color.rgb = color
    return width


TOTAL_SLIDES = 11


def slide_cover(prs):
    s = add_slide(prs)
    add_eyebrow(s, "Proposta · Garantia de Atendimento", top=Inches(2.15))
    add_headline(s, "Duas horas de trabalho manual, por protocolo.",
                 top=Inches(2.65), size=40, width=Inches(10.5))
    add_text(s, MARGIN, Inches(4.15), Inches(8.8), Inches(1.1),
              "Uma proposta de IA supervisionada para acelerar a busca de rede quando "
              "um segurado precisa de atendimento. Apresentada por Luciano Scherrer "
              "para Janaina — Corporativo.",
              font=FONT_BODY, size=15, color=INK_SOFT, line_spacing=1.3)
    add_text(s, MARGIN, Inches(5.35), Inches(6), Inches(0.4),
              "07 ago 2026  ·  Seguros Unimed", font=FONT_MONO, size=10, color=INK_MUTE)


def slide_problema(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "O problema")
    add_headline(s, "O que devia levar minutos, leva de 1 a 2 horas.")
    add_text(s, MARGIN, Inches(2.15), Inches(9.5), Inches(1.0),
              "Porque a atendente da Garantia de Atendimento faz manualmente três tarefas "
              "que uma IA supervisionada resolve em segundos: ler o protocolo, ler o anexo "
              "e buscar o prestador na região certa.",
              font=FONT_BODY, size=14, color=INK_SOFT, line_spacing=1.35)

    for i, (num, cap, tint, tcol) in enumerate([
        ("1–2h", "por protocolo, hoje, do início ao agendamento", ACCENT_TINT, ACCENT_INK),
        ("100%", "manual sempre que a rede oficial não cobre a cidade do segurado", ACCENT_TINT, ACCENT_INK),
    ]):
        x = MARGIN + Inches(i * 4.6)
        add_rect(s, x, Inches(3.5), Inches(2.1), Inches(0.85), fill=tint)
        add_text(s, x, Inches(3.5), Inches(2.1), Inches(0.85), num, font=FONT_DISPLAY,
                  size=34, color=tcol, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        add_text(s, x, Inches(4.5), Inches(4.0), Inches(0.7), cap, font=FONT_BODY, size=11,
                  color=INK_MUTE, line_spacing=1.25)

    add_footer(s, idx, TOTAL_SLIDES, "O problema")


def slide_caso(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "O caso que disparou o insight")
    add_headline(s, "Acompanhei um atendimento real.")

    card = add_rect(s, MARGIN, Inches(2.2), Inches(8.4), Inches(2.55), fill=GROUND_RAISED,
                     line_color=LINE, line_w=Pt(1))
    fields = [
        ("SEGURADA", "Gestante"),
        ("CIDADE / UF", "Goianésia / GO"),
        ("PROCEDIMENTO", "Teste ergométrico computadorizado"),
        ("MOTIVO", "Exames admissionais — concurso público, prazo apertado"),
    ]
    fx, fy = MARGIN + Inches(0.4), Inches(2.45)
    for i, (label, value) in enumerate(fields):
        col = i % 2
        row = i // 2
        x = fx + Inches(col * 4.0)
        y = fy + Inches(row * 0.85)
        add_text(s, x, y, Inches(3.6), Inches(0.25), label, font=FONT_MONO, size=9, color=INK_MUTE)
        add_text(s, x, y + Inches(0.26), Inches(3.6), Inches(0.4), value, font=FONT_BODY,
                  size=13, color=INK)

    px = fx
    py = fy + Inches(1.85)
    for pill_text in ["Urgente", "Sem rede na região", "Não aceita reembolso"]:
        w = add_pill(s, px, py, pill_text)
        px += w + Inches(0.15)

    add_text(s, MARGIN, Inches(5.05), Inches(9.8), Inches(1.4),
              "O Guia Médico só trouxe prestadores em Goiânia — cidade que a paciente não "
              "podia acessar. A atendente saiu do sistema oficial e passou a ligar "
              "manualmente para clínicas, anotando cada tentativa em um bloco de notas, "
              "até achar uma opção viável.",
              font=FONT_BODY, size=13, color=INK_SOFT, line_spacing=1.35)
    add_footer(s, idx, TOTAL_SLIDES, "O caso")


def slide_tempo_perdido(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "Onde está o tempo perdido")
    add_headline(s, "Cinco tarefas manuais, toda vez.")
    items = [
        ("Ler o protocolo", "Interpretar o texto livre não estruturado registrado no CRM."),
        ("Ler o anexo", "Abrir a imagem da guia SP-SADT e extrair à mão o procedimento e o código."),
        ("Buscar rede", "Pesquisar no Guia Médico por especialidade e cidade."),
        ("Buscar fora da rede", "Ligar uma a uma para clínicas, anotando tudo em bloco de notas."),
        ("Agendar", "Trocar e-mail e telefone manualmente com o prestador escolhido."),
    ]
    add_numbered_steps(s, MARGIN, Inches(2.15), Inches(10.5), items, num_color=ACCENT)
    add_footer(s, idx, TOTAL_SLIDES, "Tempo perdido")


def slide_proposta(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "A proposta")
    add_headline(s, "Ela continua no controle. A IA chega com o trabalho pesado feito.",
                 size=27, width=Inches(11.6))
    items = [
        ("Lê o protocolo automaticamente", "Extrai cidade, urgência, reembolso e dados clínicos do texto livre."),
        ("Lê o anexo e confere", "Extrai o procedimento da guia e checa se bate com o relato do segurado."),
        ("A IA lê a base e ranqueia", "Indica os melhores prestadores; nunca sugere cidade que o segurado não acessa."),
        ("Expande quando falta rede", "Sem opção oficial na região, amplia para a base própria de parceiros."),
        ("Sugere a mensagem de contato", "Rascunho pronto de e-mail ou WhatsApp para o prestador escolhido."),
        ("Atendente revisa e aprova", "Nada é enviado sem confirmação humana."),
    ]
    add_numbered_steps(s, MARGIN, Inches(2.35), Inches(10.7), items, num_color=GOOD)
    add_footer(s, idx, TOTAL_SLIDES, "A proposta")


def slide_ganho(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "O ganho")
    add_headline(s, "De uma a duas horas a um minuto de revisão.")

    tiles = [
        ("Hoje", "1–2h", "Processo manual, por protocolo", WARN, 1.0),
        ("Com a proposta", "~1 min", "Revisão supervisionada das sugestões da IA", GOOD, 0.04),
    ]
    for i, (label, num, desc, color, frac) in enumerate(tiles):
        x = MARGIN + Inches(i * 5.1)
        add_rect(s, x, Inches(2.4), Inches(4.6), Inches(2.6), fill=GROUND_RAISED,
                 line_color=LINE, line_w=Pt(1))
        add_text(s, x + Inches(0.35), Inches(2.65), Inches(3.9), Inches(0.3), label.upper(),
                  font=FONT_MONO, size=10, color=INK_MUTE)
        add_text(s, x + Inches(0.3), Inches(2.9), Inches(3.9), Inches(1.0), num,
                  font=FONT_DISPLAY, size=48, color=color)
        add_text(s, x + Inches(0.35), Inches(3.95), Inches(3.9), Inches(0.5), desc,
                  font=FONT_BODY, size=12, color=INK_SOFT, line_spacing=1.25)
        add_rect(s, x + Inches(0.35), Inches(4.6), Inches(3.9), Pt(4.5), fill=LINE)
        add_rect(s, x + Inches(0.35), Inches(4.6), Inches(3.9 * frac), Pt(4.5), fill=color)
    add_footer(s, idx, TOTAL_SLIDES, "O ganho")


def slide_prototipo(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "Prova, não só ideia")
    add_headline(s, "Já existe um protótipo funcional.")

    add_bullets(s, MARGIN, Inches(2.3), Inches(4.9), Inches(3.5), [
        "Extração do anexo e do protocolo (Claude ou Ollama)",
        "Conferência automática do anexo contra o relato do segurado",
        "A IA lê a base de prestadores e ranqueia, respeitando restrição de cidade",
        "Geração automática de rascunho de mensagem",
        "App visual (Streamlit) e pipeline, com aprovação humana antes de enviar",
    ], size=13, gap=0.22)

    term = add_rect(s, Inches(5.9), Inches(2.3), Inches(6.5), Inches(3.55), fill=RGBColor(0x0E, 0x18, 0x17))
    tf = term.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.25)
    tf.margin_top = Inches(0.2)
    lines = [
        ("$ python main.py --offline", RGBColor(0x7F, 0xBB, 0xA6)),
        ("Cidade/UF do segurado: Goianésia/GO", WHITE),
        ("Urgente: True   |   Aceita reembolso: False", WHITE),
        ("", WHITE),
        ("Prestadores sugeridos:", WHITE),
        (" 1. Clínica Coração Ativo — Goianésia/GO (fora da rede)", RGBColor(0xE0, 0x8A, 0x72)),
        (" 2. Clínica CardioVida — Goiânia/GO (rede oficial)", RGBColor(0x7F, 0xBB, 0xA6)),
        ("", WHITE),
        ("Aprovar e enviar mensagem para o prestador top-1? (s/N):", RGBColor(0x7D, 0x94, 0x8F)),
    ]
    for i, (text, color) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        run = p.add_run()
        run.text = text if text else " "
        run.font.name = FONT_MONO
        run.font.size = Pt(11)
        run.font.color.rgb = color
    add_footer(s, idx, TOTAL_SLIDES, "Protótipo")


def slide_limites(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "Limites claros")
    add_headline(s, "O que a IA não vai fazer.")
    cards = [
        ("Não decide sozinha", "Nenhuma decisão sobre a saúde do segurado é automática."),
        ("Não substitui a atendente", "Tira dela o trabalho manual repetitivo, não o julgamento."),
        ("Não envia sem revisão", "Toda mensagem a um prestador passa por aprovação humana antes."),
    ]
    for i, (title, desc) in enumerate(cards):
        x = MARGIN + Inches(i * 3.55)
        add_rect(s, x, Inches(2.35), Inches(3.2), Pt(2.5), fill=INK)
        add_text(s, x, Inches(2.55), Inches(3.2), Inches(0.5), title, font=FONT_DISPLAY,
                  size=17, color=INK)
        add_text(s, x, Inches(3.1), Inches(3.2), Inches(1.2), desc, font=FONT_BODY, size=12,
                  color=INK_MUTE, line_spacing=1.3)
    add_footer(s, idx, TOTAL_SLIDES, "Limites claros")


def slide_riscos(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "Riscos e mitigação")
    add_headline(s, "Os riscos, e como cada um se resolve.")

    rows = [
        ("Dados sensíveis de saúde (LGPD)",
         "Anonimização antes de qualquer chamada a serviço de IA em nuvem; avaliar ambiente dedicado."),
        ("Erro de IA em contexto de saúde",
         "Supervisão humana obrigatória antes de qualquer envio."),
        ("Qualidade do OCR em anexos fotografados",
         "Piloto mede acurácia antes de qualquer automação sem revisão."),
        ("Integração com CRM e Guia Médico",
         "Piloto usa dados de teste antes de decidir entre API ou RPA."),
    ]
    table_shape = s.shapes.add_table(len(rows) + 1, 2, MARGIN, Inches(2.35),
                                      Inches(11.6), Inches(3.9))
    table = table_shape.table
    table.columns[0].width = Inches(4.3)
    table.columns[1].width = Inches(7.3)

    headers = ["RISCO", "MITIGAÇÃO"]
    for c, h in enumerate(headers):
        cell = table.cell(0, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = GROUND_RAISED
        cell.text_frame.paragraphs[0].text = h
        run = cell.text_frame.paragraphs[0].runs[0]
        run.font.name = FONT_MONO
        run.font.size = Pt(10)
        run.font.color.rgb = INK_MUTE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE

    for r, (risk, mitigation) in enumerate(rows, start=1):
        for c, (text, color) in enumerate([(risk, WARN), (mitigation, INK_SOFT)]):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = GROUND
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = True
            cell.text_frame.paragraphs[0].text = text
            run = cell.text_frame.paragraphs[0].runs[0]
            run.font.name = FONT_BODY
            run.font.size = Pt(12)
            run.font.color.rgb = color

    add_footer(s, idx, TOTAL_SLIDES, "Riscos")


def slide_roadmap(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "Caminho sugerido")
    add_headline(s, "Um piloto enxuto, quatro semanas.")

    items = [
        ("Semana 1–2", "Validar extração", "Testar leitura de texto e anexo com amostra real anonimizada; medir acurácia.", ACCENT),
        ("Semana 3", "Conectar a busca", "Ligar a busca de prestadores a uma base de teste (Guia Médico ou planilha).", ACCENT),
        ("Semana 4", "Rodar em paralelo", "Piloto ao lado do processo manual, comparando tempo e qualidade das sugestões.", ACCENT),
        ("Decisão", "Investir ou ajustar", "Com números reais, decidir sobre integração formal com CRM e Guia Médico.", GOOD),
    ]
    y = Inches(2.3)
    row_h = Inches(1.0)
    for when, title, desc, color in items:
        add_rect(s, MARGIN, y, Inches(10.8), Pt(0.75), fill=LINE)
        add_text(s, MARGIN, y + Inches(0.18), Inches(1.6), Inches(0.4), when, font=FONT_MONO,
                  size=12, color=color)
        add_text(s, MARGIN + Inches(1.8), y + Inches(0.1), Inches(8.8), Inches(0.32), title,
                  font=FONT_BODY, size=15, color=INK, bold=True)
        add_text(s, MARGIN + Inches(1.8), y + Inches(0.42), Inches(8.8), Inches(0.45), desc,
                  font=FONT_BODY, size=11.5, color=INK_MUTE, line_spacing=1.2)
        y += row_h
    add_rect(s, MARGIN, y, Inches(10.8), Pt(0.75), fill=LINE)
    add_footer(s, idx, TOTAL_SLIDES, "Caminho sugerido")


def slide_pedido(prs, idx):
    s = add_slide(prs)
    add_eyebrow(s, "O que preciso da Janaina")
    add_headline(s, "Três coisas para avançar.")

    asks = [
        "Aval para rodar o piloto com uma amostra de protocolos reais anonimizados.",
        "Um contato no time de TI/dados para mapear acesso programático ao Guia Médico e ao CRM.",
        "Um horário com o time de Garantia de Atendimento para validar o fluxo de supervisão "
        "com quem faz esse trabalho todo dia.",
    ]
    y = Inches(2.35)
    for text in asks:
        add_rect(s, MARGIN, y, Inches(0.34), Inches(0.34), line_color=ACCENT, line_w=Pt(1.25))
        add_text(s, MARGIN + Inches(0.55), y - Inches(0.02), Inches(9.8), Inches(0.7), text,
                  font=FONT_BODY, size=14, color=INK, line_spacing=1.3)
        y += Inches(0.85)

    add_rect(s, MARGIN, Inches(5.35), Inches(9.8), Pt(0.75), fill=LINE)
    add_text(s, MARGIN, Inches(5.5), Inches(4), Inches(0.35), "Luciano Scherrer",
              font=FONT_MONO, size=10, color=INK_MUTE)
    add_text(s, MARGIN, Inches(5.82), Inches(9.8), Inches(0.35),
              "Proposta de apoio · detalhamento técnico em PROJETO.md · protótipo em /poc",
              font=FONT_MONO, size=10, color=INK_MUTE)
    add_footer(s, idx, TOTAL_SLIDES, "O pedido")


def main():
    prs = new_presentation()
    slide_cover(prs)
    slide_problema(prs, 2)
    slide_caso(prs, 3)
    slide_tempo_perdido(prs, 4)
    slide_proposta(prs, 5)
    slide_ganho(prs, 6)
    slide_prototipo(prs, 7)
    slide_limites(prs, 8)
    slide_riscos(prs, 9)
    slide_roadmap(prs, 10)
    slide_pedido(prs, 11)
    prs.save(OUTPUT_PATH)
    print(f"Salvo em {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
