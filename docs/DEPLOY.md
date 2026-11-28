# Deploy

Há dois caminhos:

- **Deploy gratuito (demonstração para portfólio):** Vercel + Supabase, sem IA paga, sem domínio e sem e-mail. Seção logo abaixo.
- **Deploy completo (produção):** com IA, domínio, e-mail e monitoramento. Seções 1 a 7.

## Deploy gratuito (demonstração)

Custo zero. O site fica em `https://<seu-projeto>.vercel.app`.

1. **Supabase:** faça a seção 1 abaixo, inteira. O plano Free basta.
2. **Chaves:** rode `python scripts/gerar_chaves.py` e guarde as 3 no cofre de senhas.
3. **Vercel:** faça a seção 3 abaixo, mas cadastre **só** estas variáveis:

| Variável | Valor |
|---|---|
| `AMBIENTE` | `producao` |
| `CHAVE_CRIPTOGRAFIA`, `CHAVE_INDICE`, `SEGREDO_SESSAO` | as do passo 2 |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | as do passo 1 |
| `ADMIN_NOME`, `ADMIN_EMAIL`, `ADMIN_SENHA` | a sua conta de administrador (senha forte e **secreta**) |
| `MODO_DEMO` | `1` |
| `DEMO_EMAIL` | por exemplo, `demo@clinicavida.com` (não precisa ser um e-mail real) |
| `DEMO_SENHA` | por exemplo, `Demo@Clinica2026` (será divulgada no post) |

   **Não** cadastre `ANTHROPIC_API_KEY`, `RESEND_API_KEY` nem `SENTRY_DSN`. Sem a chave de IA, o sistema usa o classificador por regras.

4. **Teste:** abra `/health`, entre com a conta de demonstração e confira se os 10 casos aparecem no painel.
5. **Divulgue** só o e-mail e a senha da conta de **demonstração**. Nunca os do administrador.

**Atenção:** projetos gratuitos do Supabase podem ser pausados depois de um período sem uso. Antes de uma entrevista ou de divulgar o link, entre no painel do Supabase e confira se o projeto está ativo.

---

## Deploy completo (produção)

Ordem recomendada: **Supabase → chaves → Vercel → Cloudflare → Resend → Sentry → Anthropic**.

## 1. Supabase (banco de dados)

