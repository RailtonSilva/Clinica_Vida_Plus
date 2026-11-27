"""
TESTES UNITÁRIOS - Clínica Médica & Agendamento

Técnicas usadas:
- Padrão AAA (Arrange, Act, Assert)
- Classes de Equivalência (grupos de valores que se comportam igual)
- Análise de Valor Limite (valores na "fronteira" das regras)
- Validação de exceções com pytest.raises
"""

import pytest

from src.regras import (
    aplicar_desconto_idade,
    calcular_multa_cancelamento,
    calcular_valor_consulta,
    validar_horario,
    validar_idade,
    validar_nome_paciente,
)


# 1. validar_nome_paciente -----------------------------------------

def test_nome_valido_e_retornado():
    # Arrange
    nome = "Maria Silva"
    # Act
    resultado = validar_nome_paciente(nome)
    # Assert
    assert resultado == "Maria Silva"


@pytest.mark.parametrize(
    "nome, esperado",
    [
        ("Ana", "Ana"),                  
        ("  João  ", "João"),            
        ("A" * 100, "A" * 100),         
    ],
)
def test_nome_valores_limite_validos(nome, esperado):
    assert validar_nome_paciente(nome) == esperado


@pytest.mark.parametrize(
    "nome_invalido",
    [
        "Jo",          
        "",            
        "   ",         
        "A" * 101,     
        123,           
    ],
)
def test_nome_invalido_gera_erro(nome_invalido):
    with pytest.raises(ValueError):
        validar_nome_paciente(nome_invalido)


# 2. validar_idade -----------------------------------------------


@pytest.mark.parametrize(
    "idade",
    [
        0,     # limite inferior (recém-nascido)
        1,     # logo acima do limite inferior
        35,    # classe de equivalência: idade comum
        119,   # logo abaixo do limite superior
        120,   # limite superior
    ],
)
def test_idade_valida(idade):
    # Act
    resultado = validar_idade(idade)
    # Assert
    assert resultado == idade


