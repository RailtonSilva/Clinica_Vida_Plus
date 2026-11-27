"""Testes unitários das regras de triagem e da fila."""

import pytest

from src.triagem import (
    aplicar_regra_seguranca,
    calcular_lotacao,
    decidir_encaminhamento,
    detectar_sinais_alarme,
    estimar_espera,
    normalizar_texto,
    ordem_prioridade,
    ordenar_fila,
    validar_classificacao,
    validar_mensagem,
)


# =====================================================
# validar_mensagem
# =====================================================

@pytest.mark.parametrize(
    "mensagem, esperado",
    [
        ("Dor de cabeça", "Dor de cabeça"),
        ("  Tosse seca há dias  ", "Tosse seca há dias"),  # remove espaços
        ("a" * 10, "a" * 10),                              # limite mínimo
        ("a" * 2000, "a" * 2000),                          # limite máximo
    ],
)
def test_mensagem_valida(mensagem, esperado):
    assert validar_mensagem(mensagem) == esperado


@pytest.mark.parametrize("invalida", ["a" * 9, "", "          ", "a" * 2001, None, 123])
def test_mensagem_invalida_gera_erro(invalida):
    with pytest.raises(ValueError):
        validar_mensagem(invalida)


# =====================================================
# detectar_sinais_alarme
# =====================================================

@pytest.mark.parametrize(
    "mensagem, esperado",
    [
        ("Meu pai está INCONSCIENTE no chão", "vermelho"),
        ("Minha filha teve uma Convulsão", "vermelho"),   # com acento e maiúscula
        ("Estou com dor no peito", "laranja"),
        ("Sinto  falta   de  ar", "laranja"),              # espaços extras
        ("Febre alta desde ontem", "laranja"),
        ("Tosse e coriza há três dias", None),
        ("Quero marcar check-up", None),
    ],
)
def test_detectar_sinais_de_alarme(mensagem, esperado):
    assert detectar_sinais_alarme(mensagem) == esperado


def test_normalizar_texto_remove_acentos_e_maiusculas():
    assert normalizar_texto("  Coração   ACELERADO ") == "coracao acelerado"


# =====================================================
# validar_classificacao
# =====================================================

def test_classificacao_valida_ganha_departamento():
    # Arrange
    dados = {"categoria": "Cardiologia", "prioridade": " AMARELO ", "motivo": "Palpitações"}
    # Act
    resultado = validar_classificacao(dados)
    # Assert
    assert resultado == {
        "categoria": "cardiologia", "prioridade": "amarelo",
        "motivo": "Palpitações", "departamento": "Cardiologia",
    }


def test_classificacao_corta_motivo_muito_longo():
    resultado = validar_classificacao({"categoria": "pediatria", "prioridade": "verde", "motivo": "x" * 500})
    assert len(resultado["motivo"]) == 300


@pytest.mark.parametrize(
    "dados",
    [
        {"categoria": "ortopedia", "prioridade": "verde", "motivo": "Dor"},     # categoria inexistente
        {"categoria": "pediatria", "prioridade": "roxo", "motivo": "Febre"},    # prioridade inexistente
        {"categoria": "pediatria", "prioridade": "verde", "motivo": "  "},      # sem motivo
        {"categoria": "pediatria", "prioridade": "verde"},                       # campo faltando
        "não é um dicionário",
    ],
)
def test_classificacao_invalida_gera_erro(dados):
    with pytest.raises(ValueError):
        validar_classificacao(dados)


# =====================================================
# aplicar_regra_seguranca (rede de proteção contra erro da IA)
# =====================================================

def _classificacao(prioridade, categoria="clinico_geral"):
    return validar_classificacao({"categoria": categoria, "prioridade": prioridade, "motivo": "Teste"})


@pytest.mark.parametrize(
    "prioridade_ia, mensagem, prioridade_final, elevada",
    [
        ("azul", "Estou com dor no peito", "laranja", True),        # IA errou: sobe para laranja
        ("verde", "Meu filho teve convulsão", "vermelho", True),     # IA errou: sobe para vermelho
        ("laranja", "Meu filho teve convulsão", "vermelho", True),
        ("vermelho", "Estou com dor no peito", "vermelho", False),   # nunca rebaixa
        ("laranja", "Estou com dor no peito", "laranja", False),     # já estava certo
        ("verde", "Tosse há dois dias", "verde", False),             # sem alarme: não mexe
    ],
)
def test_regra_de_seguranca(prioridade_ia, mensagem, prioridade_final, elevada):
    # Act
    resultado = aplicar_regra_seguranca(_classificacao(prioridade_ia), mensagem)
    # Assert
    assert resultado["prioridade"] == prioridade_final
    assert resultado["elevada_por_regra"] is elevada


