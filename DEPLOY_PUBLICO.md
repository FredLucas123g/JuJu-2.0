# Publicar a Juju como site público (Render + GitHub)

Esta pasta já está limpa: NÃO tem senha, memória, vida interior nem nada
pessoal. Pode subir tudo pro GitHub.

## Parte 1 — GitHub (guardar o projeto)
1. Crie conta em github.com e entre.
2. Canto superior direito: **+ → New repository**. Nome: `juju`. Marque
   **Private**. Clique em **Create repository**.
3. Na página do repositório novo, clique em **uploading an existing file**.
4. Abra esta pasta no Explorador de Arquivos, selecione TUDO (Ctrl + A) e
   arraste pra janela do GitHub. Espere terminar de subir.
5. Embaixo, clique em **Commit changes**.

## Parte 2 — Groq (uma chave só pro site)
1. Em console.groq.com/keys, clique em **Create API Key**, dê o nome
   `site-juju` e copie a chave (aparece uma vez só).
   Uma chave separada da sua pessoal: se alguém abusar, você apaga só ela.

## Parte 3 — Render (colocar no ar)
1. Crie conta em render.com (dá pra entrar com o GitHub).
2. **New + → Web Service** → conecte o GitHub → escolha o repositório `juju`.
3. Preencha:
   - **Language:** Python 3
   - **Branch:** main
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:**
     `gunicorn app:app --workers 1 --threads 8 --timeout 120 --bind 0.0.0.0:$PORT`
   - **Instance Type:** Free
4. Em **Environment Variables**, adicione:
   - `JUJU_MODO` = `publico`
   - `GROQ_API_KEY` = (a chave do passo anterior)
5. (Opcional) Em **Advanced → Health Check Path**: `/saude`
6. **Create Web Service**. Espere o deploy (alguns minutos) até aparecer
   **Live**. O endereço do site fica no topo (`https://juju-xxxx.onrender.com`).

## Parte 4 — Testar
- Abra o endereço no navegador e converse.
- Abra de novo numa janela anônima: as conversas têm que ser separadas.
- Abrir `seu-endereco/saude` deve mostrar `ok`.

## Se der erro
- No Render, aba **Logs** mostra o motivo.
- "Build failed": copie as últimas linhas e me mande.
- Site abre mas a Juju diz que está indisponível: a `GROQ_API_KEY` está
  faltando ou errada (Environment → corrija → o Render reinicia).

## Bom saber
- Plano grátis do Render: o site dorme após 15 min sem acesso e leva ~1 min
  pra acordar; ao dormir/reiniciar, as conversas em andamento se perdem.
- Conversas ficam só na memória do servidor e somem após 3 h sem uso.
- Limites padrão: 6 msg/min e 30 msg/hora por visitante, 60/hora por IP,
  1500/dia no site todo. Mudam com variáveis (veja `.env.example`).
- Imagens e leitura de páginas estão desligadas de propósito (custo e
  segurança).
- Atualizar o site: envie os arquivos novos pro GitHub (Add file → Upload
  files); o Render publica sozinho.
