# Relatório de segurança — SupportFlow

Escopo: API (FastAPI), banco (PostgreSQL/SQLite), frontend (HTML/JS puro), Docker e CI.
Método: revisão manual do código, análise estática (`bandit`), auditoria de dependências (`pip-audit`),
104 testes automatizados (incluindo acesso indevido, sessões, XSS, CORS e limites) e testes das
migrations e consultas em PostgreSQL real. Estado: **projeto pessoal/de estudo, ainda não auditado por terceiros**.

## 1. Vulnerabilidades encontradas e corrigidas

| # | Problema | Risco | Correção |
|---|----------|-------|----------|
| 1 | CORS permitia só `GET`/`POST`, mas o frontend usa `PATCH` | Falha funcional no navegador (prioridade, papel e status de usuário); teste sem CORS não detectou | `PATCH` adicionado; testes de preflight (`PUT`/`DELETE` e origens estranhas continuam bloqueados) |
| 2 | Sem validação do header `Host` | Host header injection, DNS rebinding (CWE-20) | `TrustedHostMiddleware` com lista `ALLOWED_HOSTS` |
| 3 | Sem limite de tamanho do corpo | Esgotamento de recursos (CWE-770) | Limite de 1 MiB (413); upload em chunks sem tamanho recusado (411) |
| 4 | Respostas da API sem `Cache-Control` | Dados privados em cache do navegador/proxy | `Cache-Control: no-store` em todas as respostas |
| 5 | CSP do frontend sem `form-action` | Formulários poderiam ser redirecionados por conteúdo injetado | `form-action 'self'` |
| 6 | Container web rodava como root; API exposta em `0.0.0.0` | Superfície ampliada | `nginx-unprivileged` e portas ligadas só a `127.0.0.1` |
| 7 | Dependências da API incompletas/sem fixar (`fastapi`, `uvicorn`) | Build quebrado e versões não controladas | Versões fixadas; `pip-audit` no CI; Dependabot |

## 2. Controles implementados (OWASP Top 10)

- **A01 Controle de acesso:** papéis (solicitante/técnico/admin) aplicados no servidor; a regra de visibilidade
  está dentro de *toda* consulta (anti-IDOR); ticket alheio e inexistente retornam o mesmo 404;
  administrador não altera a si mesmo nem remove o último admin ativo.
- **A02 Criptografia:** senhas com Argon2id (rehash automático); refresh tokens guardados só como SHA-256;
  JWT HS256 com chave obrigatória de 32+ caracteres e valores de exemplo recusados.
- **A03 Injeção/XSS:** SQLAlchemy parametrizado (sem SQL montado por texto); entradas validadas com Pydantic
  (`extra=forbid`, limites de tamanho); frontend usa `textContent` (sem `innerHTML`), com CSP restritivo e verificação no CI.
- **A04 Design:** máquina de estados validada no servidor; `SELECT … FOR UPDATE` contra race conditions;
  SLA e auditoria (`ticket_events`) imutáveis por design.
- **A05 Configuração:** `/docs` desligado em produção; `DEBUG` proibido em produção; cabeçalhos de segurança
  (nosniff, X-Frame-Options, Referrer-Policy, Permissions-Policy, CSP); containers sem root.
- **A06 Componentes vulneráveis:** versões fixadas, `pip-audit` e `bandit` no CI, Dependabot semanal.
- **A07 Autenticação:** mensagens de erro idênticas e tempo equalizado (sem enumeração de usuários); limite de
  tentativas por conta/IP; access token de 15 min em memória; refresh em cookie `HttpOnly` + `SameSite=Strict`
  com rotação e detecção de reuso (revoga a cadeia); troca/reset de senha revoga todas as sessões.
- **A08 Integridade:** sem desserialização insegura; respostas tipadas; migrations versionadas.
- **A09 Logs:** logger `supportflow.security` (login, falhas, bloqueios, reuso de token, mudanças de papel e senha),
  com e-mail apenas em hash curto e nunca senhas ou tokens.
- **A10 SSRF:** a aplicação não faz requisições de saída a URLs fornecidas por usuários.
- **CSRF:** endpoints por cookie (`/auth/refresh`, `/auth/logout`) protegidos por `SameSite=Strict` e checagem de `Origin`;
  demais endpoints usam `Authorization: Bearer` (não enviado automaticamente pelo navegador).

## 3. Riscos remanescentes (conhecidos e não tratados)

1. **HTTPS/HSTS não fazem parte do repositório.** Em produção é obrigatório um proxy com TLS (e HSTS) na frente; só então o cookie `Secure` passa a valer.
2. **Rate limit em memória:** vale para um único processo, zera ao reiniciar. Com várias réplicas é preciso um armazenamento compartilhado (ex.: Redis).
3. **IP do cliente atrás de proxy:** sem `--proxy-headers`/`--forwarded-allow-ips` configurados, o limite por IP enxergaria o IP do proxy.
4. **MFA (TOTP) é opcional** (não imposto para técnicos/admins) e sem fluxo de "esqueci a senha" (o reset é feito por um admin).
5. **Troca de senha não invalida o access token atual** (vale no máximo 15 min); desativação e mudança de papel têm efeito imediato.
6. **Duas abas renovando a sessão ao mesmo tempo** podem acionar a detecção de reuso e deslogar o usuário (efeito colateral da proteção).
7. **Banco com um único usuário** dono do schema. Recomenda-se usuário separado para migrations e usuário de menor privilégio para a aplicação.
8. **Segredos em arquivo `.env`:** em produção use um gerenciador de segredos.
9. **Imagens Docker e GitHub Actions fixadas por tag, não por digest/SHA.**
10. **Sem proteção de camada de rede contra DDoS** (WAF/CDN) nem backups automatizados.
11. **SQLite (desenvolvimento) não aplica bloqueio de linha;** as garantias contra race conditions valem no PostgreSQL.
12. **`connect-src` do CSP está fixo em `http://localhost:8000`;** ajuste ao publicar.

## 4. Recomendações

- Antes de publicar: TLS + HSTS, `ENVIRONMENT=production`, `ALLOWED_HOSTS`/`ALLOWED_ORIGINS` reais, `SECRET_KEY` única, rate limit em Redis.
- Tornar o MFA obrigatório para técnicos/admins, rotação da chave `MFA_ENCRYPTION_KEY` e e-mail para recuperação de senha.
- Fixar imagens por digest e *actions* por SHA; habilitar *secret scanning* e *code scanning* (CodeQL) no GitHub.
- Teste de invasão independente antes de uso real com dados de terceiros.
- Anexos (se forem adicionados): validar tipo e tamanho, armazenar fora da raiz web e varrer com antivírus.

## 5. Como reportar uma falha

Abra uma *security advisory* privada no GitHub (aba **Security → Report a vulnerability**).
