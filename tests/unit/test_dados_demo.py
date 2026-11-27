"""Testes dos dados fictícios do modo demonstração."""

from src.classificador_regras import ClassificadorRegras
from src.dados_demo import CASOS_DEMO, carregar_dados_demo
from src.repositorio import RepositorioMemoria
from src.servicos import Servicos
from tests.apoio import CHAVE_INDICE_TESTE, CHAVE_TESTE


def criar_servicos():
    return Servicos(RepositorioMemoria(), CHAVE_TESTE, CHAVE_INDICE_TESTE, ia=ClassificadorRegras())


def test_sao_10_casos():
    assert len(CASOS_DEMO) == 10


def test_carrega_os_10_casos():
    servicos = criar_servicos()
    assert carregar_dados_demo(servicos) == 10
    assert len(servicos.listar_fila()) == 10


def test_nao_carrega_de_novo_se_ja_existem_casos():
    servicos = criar_servicos()
    carregar_dados_demo(servicos)
    assert carregar_dados_demo(servicos) == 0
    assert len(servicos.listar_fila()) == 10


def test_nao_carrega_se_ja_existe_qualquer_caso_real():
    servicos = criar_servicos()
    servicos.receber_mensagem("Maria Silva", "81999998888", "Tosse há três dias")
    assert carregar_dados_demo(servicos) == 0


def test_casos_cobrem_todas_as_cores_e_varios_departamentos():
    servicos = criar_servicos()
    carregar_dados_demo(servicos)
    fila = servicos.listar_fila()
    assert {c["prioridade"] for c in fila} == {"vermelho", "laranja", "amarelo", "verde", "azul"}
    assert len({c["departamento"] for c in fila}) == 5
    assert fila[0]["prioridade"] == "vermelho"


def test_dados_sao_claramente_ficticios():
    for caso in CASOS_DEMO:
        assert caso["nome"].endswith("(fictício)")
        assert caso["contato"].startswith("(00)")
