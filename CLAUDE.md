# CLAUDE.md: Regras de desenvolvimento do projeto Clínica Vida+

Este arquivo define como qualquer alteração neste projeto deve ser feita,
por pessoas ou por IA. Leia antes de mexer no código.

## Fluxo obrigatório

**MAPEAR → TESTAR → PLANEJAR → ALTERAR → TESTAR → VALIDAR → DOCUMENTAR**

1. **Mapear:** entenda o projeto e a responsabilidade de cada arquivo antes de modificar qualquer coisa.
2. **Testar:** rode a suíte atual. Se o comportamento a ser mexido não tem teste, escreva testes que protejam o comportamento atual **antes** de refatorar.
3. **Planejar:** divida a mudança em etapas pequenas e apresente o plano antes de começar.
4. **Alterar:** implemente **uma etapa por vez**.
5. **Testar:** rode os testes a cada alteração. Se algum falhar, **pare, investigue e corrija** antes de continuar.
6. **Validar:** confirme que o aplicativo continua funcionando e que a mudança faz o que foi pedido.
7. **Documentar:** registre os arquivos alterados, o que mudou e o resultado dos testes.

## Regras

- Coloque cada responsabilidade na sua "gaveta" (veja o mapa abaixo).
- Mantenha o aplicativo **sempre funcional**.
- Prefira mudanças **pequenas, seguras, verificáveis e reversíveis**.
- **Não** faça reescritas completas sem autorização.
- **Não** altere funcionalidades fora do escopo pedido.
- **Não** remova arquivos, dependências ou configurações sem justificativa.
- **Não** afirme que os testes passaram sem executá-los.
- **Não** faça commit nem push sem o autor pedir. O histórico de commits é do autor.

## Mapa do projeto (as "gavetas")

| Gaveta | Onde fica | O que pode ter |
|---|---|---|
| Rotas | `src/app.py` | HTTP, login, permissões, cabeçalhos. Sem regra de negócio |
| Serviços | `src/servicos.py` | Orquestra regras, IA, criptografia e banco |
| Negócio | `src/regras.py`, `src/triagem.py`, `src/classificador_regras.py` | Funções puras, sem acesso a banco ou rede |
| IA | `src/ia.py` | Prompt, leitura da resposta e tratamento de falhas |
| Banco | `src/repositorio.py` | Memória (testes) e Supabase. Recebe dados já criptografados |
| Segurança | `src/seguranca.py` | Criptografia, senhas e sessão |
| Integrações | `src/notificacoes.py`, `src/monitoramento.py`, `src/config.py` | Resend, Sentry e variáveis de ambiente |
| Demonstração | `src/dados_demo.py` | Os 10 casos fictícios do modo demonstração |
| Interface | `templates/`, `static/` | HTML (Jinja2) e CSS. Sem JavaScript inline (bloqueado pela CSP) |
| Testes | `tests/unit/`, `tests/integration/`, `tests/simulacao/` | Unitários, API e simulação de 50 pacientes |

## Comandos

```bash
pip install -r requirements-dev.txt
pytest tests/unit -v
pytest tests/integration -v
pytest tests/simulacao -v
pytest --cov=src --cov-report=term-missing     # cobertura mínima na CI: 80%
```

## Regras que não podem ser quebradas

- Dados de paciente (nome, contato, mensagem, motivo) **só vão ao banco criptografados**.
- A IA recebe **só a mensagem**, nunca o nome nem o contato.
- A regra de sinais de alarme **nunca rebaixa** uma prioridade.
- Se a IA falhar, a mensagem **tem que ser guardada** para triagem manual.
- E-mails e o Sentry **não levam dados de saúde**.
- Nenhuma chave ou senha no código. Tudo vai em variáveis de ambiente (`.env`, que fica fora do Git).

## Como documentar cada mudança

Ao terminar, informe:

- **Arquivos alterados:** lista de arquivos.
- **O que mudou:** resumo curto.
- **Testes:** comando executado e resultado real (ex.: `421 passed, 1 skipped`).
- **Pendências e riscos:** o que ficou de fora ou precisa de atenção.

Quando a mudança corrigir um problema, adicione uma linha na tabela
"Problemas que encontrei e corrigi" do `README.md`.