def test_regra_de_seguranca_manda_para_pronto_atendimento():
    resultado = aplicar_regra_seguranca(_classificacao("azul", "dermatologia"), "falta de ar forte")
    assert resultado["categoria"] == "emergencia"
    assert resultado["departamento"] == "Pronto Atendimento"


# =====================================================
# calcular_lotacao
# =====================================================

@pytest.mark.parametrize(
    "ocupados, capacidade, percentual, nivel",
    [
        (0, 50, 0.0, "normal"),
        (34, 50, 68.0, "normal"),
        (35, 50, 70.0, "alta"),          # limite: 70%
        (44, 50, 88.0, "alta"),
        (45, 50, 90.0, "superlotado"),   # limite: 90%
        (60, 50, 120.0, "superlotado"),  # acima da capacidade (macas no corredor)
    ],
)
def test_calcular_lotacao(ocupados, capacidade, percentual, nivel):
    assert calcular_lotacao(ocupados, capacidade) == {"percentual": percentual, "nivel": nivel}


@pytest.mark.parametrize("ocupados, capacidade", [(10, 0), (10, -5), (-1, 50)])
def test_lotacao_invalida_gera_erro(ocupados, capacidade):
    with pytest.raises(ValueError):
        calcular_lotacao(ocupados, capacidade)


# =====================================================
# decidir_encaminhamento
# =====================================================

@pytest.mark.parametrize(
    "prioridade, nivel, esperado",
    [
        ("verde", "superlotado", "agendamento_eletivo"),
        ("azul", "superlotado", "agendamento_eletivo"),
        ("amarelo", "superlotado", "pronto_atendimento"),   # urgente nunca sai do PA
        ("vermelho", "superlotado", "pronto_atendimento"),
        ("verde", "alta", "pronto_atendimento"),            # só com superlotação
        ("azul", "normal", "pronto_atendimento"),
    ],
)
def test_encaminhamento(prioridade, nivel, esperado):
    assert decidir_encaminhamento(prioridade, nivel) == esperado


@pytest.mark.parametrize("prioridade, nivel", [("roxo", "normal"), ("verde", "lotado")])
def test_encaminhamento_invalido_gera_erro(prioridade, nivel):
    with pytest.raises(ValueError):
        decidir_encaminhamento(prioridade, nivel)


# =====================================================
# estimar_espera
# =====================================================

@pytest.mark.parametrize(
    "posicao, prioridade, nivel, minutos",
    [
        (1, "verde", "normal", 0),          # primeiro da fila
        (3, "verde", "normal", 30),         # 2 na frente x 15 min
        (3, "verde", "alta", 45),           # x 1.5
        (3, "verde", "superlotado", 60),    # x 2
        (10, "vermelho", "superlotado", 0), # vermelho é atendido na hora
    ],
)
def test_estimar_espera(posicao, prioridade, nivel, minutos):
    assert estimar_espera(posicao, prioridade, nivel) == minutos


@pytest.mark.parametrize(
    "posicao, prioridade, nivel",
    [(0, "verde", "normal"), (-1, "verde", "normal"), (1, "roxo", "normal"), (1, "verde", "x")],
)
def test_estimar_espera_invalida_gera_erro(posicao, prioridade, nivel):
    with pytest.raises(ValueError):
        estimar_espera(posicao, prioridade, nivel)


# =====================================================
# ordenar_fila
# =====================================================

def test_fila_ordena_por_prioridade_e_depois_por_chegada():
    # Arrange
    casos = [
        {"id": 1, "prioridade": "verde", "criado_em": "2026-11-27T10:00"},
        {"id": 2, "prioridade": "vermelho", "criado_em": "2026-11-27T10:05"},
        {"id": 3, "prioridade": "verde", "criado_em": "2026-11-27T09:00"},
        {"id": 4, "prioridade": None, "criado_em": "2026-11-27T08:00"},   # sem triagem
        {"id": 5, "prioridade": "laranja", "criado_em": "2026-11-27T11:00"},
        {"id": 6, "prioridade": "amarelo", "criado_em": "2026-11-27T07:00"},
    ]
    # Act
    ordem = [c["id"] for c in ordenar_fila(casos)]
    # Assert: vermelho, laranja, sem triagem, amarelo, verdes por ordem de chegada
    assert ordem == [2, 5, 4, 6, 3, 1]


def test_ordem_prioridade_invalida_gera_erro():
    with pytest.raises(ValueError):
        ordem_prioridade("preto")
