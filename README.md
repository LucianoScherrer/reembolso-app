# Reembolso — App (Garantia de Atendimento)

Versão **pública e enxuta** do app da PoC, pronta para deploy no **Streamlit Community
Cloud**. Contém apenas o código do app e as bases **públicas do CNES** — sem documentos
internos nem dados sensíveis.

- **App:** `poc/app_streamlit.py`
- **Base nacional:** `poc/sample_data/prestadores_todas.parquet` — 27 UFs, ~312 mil
  prestadores (dados públicos do CNES). O app permite **ver a distribuição por UF, baixar a
  base** e rodar a análise por região.

## Deploy no Streamlit Community Cloud

1. Acesse https://share.streamlit.io (login com GitHub).
2. **Create app** → Repository: este repositório · Branch: `main` · **Main file path:
   `poc/app_streamlit.py`**.
3. (Opcional) **Advanced settings → Secrets:** cole o conteúdo de
   `.streamlit/secrets.toml.example` com sua chave real do Ollama. Sem isso o app abre e
   permite **ver/baixar a base**; só o botão "Analisar" (IA) pede a chave.
4. **Deploy.** Todo `git push` na `main` redeploya sozinho.

## Rodar local

```bash
cd poc
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app_streamlit.py
```

## Observações

- **LGPD / dados:** as bases derivam do **CNES** (públicos). A análise com IA envia texto a
  serviço em nuvem sem anonimização — em produção exige tratamento; e a **supervisão humana
  antes de qualquer envio é obrigatória** por design (todo "envio" aqui é simulado).
- Base grande é **pré-filtrada por região** antes da IA; a base nacional é exibida de forma
  leve (estatística + amostra + download), sem carregar tudo em memória.
