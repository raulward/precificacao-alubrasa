# Deploy na VPS com EasyPanel (Docker + UV)

## Pré-requisitos do repositório
Garanta que estes arquivos estejam no repositório antes do deploy:
- `Dockerfile`
- `pyproject.toml`
- `uv.lock`
- `app.py`
- `templates/`

Observações importantes:
- O `uv.lock` deve estar commitado.
- Se `pyproject.toml` mudar sem atualizar o lock, o build pode falhar (modo frozen).

## Opção A — Deploy via Git no EasyPanel (recomendado)
1. Suba este repositório no GitHub/GitLab.
2. No EasyPanel:
   - `New App` → `Dockerfile`
   - Conecte o repositório e branch desejada
   - `Build Context`: raiz do projeto (onde está o `Dockerfile`)
3. Configure as portas:
   - `Container Port`: `5000`
   - Publicação por proxy EasyPanel (`80/443`)
4. Clique em Deploy.
5. Valide a saúde da aplicação abrindo a URL pública.

## Opção B — Upload para a VPS (sem Git)
1. Faça upload da pasta do projeto para a VPS (incluindo `uv.lock`).
2. No EasyPanel:
   - `New App` → `Dockerfile`
   - Aponte para a pasta enviada
   - `Container Port`: `5000`
3. Deploy.

## Opção C — Compose (quando usar)
- Para este projeto simples, prefira Dockerfile no EasyPanel.
- O `docker-compose.yml` é útil para operação local e para stacks maiores (múltiplos serviços).
- Use Compose no EasyPanel apenas se a aplicação evoluir para mais serviços.

## Variáveis e observações
- A app escuta em `0.0.0.0:5000` dentro do container (`gunicorn`).
- O EasyPanel faz proxy reverso e HTTPS.
- Dependências são instaladas com UV usando lockfile:
  - `uv sync --frozen --no-dev --no-install-project`

## Troubleshooting rápido
1. Erro de lock desatualizado:
   - Atualize o lock localmente: `uv lock`
   - Commit `uv.lock` junto com `pyproject.toml`.
2. App não responde:
   - Verifique se `Container Port` está em `5000`.
   - Confira logs no EasyPanel para falhas no `gunicorn`.
3. Build falha ao instalar dependências:
   - Confirme presença de `pyproject.toml` e `uv.lock` no repositório.
   - Verifique se não há inconsistência entre os dois arquivos.
