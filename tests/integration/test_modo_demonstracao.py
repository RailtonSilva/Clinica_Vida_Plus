"""Integração: modo demonstração (sem chave de IA, usa o classificador por regras)."""

from src import app as modulo_app
from src.classificador_regras import ClassificadorRegras
from src.ia import TriagemIA


def _novos_servicos(monkeypatch, **variaveis):
    for nome, valor in variaveis.items():
        monkeypatch.setenv(nome, valor)
    modulo_app.estado.servicos = None
    return modulo_app.obter_servicos()


def test_sem_chave_de_ia_usa_o_classificador_por_regras(monkeypatch):
    try:
        servicos = _novos_servicos(monkeypatch)
        assert isinstance(servicos.ia, ClassificadorRegras)
    finally:
        modulo_app.estado.servicos = None


def test_com_chave_de_ia_usa_o_claude(monkeypatch):
    try:
        servicos = _novos_servicos(monkeypatch, ANTHROPIC_API_KEY="chave-de-teste")
        assert isinstance(servicos.ia, TriagemIA)
    finally:
        modulo_app.estado.servicos = None


def test_mensagem_no_modo_demonstracao_e_triada_na_hora(monkeypatch):
    from fastapi.testclient import TestClient

    try:
        servicos = _novos_servicos(monkeypatch)
        resposta = TestClient(modulo_app.app).post("/api/mensagens", json={
            "nome": "Maria Silva", "contato": "81999998888",
            "mensagem": "Meu filho está com febre de 38 desde ontem",
        })
        assert resposta.status_code == 201
        assert resposta.json()["status"] == "triado"
        caso = servicos.obter_caso(resposta.json()["protocolo"])
        assert (caso["prioridade"], caso["departamento"]) == ("amarelo", "Pediatria")
        assert caso["origem_triagem"] == "regras"
    finally:
        modulo_app.estado.servicos = None


def test_pagina_do_caso_mostra_que_foi_o_modo_demonstracao(monkeypatch):
    from fastapi.testclient import TestClient
    from tests.apoio import SENHA_FORTE

    try:
        _novos_servicos(monkeypatch, ADMIN_EMAIL="admin@clinica.com", ADMIN_SENHA=SENHA_FORTE)
        cliente = TestClient(modulo_app.app)
        cliente.post("/api/mensagens", json={"nome": "Maria Silva", "contato": "81999998888",
                                             "mensagem": "Tosse e coriza há quatro dias"})
        cliente.post("/login", data={"email": "admin@clinica.com", "senha": SENHA_FORTE})
        assert "modo demonstração" in cliente.get("/painel/casos/1").text
    finally:
        modulo_app.estado.servicos = None
