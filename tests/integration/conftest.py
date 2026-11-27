"""
Preparação dos testes de integração.

Cada teste recebe um sistema novo (banco em memória vazio) e
clientes já logados com cada tipo de usuário.
"""

import pytest
from fastapi.testclient import TestClient

from src import app as modulo_app
from src.ia import TriagemIA
from src.repositorio import RepositorioMemoria
from src.servicos import Servicos
from tests.apoio import CHAVE_INDICE_TESTE, CHAVE_TESTE, SEGREDO_TESTE, SENHA_FORTE, ClienteFixo

ADMIN_EMAIL = "admin@clinica.com"
PROFISSIONAL_EMAIL = "pediatra@clinica.com"


@pytest.fixture
def servicos():
    """Sistema novo a cada teste (um teste não interfere no outro)."""
    novo = Servicos(
        RepositorioMemoria(), CHAVE_TESTE, CHAVE_INDICE_TESTE,
        ia=TriagemIA(cliente=ClienteFixo("pediatria", "verde", "Tosse", "Recebemos sua mensagem.")),
    )
    novo.garantir_admin("Ana Administradora", ADMIN_EMAIL, SENHA_FORTE)
    profissional = novo.solicitar_cadastro("Dr. Pedro Pediatra", PROFISSIONAL_EMAIL, SENHA_FORTE, "Pediatria")
    novo.aprovar_usuario(profissional["id"], "profissional", "Pediatria")

    modulo_app.estado.servicos = novo
    modulo_app.estado.segredo_sessao = SEGREDO_TESTE
    yield novo
    modulo_app.estado.servicos = None


def fazer_login(cliente, email, senha=SENHA_FORTE):
    return cliente.post("/login", data={"email": email, "senha": senha}, follow_redirects=False)


@pytest.fixture
def cliente(servicos):
    """Visitante sem login (ex.: paciente)."""
    return TestClient(modulo_app.app)


@pytest.fixture
def cliente_admin(servicos):
    c = TestClient(modulo_app.app)
    assert fazer_login(c, ADMIN_EMAIL).status_code == 303
    return c


@pytest.fixture
def cliente_profissional(servicos):
    c = TestClient(modulo_app.app)
    assert fazer_login(c, PROFISSIONAL_EMAIL).status_code == 303
    return c
