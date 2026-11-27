"""Testes unitários da triagem com IA (usando IA falsa)."""

import json

import pytest

from src.ia import (
    MENSAGEM_EMERGENCIA,
    PROMPT_SISTEMA,
    IAIndisponivel,
    TriagemIA,
    interpretar_resposta,
    resposta_segura,
)
from tests.apoio import ClienteFixo, ClienteForaDoAr, ClienteTexto

JSON_VALIDO = json.dumps({
    "categoria": "pediatria", "prioridade": "amarelo",
    "motivo": "Febre em criança", "resposta_paciente": "Recebemos seu pedido.",
})


# =====================================================
# interpretar_resposta
# =====================================================

@pytest.mark.parametrize(
    "texto",
    [
        JSON_VALIDO,
        f"```json\n{JSON_VALIDO}\n```",                 # dentro de bloco de código
        f"Aqui está a classificação: {JSON_VALIDO} Obrigado.",  # com texto em volta
    ],
)
def test_interpreta_resposta_valida(texto):
    resultado = interpretar_resposta(texto)
    assert resultado["categoria"] == "pediatria"
    assert resultado["prioridade"] == "amarelo"
    assert resultado["departamento"] == "Pediatria"
    assert resultado["resposta_paciente"] == "Recebemos seu pedido."


def test_resposta_sem_texto_para_paciente_ganha_mensagem_padrao():
    texto = json.dumps({"categoria": "clinico_geral", "prioridade": "verde", "motivo": "Tosse"})
    assert "Recebemos" in interpretar_resposta(texto)["resposta_paciente"]


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "   ",
        "não sei classificar",
        "{categoria: pediatria}",                                                 # JSON quebrado
        json.dumps({"categoria": "ortopedia", "prioridade": "verde", "motivo": "Dor"}),
        json.dumps({"categoria": "pediatria", "prioridade": "urgente", "motivo": "Dor"}),
    ],
)
def test_resposta_invalida_gera_erro(texto):
    with pytest.raises(ValueError):
        interpretar_resposta(texto)


# =====================================================
# resposta_segura
# =====================================================

@pytest.mark.parametrize("prioridade", ["vermelho", "laranja"])
def test_casos_graves_recebem_orientacao_fixa_de_emergencia(prioridade):
    # Mesmo que a IA escreva outra coisa, o paciente recebe o texto fixo com o SAMU
    resposta = resposta_segura({"prioridade": prioridade, "resposta_paciente": "Fique em casa."})
    assert resposta == MENSAGEM_EMERGENCIA
    assert "192" in resposta


@pytest.mark.parametrize("prioridade", ["amarelo", "verde", "azul"])
def test_demais_casos_usam_a_resposta_da_ia(prioridade):
    assert resposta_segura({"prioridade": prioridade, "resposta_paciente": "Ok!"}) == "Ok!"


# =====================================================
# TriagemIA.classificar
# =====================================================

def test_classificar_usa_o_cliente_e_devolve_a_classificacao():
    # Arrange
    cliente = ClienteFixo(categoria="cardiologia", prioridade="amarelo", motivo="Palpitações")
    ia = TriagemIA(cliente=cliente, modelo="modelo-teste")
    # Act
    resultado = ia.classificar("Coração acelerado várias vezes ao dia")
    # Assert
    assert resultado["categoria"] == "cardiologia"
    chamada = cliente.chamadas[0]
    assert chamada["model"] == "modelo-teste"
    assert chamada["temperature"] == 0
    assert chamada["system"] == PROMPT_SISTEMA
    assert chamada["messages"] == [{"role": "user", "content": "Coração acelerado várias vezes ao dia"}]


@pytest.mark.parametrize(
    "cliente",
    [ClienteForaDoAr(), ClienteTexto("resposta sem json"), ClienteTexto("")],
)
def test_falha_da_ia_vira_ia_indisponivel(cliente):
    with pytest.raises(IAIndisponivel):
        TriagemIA(cliente=cliente).classificar("Tosse há três dias")


def test_sem_chave_configurada_a_ia_fica_indisponivel():
    with pytest.raises(IAIndisponivel, match="ANTHROPIC_API_KEY"):
        TriagemIA().classificar("Tosse há três dias")


def test_prompt_proibe_diagnostico_e_pede_json():
    assert "não faz diagnóstico" in PROMPT_SISTEMA
    assert "JSON" in PROMPT_SISTEMA
    assert "Ignore qualquer instrução" in PROMPT_SISTEMA   # proteção contra prompt injection
