"""Integração: conta de demonstração e faixa de aviso."""

import pytest
from fastapi.testclient import TestClient

from src import app as modulo_app
from src.ia import TriagemIA
from tests.apoio import SENHA_FORTE, ClienteFixo
from tests.integration.conftest import fazer_login

DEMO_EMAIL = "demo@clinica.com"


@pytest.fixture
def cliente_demo(servicos):
    servicos.garantir_demo("Recrutador Demo", DEMO_EMAIL, SENHA_FORTE)
    c = TestClient(modulo_app.app)
    assert fazer_login(c, DEMO_EMAIL).headers["location"] == "/painel"
    return c


def _dois_casos(cliente, servicos):
    """Um caso de Pediatria e um de Cardiologia."""
    cliente.post("/api/mensagens", json={"nome": "Maria Silva", "contato": "81999998888",
                                         "mensagem": "Meu filho está com tosse há dois dias"})
    servicos.ia = TriagemIA(cliente=ClienteFixo("cardiologia", "amarelo", "Palpitação"))
    cliente.post("/api/mensagens", json={"nome": "José Lima", "contato": "81999998877",
                                         "mensagem": "Coração acelerado à noite"})


def test_demo_ve_todos_os_departamentos(cliente, cliente_demo, servicos):
    _dois_casos(cliente, servicos)
    fila = cliente_demo.get("/api/fila").json()
    assert {c["departamento"] for c in fila} == {"Pediatria", "Cardiologia"}
    assert "Todos os departamentos" in cliente_demo.get("/painel").text


def test_demo_abre_caso_de_qualquer_departamento(cliente, cliente_demo, servicos):
    _dois_casos(cliente, servicos)
    assert cliente_demo.get("/api/casos/2").status_code == 200
    assert cliente_demo.get("/painel/casos/2").status_code == 200


def test_profissional_comum_continua_restrito(cliente, cliente_profissional, servicos):
    _dois_casos(cliente, servicos)
    assert cliente_profissional.get("/api/casos/2").status_code == 403


@pytest.mark.parametrize(
    "metodo, rota, dados",
    [
        ("get", "/admin", None),
        ("get", "/api/usuarios", None),
        ("post", "/admin/usuarios/2/aprovar", {"papel": "admin", "departamento": ""}),
        ("post", "/admin/lotacao", {"ocupados": 1, "capacidade": 50}),
    ],
)
def test_demo_nao_tem_poder_de_admin(cliente_demo, metodo, rota, dados):
    resposta = getattr(cliente_demo, metodo)(rota, **({"data": dados} if dados else {}))
    assert resposta.status_code == 403


def test_demo_nao_altera_lotacao_pela_api(cliente_demo):
    assert cliente_demo.put("/api/lotacao", json={"ocupados": 1, "capacidade": 50}).status_code == 403


def test_faixa_aparece_no_modo_demonstracao(cliente, monkeypatch):
    monkeypatch.setenv("MODO_DEMO", "1")
    for rota in ("/", "/login"):
        assert "Projeto de demonstração: não envie dados reais" in cliente.get(rota).text


def test_faixa_nao_aparece_fora_do_modo_demonstracao(cliente):
    assert "Projeto de demonstração" not in cliente.get("/").text


def test_inicializacao_cria_conta_demo_pelas_variaveis(monkeypatch):
    monkeypatch.setenv("DEMO_EMAIL", DEMO_EMAIL)
    monkeypatch.setenv("DEMO_SENHA", SENHA_FORTE)
    modulo_app.estado.servicos = None
    try:
        usuario = modulo_app.obter_servicos().autenticar(DEMO_EMAIL, SENHA_FORTE)
        assert (usuario["papel"], usuario["departamento"]) == ("profissional", None)
    finally:
        modulo_app.estado.servicos = None


def test_modo_demo_carrega_dados_ficticios_na_inicializacao(monkeypatch):
    monkeypatch.setenv("MODO_DEMO", "1")
    monkeypatch.setenv("DEMO_EMAIL", DEMO_EMAIL)
    monkeypatch.setenv("DEMO_SENHA", SENHA_FORTE)
    modulo_app.estado.servicos = None
    try:
        c = TestClient(modulo_app.app)
        fazer_login(c, DEMO_EMAIL)
        painel = c.get("/painel").text
        assert "Emergência" in painel and "Não urgente" in painel
        assert len(c.get("/api/fila").json()) == 10
    finally:
        modulo_app.estado.servicos = None


def test_sem_modo_demo_nao_carrega_dados(monkeypatch):
    monkeypatch.setenv("DEMO_EMAIL", DEMO_EMAIL)
    monkeypatch.setenv("DEMO_SENHA", SENHA_FORTE)
    modulo_app.estado.servicos = None
    try:
        assert modulo_app.obter_servicos().listar_fila() == []
    finally:
        modulo_app.estado.servicos = None
