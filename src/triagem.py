"""
Regras de triagem e fila de espera.

A prioridade segue as cores do Protocolo de Manchester, usado em
pronto atendimentos no Brasil. O tempo-alvo é o tempo máximo
recomendado até o primeiro atendimento.

IMPORTANTE: a classificação feita pelo sistema é um APOIO para a equipe.
Quem decide é sempre o profissional de saúde.
"""

import unicodedata

# cor: (ordem na fila, nome, tempo-alvo em minutos)
PRIORIDADES = {
    "vermelho": (1, "Emergência", 0),
    "laranja": (2, "Muito urgente", 10),
    "amarelo": (3, "Urgente", 60),
    "verde": (4, "Pouco urgente", 120),
    "azul": (5, "Não urgente", 240),
}

CATEGORIAS = {
    "emergencia": "Pronto Atendimento",
    "clinico_geral": "Clínica Geral",
    "pediatria": "Pediatria",
    "cardiologia": "Cardiologia",
    "dermatologia": "Dermatologia",
}

# Sinais de alarme: se aparecerem, a prioridade nunca fica abaixo do indicado,
# mesmo que a IA erre. É a "rede de segurança" do sistema.
SINAIS_VERMELHO = [
    "nao respira", "parou de respirar", "inconsciente", "desmaiou e nao acorda",
    "convulsao", "convulsionando", "parada cardiaca", "sangramento que nao para",
    "hemorragia", "engasgado", "overdose",
]
SINAIS_LARANJA = [
    "dor no peito", "aperto no peito", "falta de ar", "dificuldade para respirar",
    "desmaio", "desmaiei", "boca torta", "fala enrolada", "lado do corpo dormente",
    "sangramento", "febre alta", "bebe com febre", "vomitando sangue",
    "pensando em se matar", "quero morrer", "reacao alergica", "garganta fechando",
]

LIMITE_LOTACAO_ALTA = 70
LIMITE_SUPERLOTACAO = 90
MINUTOS_POR_PACIENTE = 15
FATOR_LOTACAO = {"normal": 1.0, "alta": 1.5, "superlotado": 2.0}

ENCAMINHAMENTO_PA = "pronto_atendimento"
ENCAMINHAMENTO_ELETIVO = "agendamento_eletivo"


def normalizar_texto(texto: str) -> str:
    """Minúsculas e sem acento: 'Convulsão' vira 'convulsao'."""
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def validar_mensagem(mensagem: str) -> str:
    """A mensagem do paciente deve ter de 10 a 2000 caracteres."""
    if not isinstance(mensagem, str):
        raise ValueError("Mensagem deve ser um texto")
    limpa = mensagem.strip()
    if len(limpa) < 10:
        raise ValueError("Mensagem deve ter pelo menos 10 caracteres")
    if len(limpa) > 2000:
        raise ValueError("Mensagem deve ter no máximo 2000 caracteres")
    return limpa


def detectar_sinais_alarme(mensagem: str) -> str | None:
    """Devolve 'vermelho', 'laranja' ou None conforme os sinais encontrados."""
    texto = normalizar_texto(mensagem)
    if any(sinal in texto for sinal in SINAIS_VERMELHO):
        return "vermelho"
    if any(sinal in texto for sinal in SINAIS_LARANJA):
        return "laranja"
    return None


def ordem_prioridade(prioridade: str) -> int:
    if prioridade not in PRIORIDADES:
        raise ValueError("Prioridade inválida")
    return PRIORIDADES[prioridade][0]


def validar_classificacao(dados: dict) -> dict:
    """Confere se a classificação (vinda da IA ou do profissional) é válida."""
    if not isinstance(dados, dict):
        raise ValueError("Classificação deve ser um objeto")

    categoria = str(dados.get("categoria", "")).strip().lower()
    prioridade = str(dados.get("prioridade", "")).strip().lower()
    motivo = str(dados.get("motivo", "")).strip()

    if categoria not in CATEGORIAS:
        raise ValueError("Categoria inválida")
    if prioridade not in PRIORIDADES:
        raise ValueError("Prioridade inválida")
    if len(motivo) < 3:
        raise ValueError("Motivo da consulta é obrigatório")

    return {
        "categoria": categoria,
        "prioridade": prioridade,
        "motivo": motivo[:300],
        "departamento": CATEGORIAS[categoria],
    }


def aplicar_regra_seguranca(classificacao: dict, mensagem: str) -> dict:
    """Se houver sinal de alarme e a prioridade estiver baixa demais, sobe a
    prioridade e manda para o Pronto Atendimento. Nunca rebaixa."""
    resultado = dict(classificacao, elevada_por_regra=False)
    minima = detectar_sinais_alarme(mensagem)

    if minima and ordem_prioridade(resultado["prioridade"]) > ordem_prioridade(minima):
        resultado["prioridade"] = minima
        resultado["categoria"] = "emergencia"
        resultado["departamento"] = CATEGORIAS["emergencia"]
        resultado["elevada_por_regra"] = True

    return resultado


def calcular_lotacao(ocupados: int, capacidade: int) -> dict:
    """Percentual de ocupação do pronto atendimento e o nível."""
    if capacidade <= 0:
        raise ValueError("Capacidade deve ser maior que zero")
    if ocupados < 0:
        raise ValueError("Ocupação não pode ser negativa")

    percentual = round(ocupados / capacidade * 100, 1)
    if percentual >= LIMITE_SUPERLOTACAO:
        nivel = "superlotado"
    elif percentual >= LIMITE_LOTACAO_ALTA:
        nivel = "alta"
    else:
        nivel = "normal"
    return {"percentual": percentual, "nivel": nivel}


def decidir_encaminhamento(prioridade: str, nivel_lotacao: str) -> str:
    """Com o PA superlotado, casos verdes e azuis vão para agendamento,
    liberando o PA para quem precisa. Vermelho/laranja/amarelo: sempre PA."""
    ordem_prioridade(prioridade)  # valida
    if nivel_lotacao not in FATOR_LOTACAO:
        raise ValueError("Nível de lotação inválido")

    if nivel_lotacao == "superlotado" and prioridade in ("verde", "azul"):
        return ENCAMINHAMENTO_ELETIVO
    return ENCAMINHAMENTO_PA


def estimar_espera(posicao: int, prioridade: str, nivel_lotacao: str) -> int:
    """Tempo estimado de espera em minutos. Vermelho é atendido na hora."""
    if posicao < 1:
        raise ValueError("Posição na fila deve ser 1 ou maior")
    ordem_prioridade(prioridade)
    if nivel_lotacao not in FATOR_LOTACAO:
        raise ValueError("Nível de lotação inválido")

    if prioridade == "vermelho":
        return 0
    return int((posicao - 1) * MINUTOS_POR_PACIENTE * FATOR_LOTACAO[nivel_lotacao])


def ordenar_fila(casos: list[dict]) -> list[dict]:
    """Ordena por prioridade (vermelho primeiro) e, empatando, por chegada.
    Casos sem triagem (IA fora do ar) ficam logo depois dos laranjas,
    para que um profissional os analise rápido."""

    def chave(caso):
        prioridade = caso.get("prioridade")
        ordem = ordem_prioridade(prioridade) if prioridade in PRIORIDADES else 2.5
        return (ordem, caso.get("criado_em", ""))

    return sorted(casos, key=chave)
