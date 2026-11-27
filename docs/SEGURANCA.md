# Segurança e criptografia

Este documento explica a **proposta de criptografia** do sistema e por que cada escolha foi feita. Os dados de saúde são **dados pessoais sensíveis** pela LGPD (art. 5º, II), então a proteção precisa ser maior que a de um sistema comum.

## Visão geral: defesa em camadas

```
 Navegador ──TLS 1.2+──► Cloudflare ──TLS──► Vercel (FastAPI) ──TLS──► Supabase
                                               │
                                               │  1. valida login e permissão
                                               │  2. criptografa com AES-256-GCM
                                               │  3. envia só texto cifrado ao banco
                                               ▼
                                   Banco: "v1:Qm9sYS4uLg..." (ilegível)
                                   Disco do Supabase: AES-256 (camada extra)
```

Se alguém conseguir uma cópia do banco (vazamento, backup roubado ou erro de configuração), **não consegue ler** nome, contato, mensagem nem e-mail, porque a chave fica em outro lugar (nas variáveis de ambiente da Vercel).

## 1. Dados em trânsito: TLS

- Todo acesso é por **HTTPS**. A Vercel emite o certificado automaticamente.
- Em produção, o cabeçalho **HSTS** (`Strict-Transport-Security`) obriga o navegador a usar sempre HTTPS.
- As conexões da Vercel com o Supabase, a Anthropic, o Resend e o Sentry também são HTTPS.

## 2. Dados no banco: AES-256-GCM campo a campo

Arquivo: `src/seguranca.py`, classe `Criptografia`.

| Escolha | Motivo |
|---|---|
| **AES-256** | Padrão de mercado, recomendado pelo NIST, com chave de 256 bits |
| **Modo GCM** | Além de esconder o dado, **detecta adulteração**: se alguém mudar 1 caractere no banco, a leitura falha (há um teste para isso) |
| **Nonce aleatório de 96 bits por valor** | O mesmo nome criptografado duas vezes gera resultados diferentes, então não dá para descobrir pacientes iguais comparando o banco |
| **Prefixo de versão `v1:`** | Permite trocar a chave no futuro sem perder os dados antigos |
| Biblioteca `cryptography` | Implementação auditada, mantida pela Python Cryptographic Authority. **Nunca** se deve criar um algoritmo próprio |

**Campos criptografados:**

| Tabela | Criptografados | Abertos (necessários para filtrar e ordenar) |
|---|---|---|
| `casos` | nome, contato, mensagem, motivo, resposta | prioridade, categoria, departamento, status, data |
| `usuarios` | nome, e-mail | papel, departamento, aprovado, ativo |
| `agendamentos` | paciente | idade, especialidade, horário, valores |

Os campos abertos não identificam ninguém sozinhos ("um caso amarelo da Pediatria às 10h").

## 3. Busca sem descriptografar: índice cego

Como o e-mail fica criptografado (e cada criptografia gera um resultado diferente), não dá para fazer `WHERE email = ...`. A solução é guardar também um **HMAC-SHA256** do e-mail normalizado, calculado com uma chave separada (`CHAVE_INDICE`):

```
email_indice = HMAC-SHA256(CHAVE_INDICE, "ana@clinica.com")
```

O índice permite achar o usuário no login sem revelar o e-mail, e sem a chave ninguém consegue montar o índice de um e-mail para testar.

## 4. Senhas: scrypt

- A senha **nunca é guardada**: só o resultado do `scrypt` (N=2¹⁴, r=8, p=1, sal aleatório de 16 bytes).
- O scrypt é lento **de propósito** e usa bastante memória, o que encarece ataques de força bruta com GPU.
- A comparação usa `hmac.compare_digest`, em tempo constante, contra ataques de tempo.
- Política de senha: mínimo de 10 caracteres, com maiúscula, minúscula, número e símbolo.
- Bloqueio de **15 minutos após 5 tentativas erradas**.
- A mensagem de erro é sempre genérica ("E-mail ou senha incorretos"), para não revelar quais e-mails existem.

## 5. Sessão

- Token `dados.assinatura`, com assinatura **HMAC-SHA256** (`SEGREDO_SESSAO`) e validade (padrão de 8 horas).
- Cookie `HttpOnly` (o JavaScript não lê), `Secure` (só HTTPS em produção) e `SameSite=Strict` (bloqueia CSRF).
- A cada requisição, o sistema **confere no banco** se o usuário continua aprovado e ativo, então a revogação vale na hora.

## 6. Controle de acesso

| Papel | Pode |
|---|---|
| Visitante | Enviar pedido de atendimento e pedir cadastro |
| Profissional (aprovado) | Ver a fila e os casos **do seu departamento** (mais os casos sem triagem), fazer triagem manual e atualizar o status |
| Administrador | Tudo, mais aprovar e revogar usuários, informar a lotação e reprocessar os pendentes |

## 7. Banco (Supabase)

- **Row Level Security ligado em todas as tabelas, sem políticas**: as chaves públicas (`anon`) não leem nada.
- Só o servidor usa a Secret key (`sb_secret_...`, que substitui a antiga `service_role`), guardada na Vercel e nunca enviada ao navegador.

## 8. Privacidade nas integrações

| Serviço | O que recebe | O que **não** recebe |
|---|---|---|
| Anthropic (IA) | Só o texto da mensagem | Nome, contato |
| Resend (e-mail) | Protocolo, cor, departamento | Nome, sintomas |
| Sentry (erros) | Tipo do erro, rota | Corpo da requisição, cookies, campos pessoais (filtro `limpar_evento`) |

## 9. Gestão das chaves

1. Gere as chaves com `python scripts/gerar_chaves.py`.
2. Use **chaves diferentes** em desenvolvimento e em produção.
3. Guarde uma cópia da `CHAVE_CRIPTOGRAFIA` de produção num cofre de senhas (por exemplo, Bitwarden). **Se ela for perdida, os dados não podem ser recuperados.**
4. Nunca suba o `.env` para o GitHub (ele já está no `.gitignore`).
5. **Rotação:** crie uma chave `v2`, faça o sistema ler `v1` e `v2` e gravar só em `v2`, recriptografe os registros antigos e depois desative a `v1`.

## 10. Por que isso não é "ponta a ponta" no sentido estrito

Na criptografia ponta a ponta de verdade (como no WhatsApp), **nem o servidor** consegue ler os dados. Aqui isso não é possível, porque o servidor precisa ler a mensagem para mandar para a IA e para mostrar ao profissional. O que o projeto oferece é a combinação de **TLS em todo o caminho + criptografia no banco + controle de acesso**, que é o padrão para sistemas de saúde na web.

**Evolução possível:** guardar as chaves num **KMS** (AWS KMS, Google Cloud KMS ou HashiCorp Vault) com *envelope encryption*, para que a chave principal nunca fique na Vercel.

## Checklist LGPD para uso real

- [ ] Termo de consentimento na página do paciente (dados de saúde e envio à IA)
- [ ] Contrato de tratamento de dados (DPA) com Anthropic, Supabase, Vercel, Resend e Sentry
- [ ] Política de retenção (por quanto tempo os casos ficam guardados) e rotina de exclusão
- [ ] Canal para o paciente pedir acesso ou exclusão dos dados
- [ ] Nomear o encarregado de dados (DPO)
- [ ] Log de auditoria de acessos (próximo passo do projeto)
