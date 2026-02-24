# Deploy na VPS com EasyPanel (Docker)

## Opção A — Subir via Git (recomendado)
1. Suba este repositório no GitHub/GitLab.
2. No EasyPanel:
   - New App → Dockerfile
   - Conecte o repositório
   - Build Context: raiz do projeto (onde está o Dockerfile)
3. Configure a porta:
   - Container Port: 5000
   - Public Port: 80/443 (via proxy do EasyPanel)
4. Deploy.

## Opção B — Subir via upload (sem Git)
1. Faça upload da pasta do projeto para a VPS.
2. No EasyPanel:
   - New App → Dockerfile
   - Aponte para a pasta enviada
   - Container Port: 5000
3. Deploy.

## Variáveis e observações
- A app deve escutar em 0.0.0.0:5000 dentro do container (gunicorn).
- O EasyPanel fará o proxy/HTTPS.
