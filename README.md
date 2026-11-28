# SupportFlow

Plataforma de help desk / ITSM com papéis, fluxo de tickets, SLA, gestão de usuários e analytics.
Projeto pessoal com foco em segurança. Veja [SECURITY.md](SECURITY.md).

## Funcionalidades

- **Autenticação:** login com JWT de acesso curto (15 min) e refresh em cookie `HttpOnly` com rotação e detecção de reuso.
- **Papéis:** solicitante, técnico e administrador, com regras de acesso aplicadas no servidor.
- **Tickets:** criação, comentários (com notas internas), prioridade, atribuição, máquina de estados e histórico de auditoria.
- **SLA:** prazos de primeira resposta e resolução por prioridade, com pausa em "aguardando solicitante".
- **Usuários (admin):** criar, desativar, mudar papel, redefinir senha. Troca da própria senha.
- **Analytics (equipe):** volumes, cumprimento de SLA, tempos médios, fila por status/prioridade e carga por técnico.
- **Frontend:** HTML/CSS/JS puro (sem build), com CSP restritivo.

## Estrutura

```
backend/    API FastAPI, modelos SQLAlchemy, migrations Alembic, testes
frontend/   Interface web estática (servida pelo nginx no Docker)
docker-compose.yml, setup.ps1
```

## Rodando com Docker

Requer Docker Desktop.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1      # cria backend\.env com segredos aleatórios
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.cli create-admin voce@exemplo.com
```

Frontend: http://localhost:8080 · API: http://localhost:8000 (docs em `/docs` fora de produção).

## Rodando sem Docker (desenvolvimento, SQLite)

Requer Python 3.12.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# crie backend\.env com DATABASE_URL=sqlite:///./supportflow.db (veja .env.example)
.\.venv\Scripts\python.exe -c "from app.db.base import Base; from app.db.session import engine; from app.models import user, refresh_token, ticket; Base.metadata.create_all(engine)"
.\.venv\Scripts\python.exe -m app.cli create-admin voce@exemplo.com
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Em outro terminal, na pasta `frontend`: `..\backend\.venv\Scripts\python.exe -m http.server 8080`.
O SQLite não aplica bloqueio de linha nem roda as migrations; use PostgreSQL para qualquer coisa além de desenvolvimento.

## Configuração (`backend/.env`)

| Variável | Descrição |
|---|---|
| `ENVIRONMENT` | `development`, `staging` ou `production` (produção desliga `/docs` e exige `DEBUG=false`) |
| `DATABASE_URL` | DSN do banco (`postgresql+psycopg://...`) |
| `SECRET_KEY` | Chave dos JWT, 32+ caracteres (gere com `openssl rand -hex 32`) |
| `ALLOWED_ORIGINS` | Origens do frontend permitidas no CORS, separadas por vírgula |
| `ALLOWED_HOSTS` | Hosts aceitos no header `Host` (padrão: `localhost,127.0.0.1`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS` | Validade dos tokens |

## Testes e qualidade

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

O CI (GitHub Actions) roda `ruff`, `bandit`, `pip-audit`, os testes e verificações do frontend a cada push e pull request.

## API (resumo)

`/auth/login|refresh|logout` · `/users/me`, `/users/me/password` · `/users` (admin) · `/tickets`, `/tickets/{id}`,
`/tickets/{id}/status|assign|comments|events` · `/analytics/summary`.

## Política de SLA

| Prioridade | 1ª resposta | Resolução |
|---|---|---|
| Crítica | 15 min | 4 h |
| Alta | 1 h | 8 h |
| Média | 4 h | 24 h |
| Baixa | 8 h | 72 h |

Relógio corrido (sem horário comercial). Configurável em `backend/app/core/sla.py`.

## Produção

Antes de publicar, leia a seção de riscos do [SECURITY.md](SECURITY.md): TLS + HSTS no proxy, `ENVIRONMENT=production`,
`ALLOWED_HOSTS`/`ALLOWED_ORIGINS` reais, rate limit compartilhado e gerenciador de segredos.
