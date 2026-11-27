# Plano de commits da versão 2

A versão 2 foi dividida em **14 commits pequenos**, um por camada. Cada commit tem os seus próprios testes, e **a suíte inteira passa em todos eles** (conferido rodando o `pytest` depois de cada um).

Por que commits pequenos? Fica fácil revisar, entender a evolução e, se algo quebrar, descobrir em qual commit foi (`git bisect`).

## Antes de começar

```powershell
cd C:\Users\Rayilton\Downloads\projetos_reias\ClinicaMedica2\clinica
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
git status
```

## Os 14 commits

Rode cada bloco, confira com `pytest -q` se quiser, e passe para o próximo.

```powershell
# 1
git add requirements.txt requirements-dev.txt pytest.ini .gitignore .env.example .python-version tests/conftest.py tests/apoio.py
git commit -m "Organiza dependências e prepara ferramentas de teste"

# 2
git add src/config.py src/seguranca.py tests/unit/test_seguranca.py
git commit -m "Adiciona criptografia AES-256-GCM, hash de senha scrypt e sessão assinada"

# 3
git add src/triagem.py tests/unit/test_triagem.py
git commit -m "Adiciona regras de triagem (Manchester), sinais de alarme e superlotação"

# 4
git add src/ia.py tests/unit/test_ia.py
git commit -m "Adiciona triagem com IA (Claude) e tratamento de falhas"

# 5
git add src/repositorio.py tests/unit/test_repositorio.py
git commit -m "Adiciona camada de dados em memória e Supabase"

# 6
git add src/notificacoes.py src/monitoramento.py tests/unit/test_notificacoes_monitoramento.py
git commit -m "Adiciona e-mails com Resend e monitoramento com Sentry"

# 7
git add src/servicos.py tests/unit/test_servicos.py
git commit -m "Adiciona serviços de casos, usuários e agendamentos com dados criptografados"

# 8
git add src/app.py templates static tests/integration
git commit -m "Adiciona login com aprovação do ADM, painel, administração e front-end"

# 9
git add tests/unit/test_regras.py
git commit -m "Aprimora testes unitários das regras de agendamento"

# 10
git add tests/simulacao
git commit -m "Adiciona simulação de 50 mensagens de pacientes"

# 11
git add vercel.json sql scripts
git commit -m "Adiciona configuração de deploy na Vercel e schema do Supabase"

# 12
git add .github/workflows/ci.yml
git commit -m "Adiciona job de simulação e cobertura mínima na CI"

# 13
git add README.md docs
git commit -m "Documenta arquitetura, segurança, deploy, problemas corrigidos e limitações"

# 14
git add CLAUDE.md
git commit -m "Adiciona regras de desenvolvimento (CLAUDE.md)"
```

## No final: enviar para o repositório novo (privado)

A versão 2 vai para o repositório **privado** `Clinica_Vida_Plus`.
O repositório antigo (`Clinica_Medica_Agendamentos`) fica intocado, com a versão 1.

1. No GitHub, crie o repositório `Clinica_Vida_Plus` como **Private**, **vazio** (sem README, .gitignore ou licença).
2. Troque o destino do Git e envie:

```powershell
git status          # tem que aparecer "nothing to commit, working tree clean"
git log --oneline   # confira os 14 commits novos + os 3 da versão 1

git remote -v       # antes: Clinica_Medica_Agendamentos
git remote set-url origin https://github.com/RailtonSilva/Clinica_Vida_Plus.git
git remote -v       # depois: Clinica_Vida_Plus (confira antes de continuar!)

git push -u origin main
```

O histórico da versão 1 vai junto, mostrando a evolução do projeto.

**Por que um único push?** A CI roda no último commit enviado. Do commit 1 ao 11, o arquivo da CI ainda é o antigo (ele só é atualizado no 12). Se você der push no meio, a pipeline pode ficar vermelha só por isso, e não por bug. Os testes locais passam em todos os commits.

**⚠️ Não dê `git push` antes de trocar o destino.** Até o `set-url`, o `origin` ainda aponta para o repositório antigo, que é público.

## Depois do push

1. No repositório `Clinica_Vida_Plus`, na aba **Actions**, os 3 jobs devem ficar verdes: `unit-tests` → `integration-tests` → `simulacao-ia`.
2. Baixe o artefato `relatorio-cobertura`.
3. Repita a prática de **regressão**: troque `>` por `>=` na linha `if minima and ordem_prioridade(...) > ordem_prioridade(minima)` da função `aplicar_regra_seguranca` (arquivo `src/triagem.py`), faça commit e push, e veja a CI barrar. Depois corrija e registre na tabela "Problemas que encontrei e corrigi" do README.