@pytest.mark.parametrize(
    "idade_invalida, mensagem",
    [
        (-1, "negativa"),       # limite: logo abaixo de 0
        (-30, "negativa"),      # classe: negativos
        (121, "maior que 120"), # limite: logo acima de 120
        (200, "maior que 120"), # classe: muito alta
    ],
)
def test_idade_invalida_gera_erro(idade_invalida, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        validar_idade(idade_invalida)



# 3. validar_horario------------------------------------------------------------

@pytest.mark.parametrize(
    "horario, esperado",
    [
        ("08:00", "08:00"),   # limite: primeira consulta do dia
        ("8:30", "08:30"),    # aceita hora com 1 dígito
        ("12:00", "12:00"),   # classe: meio do dia
        ("17:30", "17:30"),   # limite: última consulta do dia
    ],
)
def test_horario_valido(horario, esperado):
    assert validar_horario(horario) == esperado


@pytest.mark.parametrize(
    "horario_invalido, mensagem",
    [
        ("07:30", "fora do funcionamento"),  # limite: antes de abrir
        ("18:00", "fora do funcionamento"),  # limite: já fechou
        ("10:15", ":00 ou :30"),             # minuto não permitido
        ("10h30", "formato"),                # formato errado
        ("abc", "formato"),                  # texto qualquer
        ("10:30:00", "formato"),             # com segundos
    ],
)
def test_horario_invalido_gera_erro(horario_invalido, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        validar_horario(horario_invalido)



# 4. calcular_valor_consulta---------------------------------


@pytest.mark.parametrize(
    "especialidade, tem_convenio, esperado",
    [
        ("clinico_geral", False, 150.0),
        ("pediatria", False, 180.0),
        ("dermatologia", False, 200.0),
        ("cardiologia", False, 250.0),
        ("clinico_geral", True, 75.0),    # convênio: 50% de 150
        ("cardiologia", True, 125.0),     # convênio: 50% de 250
    ],
)
def test_valor_da_consulta(especialidade, tem_convenio, esperado):
    # Act
    resultado = calcular_valor_consulta(especialidade, tem_convenio)
    # Assert
    assert resultado == esperado


@pytest.mark.parametrize(
    "especialidade_invalida",
    ["ortopedia", "", "Cardiologia"],  # não atendida / vazia / letra maiúscula
)
def test_especialidade_invalida_gera_erro(especialidade_invalida):
    with pytest.raises(ValueError, match="Especialidade não atendida"):
        calcular_valor_consulta(especialidade_invalida, False)



# 5. aplicar_desconto_idade-------------------------------------------------


@pytest.mark.parametrize(
    "idade, esperado",
    [
        (0, 90.0),     # criança (limite inferior): 10%
        (11, 90.0),    # limite: última idade de criança
        (12, 100.0),   # limite: primeira idade sem desconto
        (30, 100.0),   # classe: adulto
        (59, 100.0),   # limite: última idade sem desconto
        (60, 80.0),    # limite: primeira idade de idoso: 20%
        (85, 80.0),    # classe: idoso
    ],
)
def test_desconto_por_idade(idade, esperado):
    # Arrange
    valor = 100.0
    # Act
    resultado = aplicar_desconto_idade(valor, idade)
    # Assert
    assert resultado == esperado


def test_desconto_valor_zero_continua_zero():
    assert aplicar_desconto_idade(0, 70) == 0.0


@pytest.mark.parametrize(
    "valor, idade",
    [
        (-1, 30),     # valor negativo
        (100, -1),    # idade negativa
        (100, 121),   # idade acima do limite
    ],
)
def test_desconto_entradas_invalidas_geram_erro(valor, idade):
    with pytest.raises(ValueError):
        aplicar_desconto_idade(valor, idade)



# 6. calcular_multa_cancelamento----------------------------------------------


@pytest.mark.parametrize(
    "horas, esperado",
    [
        (48, 0.0),      # classe: bem antecipado
        (24, 0.0),      # limite: exatamente 24h, sem multa
        (23.9, 30.0),   # limite: logo abaixo de 24h: 30%
        (12, 30.0),     # limite: exatamente 12h: 30%
        (11.9, 50.0),   # limite: logo abaixo de 12h: 50%
        (0, 50.0),      # limite inferior: em cima da hora
    ],
)
def test_multa_de_cancelamento(horas, esperado):
    # Arrange
    valor = 100.0
    # Act
    multa = calcular_multa_cancelamento(valor, horas)
    # Assert
    assert multa == esperado


@pytest.mark.parametrize(
    "valor, horas, mensagem",
    [
        (-10, 24, "Valor não pode ser negativo"),
        (100, -1, "Antecedência não pode ser negativa"),
    ],
)
def test_multa_entradas_invalidas_geram_erro(valor, horas, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        calcular_multa_cancelamento(valor, horas)


# =====================================================
# Casos adicionados na versão 2 (testes aprimorados)
# =====================================================

@pytest.mark.parametrize(
    "horario, esperado",
    [
        ("08:30", "08:30"),   # segundo horário do dia
        ("17:00", "17:00"),   # penúltimo horário do dia
        ("09:00", "09:00"),
    ],
)
def test_horario_valores_proximos_aos_limites(horario, esperado):
    assert validar_horario(horario) == esperado


@pytest.mark.parametrize("horario_invalido", ["", ":", "24:00", "-1:30", " 10:30"])
def test_horario_entradas_estranhas_geram_erro(horario_invalido):
    with pytest.raises(ValueError):
        validar_horario(horario_invalido)


@pytest.mark.parametrize(
    "especialidade, tem_convenio, idade, esperado",
    [
        ("dermatologia", True, 65, 80.0),   # 200 -> 100 (convênio) -> 80 (idoso)
        ("pediatria", True, 5, 81.0),       # 180 -> 90 (convênio) -> 81 (criança)
        ("clinico_geral", False, 30, 150.0),
    ],
)
def test_convenio_e_desconto_por_idade_juntos(especialidade, tem_convenio, idade, esperado):
    # Arrange
    valor = calcular_valor_consulta(especialidade, tem_convenio)
    # Act
    resultado = aplicar_desconto_idade(valor, idade)
    # Assert
    assert resultado == esperado


@pytest.mark.parametrize("horas", [0, 12, 24])
def test_multa_de_consulta_gratuita_e_zero(horas):
    assert calcular_multa_cancelamento(0, horas) == 0.0


def test_multa_arredonda_para_duas_casas():
    # 30% de 99.99 = 29.997 -> 30.0
    assert calcular_multa_cancelamento(99.99, 13) == 30.0
