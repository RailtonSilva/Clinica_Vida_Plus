"""Testes do envio de e-mail (Resend) e do filtro do Sentry."""

import json

import httpx
import pytest

from src.monitoramento import iniciar_sentry, limpar_evento, registrar_erro
from src.notificacoes import URL_RESEND, enviar_email, montar_alerta_caso


@pytest.fixture
def resend_configurado(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("EMAIL_REMETENTE", "Clínica <avisos@clinica.com>")


def cliente_falso(status=200, erro=None, guardar=None):
    def manipulador(request):
        if guardar is not None:
            guardar.append(request)
        if erro:
            raise erro
        return httpx.Response(status, json={"id": "email_1"})

    return httpx.Client(transport=httpx.MockTransport(manipulador))


def test_alerta_nao_tem_dados_do_paciente():
    alerta = montar_alerta_caso(12, "laranja", "Pronto Atendimento")
    assert alerta["assunto"] == "[LARANJA] Novo caso no Pronto Atendimento - protocolo #12"
    assert "painel" in alerta["html"]


def test_envia_email_pelo_resend(resend_configurado):
    requisicoes = []
    assert enviar_email(["dra@clinica.com"], "Assunto", "<p>Oi</p>", cliente_falso(guardar=requisicoes)) is True
    req = requisicoes[0]
    assert str(req.url) == URL_RESEND
    assert req.headers["Authorization"] == "Bearer re_teste"
    assert json.loads(req.content)["to"] == ["dra@clinica.com"]


@pytest.mark.parametrize("status, esperado", [(200, True), (422, False), (500, False)])
def test_resultado_do_envio(resend_configurado, status, esperado):
    assert enviar_email(["a@b.com"], "x", "y", cliente_falso(status)) is esperado


def test_falha_de_rede_nao_derruba_o_sistema(resend_configurado):
    assert enviar_email(["a@b.com"], "x", "y", cliente_falso(erro=httpx.ConnectError("sem rede"))) is False


@pytest.mark.parametrize("para", [[], None])
def test_sem_destinatario_nao_envia(resend_configurado, para):
    assert enviar_email(para, "x", "y", cliente_falso()) is False


def test_sem_resend_configurado_nao_envia():
    assert enviar_email(["a@b.com"], "x", "y", cliente_falso()) is False


def test_sentry_remove_dados_sensiveis():
    evento = {
        "request": {"data": {"mensagem": "dor no peito"}, "cookies": {"sessao": "abc"},
                    "headers": {"Cookie": "sessao=abc", "User-Agent": "teste"}},
        "extra": {"nome": "Maria", "protocolo": 3},
    }
    limpo = limpar_evento(evento)
    assert "data" not in limpo["request"] and "cookies" not in limpo["request"]
    assert limpo["request"]["headers"]["Cookie"] == "[removido]"
    assert limpo["request"]["headers"]["User-Agent"] == "teste"
    assert limpo["extra"] == {"nome": "[removido]", "protocolo": 3}


def test_sentry_desligado_sem_dsn():
    assert iniciar_sentry() is False


def test_registrar_erro_nunca_quebra():
    registrar_erro(RuntimeError("teste"), "unitario")
