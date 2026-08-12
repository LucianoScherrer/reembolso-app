"""Gera uma imagem sintética de guia SP-SADT, para testar o caminho de visão.

Documento inteiramente fictício -- serve só para exercitar
`extraction/vision_ocr.py` / `ollama_client.extract_guide_from_image` com uma
imagem real (em vez de texto), no caso sintético em que o anexo diverge do
que o segurado descreveu no protocolo.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUTPUT_PATH = Path(__file__).resolve().parents[1] / "sample_data" / "synthetic_guide_lombar.png"

W, H = 1240, 1600
INK = (20, 30, 28)
MUTE = (110, 120, 118)
LINE = (190, 197, 194)
ACCENT = (185, 106, 34)
BG = (250, 249, 246)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def build_image() -> None:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, W, 90], fill=(255, 255, 255))
    draw.text((40, 20), "SEGUROS UNIMED", font=_font(28, bold=True), fill=ACCENT)
    draw.text((40, 55), "Documento fictício — dados sintéticos para demonstração", font=_font(14), fill=MUTE)
    draw.line([0, 90, W, 90], fill=LINE, width=2)

    draw.text((40, 120), "GUIA DE SERVIÇO PROFISSIONAL / SERVIÇO AUXILIAR", font=_font(24, bold=True), fill=INK)
    draw.text((40, 155), "DE DIAGNÓSTICO E TERAPIA (SP/SADT)", font=_font(24, bold=True), fill=INK)

    fields = [
        ("Nº DA GUIA NO PRESTADOR", "88231190"),
        ("DATA DE AUTORIZAÇÃO", "05/08/2026"),
        ("NOME DO BENEFICIÁRIO", "Dados Fictícios da Silva"),
        ("Nº DA CARTEIRINHA", "0000 0000 0000 0000"),
    ]
    y = 230
    for label, value in fields:
        draw.text((40, y), label, font=_font(14, bold=True), fill=MUTE)
        draw.text((40, y + 24), value, font=_font(20), fill=INK)
        draw.line([40, y + 58, W - 40, y + 58], fill=LINE, width=1)
        y += 80

    y += 20
    draw.rectangle([40, y, W - 40, y + 340], outline=LINE, width=2)
    draw.text((60, y + 20), "DADOS DA SOLICITAÇÃO", font=_font(16, bold=True), fill=ACCENT)

    draw.text((60, y + 65), "PROCEDIMENTO SOLICITADO", font=_font(14, bold=True), fill=MUTE)
    draw.text((60, y + 90), "Ressonância Magnética de Coluna Lombar", font=_font(24, bold=True), fill=INK)

    draw.text((60, y + 150), "CÓDIGO DO PROCEDIMENTO (TUSS)", font=_font(14, bold=True), fill=MUTE)
    draw.text((60, y + 175), "40901255", font=_font(20), fill=INK)

    draw.text((60, y + 220), "INDICAÇÃO CLÍNICA", font=_font(14, bold=True), fill=MUTE)
    draw.text((60, y + 245), "Dor lombar crônica com irradiação para membro inferior direito",
              font=_font(18), fill=INK)

    draw.text((60, y + 290), "VALIDADE DA GUIA", font=_font(14, bold=True), fill=MUTE)
    draw.text((60, y + 312), "30 dias a partir da emissão", font=_font(16), fill=INK)

    y += 380
    draw.text((40, y), "DADOS DO PROFISSIONAL SOLICITANTE", font=_font(14, bold=True), fill=MUTE)
    draw.text((40, y + 26), "Dr. André Kowalski Martins — CRM GO 41022", font=_font(18), fill=INK)
    draw.line([40, y + 70, 420, y + 70], fill=INK, width=2)
    draw.text((40, y + 78), "Assinatura do profissional solicitante", font=_font(12), fill=MUTE)

    draw.text((40, H - 60), "Documento sintético gerado para demonstração — não corresponde a "
                            "nenhum atendimento real.", font=_font(12), fill=MUTE)

    img.save(OUTPUT_PATH)
    print(f"Salvo em {OUTPUT_PATH}")


if __name__ == "__main__":
    build_image()
