# Deploy no Streamlit Community Cloud

Link estável do app, hospedado pelo Streamlit — **não depende da sua máquina ligada
nem do ngrok**. Usa este próprio repositório do GitHub.

O repositório já está **pronto para deploy** (requirements na raiz, tema, e o app lê as
chaves dos *Secrets* do Cloud). Faltam só os passos abaixo, que exigem **você logado** na
sua conta (não dá para automatizar o login/autorização).

## Passos (uma vez)

1. Acesse **https://share.streamlit.io** e faça login com o **GitHub** (o mesmo dono do
   repositório, `LucianoScherrer`).
2. Autorize o Streamlit a acessar seus repositórios. Como o `reembolso` é **privado**,
   conceda acesso a repositórios privados quando pedir.
3. Clique em **"Create app" / "New app"** → **"Deploy a public/private app from GitHub"** e
   preencha:
   - **Repository:** `LucianoScherrer/reembolso`
   - **Branch:** `main`
   - **Main file path:** `poc/app_streamlit.py`
4. Em **Advanced settings → Secrets**, cole o conteúdo de
   [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) **com a sua chave
   real** do Ollama (e ajuste `EXTRACTION_PROVIDER` se quiser Anthropic). Sem isso o app
   ainda abre (dá para ver/baixar a base), mas o botão "Analisar" pedirá a chave.
5. **Deploy.** A 1ª build instala as dependências (alguns minutos). Depois o app fica num
   link do tipo `https://<algo>.streamlit.app` — é esse que você compartilha.

## Depois

- **Atualizar o app:** todo `git push` na `main` faz o Cloud **redeployar** sozinho.
- **Trocar chaves:** App → **Settings → Secrets** (não mexe em código).
- **Base nacional:** o `poc/sample_data/prestadores_todas.parquet` (23 MB) já vai no repo,
  então o download da base nacional funciona no Cloud igual ao local.

## Observações

- **Memória:** o app foi ajustado para **não** carregar os 312k prestadores como objetos em
  memória (só lê estatísticas/amostra + serve o Parquet para download), então cabe no plano
  gratuito do Cloud. Rodar o *pipeline* de IA é por região (suba um CSV estadual como base
  de trabalho).
- **Privacidade:** um app do Community Cloud pode ser público ou restrito por e-mail
  (App → Settings → Sharing). Como a base é dado público do CNES, público é aceitável; se
  quiser restringir, limite por e-mails ali.
