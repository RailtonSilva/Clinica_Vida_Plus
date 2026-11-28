"""Integração: a inicialização precisa se recuperar quando o banco falha.

Bug real de deploy: o banco recusou a 1ª requisição (permissão / projeto
pausado), o admin não foi criado e o servidor nunca tentou de novo.
"""

import pytest
from fastapi.testclient import TestClient

from src import app as modulo_app
from src.repositorio import ErroBanco, RepositorioMemoria
from tests.apoio import SENHA_FORTE


class BancoInstavel(RepositorioMemoria):
    """Falha nas primeiras `falhas` consultas e depois funciona."""

    def __init__(self, falhas):
        super().__init__()
        self.falhas = falhas

    def listar(self, tabela, **filtros):
        if self.falhas > 0:
            self.falhas -= 1
            raise ErroBanco("Erro do banco: HTTP 403")
        return super().listar(tabela, **filtros)


@pytest.fixture
def banco_instavel(monkeypatch):
    banco = BancoInstavel(falhas=1)
    monkeypatch.setattr(modulo_app, "criar_repositorio", lambda: banco)
    monkeypatch.setenv("ADMIN_EMAIL", "admin@clinica.com")
    monkeypatch.setenv("ADMIN_SENHA", SENHA_FORTE)
    monkeypatch.setenv("DEMO_EMAIL", "demo@clinica.com")
    monkeypatch.setenv("DEMO_SENHA", SENHA_FORTE)
    monkeypatch.setenv("MODO_DEMO", "1")
    modulo_app.estado.servicos = None
    yield banco
    modulo_app.estado.servicos = None


def test_falha_na_inicializacao_nao_fica_guardada(banco_instavel):
    with pytest.raises(ErroBanco):
        modulo_app.obter_servicos()
    assert modulo_app.estado.servicos is None   # não marcou como pronta


def test_segunda_tentativa_cria_admin_demo_e_dados(banco_instavel):
    with pytest.raises(ErroBanco):
        modulo_app.obter_servicos()

    servicos = modulo_app.obter_servicos()       # o banco voltou

    assert servicos.autenticar("admin@clinica.com", SENHA_FORTE)["papel"] == "admin"
    assert servicos.autenticar("demo@clinica.com", SENHA_FORTE)["departamento"] is None
    assert len(servicos.listar_fila()) == 10


def test_pelo_site_primeiro_503_depois_login_funciona(banco_instavel):
    cliente = TestClient(modulo_app.app)
    assert cliente.get("/").status_code == 503

    resposta = cliente.post("/login", data={"email": "admin@clinica.com", "senha": SENHA_FORTE},
                            follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/admin"


def test_senha_fraca_do_admin_mostra_erro_claro(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@clinica.com")
    monkeypatch.setenv("ADMIN_SENHA", "123")
    modulo_app.estado.servicos = None
    try:
        with pytest.raises(ValueError, match="ADMIN_SENHA"):
            modulo_app.obter_servicos()
        assert modulo_app.estado.servicos is None
    finally:
        modulo_app.estado.servicos = None