1. Crie um projeto em [supabase.com](https://supabase.com). Escolha a região **South America (São Paulo)**.
2. Vá em **SQL Editor → New query**, cole o conteúdo de `sql/schema.sql` e clique em **Run**.
3. Em **Project Settings → API Keys**, copie:
   - **Project URL** → `SUPABASE_URL`. Formato: `https://xxxx.supabase.co`. **Não** use o endereço do painel (`supabase.com/dashboard/...`). Se ela vier com `/rest/v1` no final, tudo bem: o sistema aceita das duas formas
   - **Secret key** (`sb_secret_...`) → `SUPABASE_SERVICE_KEY` (⚠️ é secreta: só vai na Vercel, nunca no front-end nem no GitHub). Em projetos antigos, a chave legada `service_role` também funciona.

## 2. Chaves secretas

```bash
python scripts/gerar_chaves.py
```

Guarde as três chaves num cofre de senhas. Use chaves diferentes das do seu `.env` de desenvolvimento.

## 3. Vercel (hospedagem)

1. Em [vercel.com](https://vercel.com), clique em **Add New → Project** e importe o repositório do GitHub.
2. A Vercel detecta o FastAPI sozinha: ela procura um `app` em `src/app.py`. O `vercel.json` só define o tempo máximo da função e tira as pastas de teste do pacote.
3. Em **Settings → Environment Variables**, cadastre (ambiente **Production**):

| Variável | Valor |
|---|---|
| `AMBIENTE` | `producao` |
| `CHAVE_CRIPTOGRAFIA`, `CHAVE_INDICE`, `SEGREDO_SESSAO` | as do passo 2 |
| `ADMIN_NOME`, `ADMIN_EMAIL`, `ADMIN_SENHA` | o primeiro administrador |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | as do passo 1 |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODELO` | passo 7 |
| `RESEND_API_KEY`, `EMAIL_REMETENTE` | passo 5 |
| `SENTRY_DSN` | passo 6 |

4. Faça o deploy e teste `https://seu-projeto.vercel.app/health`, que deve responder `{"status":"ok"}`.
5. Depois que o primeiro login do admin funcionar, **apague as variáveis `ADMIN_SENHA` e `ADMIN_EMAIL`** da Vercel e faça um novo deploy. O admin já está salvo no banco e a senha não precisa ficar guardada em outro lugar. Use uma senha forte e exclusiva para ele (o sistema ainda não tem tela de troca de senha).

Com `AMBIENTE=producao`, o sistema **não inicia** se faltar alguma chave ou o Supabase. É proposital: assim ele nunca roda em produção sem criptografia ou com banco em memória.

## 4. Cloudflare (domínio, DNS e proteção)

1. Registre ou transfira o domínio no Cloudflare (por exemplo, `clinicavidamais.com.br`).
2. Na Vercel, vá em **Settings → Domains → Add** e digite o domínio. A Vercel mostra os registros DNS que precisam ser criados.
3. No Cloudflare, vá em **DNS → Records** e crie os registros exatamente como a Vercel mostrou.

**Proxy do Cloudflare (nuvem laranja): escolha uma opção**

- **Opção A (recomendada pela Vercel): só DNS (nuvem cinza).** A Vercel cuida do certificado e da proteção (Vercel Firewall). O Cloudflare fica responsável pelo domínio e pelo DNS. É a configuração mais estável.
- **Opção B: proxy ligado (nuvem laranja)**, para usar o WAF e as regras de limite de requisição do Cloudflare. A Vercel avisa que isso pode causar erro de configuração e de certificado e reduz a visibilidade do Vercel Firewall. Se escolher essa opção:
  - em **SSL/TLS**, use o modo **Full (strict)**;
  - não force HTTPS no caminho `/.well-known/acme-challenge/*` (a Vercel usa esse caminho para renovar o certificado);
  - crie **Rate Limiting Rules** para `/login` e `/api/mensagens` (por exemplo, 10 requisições por minuto por IP);
  - ligue **Always Use HTTPS** e **Bot Fight Mode**.

Nas duas opções, ative **DNSSEC** em DNS → Settings.

## 5. Resend (e-mails)

1. Crie a conta em [resend.com](https://resend.com) e adicione o seu domínio em **Domains**.
2. Crie no **Cloudflare** os registros DNS que o Resend mostrar (SPF, DKIM e MX de retorno) para verificar o domínio.
3. Crie uma API Key em **API Keys** → `RESEND_API_KEY`.
4. `EMAIL_REMETENTE`, por exemplo: `Clínica Vida+ <avisos@clinicavidamais.com.br>`.

## 6. Sentry (monitoramento de erros)

1. Crie a conta em [sentry.io](https://sentry.io) e um projeto da plataforma **FastAPI**.
2. Copie o **DSN** → `SENTRY_DSN`.
3. O sistema já envia os erros **sem dados pessoais** (`send_default_pii=False` e o filtro `limpar_evento`).
4. Crie um alerta para quando o erro `IAIndisponivel` acontecer mais de 5 vezes em 10 minutos. Assim a equipe fica sabendo que a triagem passou a ser manual.

## 7. Anthropic (IA)

1. Crie a conta em [console.anthropic.com](https://console.anthropic.com) e gere a chave → `ANTHROPIC_API_KEY`.
2. `CLAUDE_MODELO`: o padrão é `claude-haiku-5-5` (rápido e barato para classificar). Confira os modelos disponíveis na documentação da Anthropic.
3. Defina um **limite de gastos** no console.
4. No GitHub, cadastre a mesma chave em **Settings → Secrets and variables → Actions** com o nome `ANTHROPIC_API_KEY`, para a simulação com a IA real na CI.

## Checklist depois do deploy

- [ ] `/health` responde `ok`
- [ ] A página inicial abre com o cadeado (HTTPS)
- [ ] Um pedido de teste aparece no painel e, no Supabase, os campos estão como `v1:...`
- [ ] O login do admin funciona e um cadastro novo aparece como "aguardando aprovação"
- [ ] O e-mail de alerta chega num caso vermelho de teste
- [ ] Um erro proposital aparece no Sentry sem dados pessoais

## Problemas comuns no deploy (vistos de verdade)

Nos **Logs** da Vercel, procure a linha `Banco indisponível em ...`. Ela mostra o código HTTP e o motivo.

| O que aparece | Causa | Correção |
|---|---|---|
| `SUPABASE_URL inválida: esse é o endereço do painel` | Foi copiado o link do navegador | Use a Project URL (`https://xxxx.supabase.co`) e faça Redeploy |
| `Resposta do banco não é JSON` | Endereço errado na `SUPABASE_URL` | Mesma correção acima |
| `HTTP 401` ou `HTTP 403 (permission denied ...)` | Chave pública no lugar da Secret key, ou falta permissão | Confira se a `SUPABASE_SERVICE_KEY` começa com `sb_secret_` e rode o `sql/schema.sql` atualizado (ele já tem os `grant`) |
| `HTTP 404` | As tabelas não existem | Rode o `sql/schema.sql` no SQL Editor |
| `ADMIN_EMAIL/ADMIN_SENHA inválidos` | Senha fraca na Vercel | Use 10+ caracteres, com maiúscula, minúscula, número e símbolo, e faça Redeploy |
| Paciente consegue enviar, mas o admin não entra | Senha diferente da `ADMIN_SENHA`, ou o admin ainda não foi criado | Confira em Table Editor → `usuarios`. Se estiver vazia, recarregue o site uma vez: a inicialização tenta de novo |
