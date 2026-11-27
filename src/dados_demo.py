"""
Dados fictícios do modo demonstração (MODO_DEMO=1).

Dez pedidos de atendimento inventados, cobrindo todas as cores de
prioridade e todos os departamentos, para o painel não aparecer vazio
quando alguém visitar a demo. Nomes e contatos são claramente falsos.

Os casos passam pelo fluxo normal (receber_mensagem), então são
classificados, criptografados e salvos como qualquer pedido real.
"""

CASOS_DEMO = [
    {"nome": "Carlos Andrade (fictício)", "contato": "(00) 90000-0001",
     "mensagem": "Meu pai caiu na cozinha e está inconsciente, não responde"},
    {"nome": "Fernanda Lopes (fictício)", "contato": "(00) 90000-0002",
     "mensagem": "Estou com dor no peito forte que vai para o braço esquerdo"},
    {"nome": "Roberto Nunes (fictício)", "contato": "(00) 90000-0003",
     "mensagem": "Sinto falta de ar mesmo parado desde a madrugada"},
    {"nome": "Juliana Prado (fictício)", "contato": "(00) 90000-0004",
     "mensagem": "Meu filho de 4 anos está com febre de 38 desde ontem"},
    {"nome": "Marcos Teixeira (fictício)", "contato": "(00) 90000-0005",
     "mensagem": "Sinto palpitações e o coração acelerado várias vezes ao dia"},
    {"nome": "Patrícia Gomes (fictício)", "contato": "(00) 90000-0006",
     "mensagem": "Uma alergia na pele está se espalhando pelos braços"},
    {"nome": "André Barros (fictício)", "contato": "(00) 90000-0007",
     "mensagem": "Estou com tosse e coriza há quatro dias"},
    {"nome": "Luciana Melo (fictício)", "contato": "(00) 90000-0008",
     "mensagem": "Uma mancha na minha pele mudou de cor nos últimos meses"},
    {"nome": "Paulo Ribeiro (fictício)", "contato": "(00) 90000-0009",
     "mensagem": "Quero marcar um check-up anual"},
    {"nome": "Aline Costa (fictício)", "contato": "(00) 90000-0010",
     "mensagem": "Gostaria de agendar uma consulta de rotina para minha filha"},
]


def carregar_dados_demo(servicos) -> int:
    """Carrega os casos fictícios só se o sistema ainda não tiver nenhum caso.
    Devolve quantos casos foram criados."""
    if servicos.repo.listar("casos"):
        return 0
    for caso in CASOS_DEMO:
        servicos.receber_mensagem(caso["nome"], caso["contato"], caso["mensagem"])
    return len(CASOS_DEMO)
