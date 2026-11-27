"""Integração: páginas HTML, login, aprovação pelo ADM e segurança."""

import pytest

from src.ia import TriagemIA
from tests.apoio import SENHA_FORTE, ClienteForaDoAr
from tests.integration.conftest import fazer_login

FORM_PACIENTE = {"nome": "Maria Silva", "contato": "81999998888", "mensagem": "Meu filho está com tosse há dias"}


# =====================================================
# Páginas públicas
# =====================================================

def test_pagina_inicial_tem_formulario(cliente):
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert 'action="/solicitar"' in resposta.text
    assert "192" in resposta.text


def test_paciente_envia_pelo_site_e_ve_protocolo(cliente):
    resposta = cliente.post("/solicitar", data=FORM_PACIENTE)
    assert resposta.status_code == 201
    assert "Protocolo <strong>#1</strong>" in resposta.text


def test_formulario_invalido_mostra_erro_e_mantem_dados(cliente):
    resposta = cliente.post("/solicitar", data={**FORM_PACIENTE, "mensagem": "oi"})
    assert resposta.status_code == 400
    assert "Mensagem deve ter pelo menos 10 caracteres" in resposta.text
    assert 'value="Maria Silva"' in resposta.text


def test_html_do_paciente_e_escapado_contra_xss(cliente, cliente_admin, servicos):
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    ataque = "<script>alert('x')</script> tenho febre"
    cliente.post("/solicitar", data={**FORM_PACIENTE, "mensagem": ataque})
    pagina = cliente_admin.get("/painel/casos/1").text
    assert "<script>alert" not in pagina
    assert "&lt;script&gt;" in pagina


def test_arquivo_css_e_servido(cliente):
    resposta = cliente.get("/static/style.css")
    assert resposta.status_code == 200
    assert "--primaria" in resposta.text


# =====================================================
# Login e permissões
# =====================================================

def test_painel_sem_login_redireciona_para_login(cliente):
    resposta = cliente.get("/painel", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/login"


def test_login_correto_cria_cookie_seguro(cliente):
    resposta = fazer_login(cliente, "pediatra@clinica.com")
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/painel"
    cookie = resposta.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_admin_vai_para_administracao(cliente):
    assert fazer_login(cliente, "admin@clinica.com").headers["location"] == "/admin"


@pytest.mark.parametrize("email, senha", [("pediatra@clinica.com", "Errada@12345"), ("ninguem@clinica.com", SENHA_FORTE)])
def test_login_errado_retorna_401(cliente, email, senha):
    resposta = fazer_login(cliente, email, senha)
    assert resposta.status_code == 401
    assert "E-mail ou senha incorretos" in resposta.text


def test_cookie_falsificado_nao_entra(cliente):
    cliente.cookies.set("sessao", "eyJ1aWQiOjF9.assinatura-falsa")
    assert cliente.get("/api/fila").status_code == 401


def test_logout_encerra_a_sessao(cliente_profissional):
    cliente_profissional.post("/logout")
    assert cliente_profissional.get("/api/fila").status_code == 401


def test_profissional_nao_entra_na_administracao(cliente_profissional):
    resposta = cliente_profissional.get("/admin")
    assert resposta.status_code == 403
    assert "Acesso restrito" in resposta.text


# =====================================================
# Cadastro e aprovação pelo ADM
# =====================================================

NOVO = {"nome": "Dra. Carla Cardio", "email": "carla@clinica.com", "senha": SENHA_FORTE, "departamento": "Cardiologia"}


def test_cadastro_fica_pendente_ate_o_admin_liberar(cliente, cliente_admin, servicos):
    # Arrange: pede acesso
    assert cliente.post("/cadastro", data=NOVO).status_code == 201

    # Assert: ainda não entra
    resposta = fazer_login(cliente, NOVO["email"])
    assert resposta.status_code == 401
    assert "aguardando aprovação" in resposta.text

    # Act: admin libera
    usuario_id = [u for u in servicos.listar_usuarios() if u["email"] == NOVO["email"]][0]["id"]
    cliente_admin.post(f"/admin/usuarios/{usuario_id}/aprovar", data={"papel": "profissional", "departamento": "Cardiologia"})

    # Assert: agora entra
    assert fazer_login(cliente, NOVO["email"]).status_code == 303


def test_cadastro_com_senha_fraca_mostra_erro(cliente):
    resposta = cliente.post("/cadastro", data={**NOVO, "senha": "123456"})
    assert resposta.status_code == 400
    assert "Senha deve ter pelo menos 10 caracteres" in resposta.text


def test_revogacao_tira_o_acesso_na_hora(cliente_admin, cliente_profissional, servicos):
    assert cliente_profissional.get("/api/fila").status_code == 200
    pediatra_id = [u for u in servicos.listar_usuarios() if u["email"] == "pediatra@clinica.com"][0]["id"]

    cliente_admin.post(f"/admin/usuarios/{pediatra_id}/revogar")

    assert cliente_profissional.get("/api/fila").status_code == 401   # mesmo cookie, sem acesso


def test_admin_nao_revoga_a_si_mesmo(cliente_admin):
    assert cliente_admin.post("/admin/usuarios/1/revogar").status_code == 400


def test_aprovar_usuario_inexistente_retorna_404(cliente_admin):
    resposta = cliente_admin.post("/admin/usuarios/999/aprovar", data={"papel": "profissional", "departamento": "Pediatria"})
    assert resposta.status_code == 404


def test_profissional_nao_aprova_ninguem(cliente_profissional):
    resposta = cliente_profissional.post("/admin/usuarios/1/aprovar", data={"papel": "admin", "departamento": ""})
    assert resposta.status_code == 403


# =====================================================
# Painel do profissional
# =====================================================

def test_painel_mostra_fila_e_lotacao(cliente, cliente_profissional):
    cliente.post("/solicitar", data=FORM_PACIENTE)
    pagina = cliente_profissional.get("/painel").text
    assert "Fila · Pediatria" in pagina
    assert "Pouco urgente" in pagina
    assert "Pronto Atendimento" in pagina


def test_painel_avisa_casos_sem_triagem(cliente, cliente_admin, servicos):
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    cliente.post("/solicitar", data=FORM_PACIENTE)
    assert "aguardando triagem manual" in cliente_admin.get("/painel").text


def test_triagem_manual_e_atendimento_pelo_painel(cliente, cliente_profissional, servicos):
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    cliente.post("/solicitar", data=FORM_PACIENTE)

    cliente_profissional.post("/painel/casos/1/triagem",
                              data={"categoria": "pediatria", "prioridade": "amarelo", "motivo": "Tosse persistente"})
    cliente_profissional.post("/painel/casos/1/status", data={"status": "em_atendimento"})

    caso = servicos.obter_caso(1)
    assert (caso["prioridade"], caso["status"]) == ("amarelo", "em_atendimento")


def test_status_invalido_pelo_painel_retorna_400(cliente, cliente_profissional):
    cliente.post("/solicitar", data=FORM_PACIENTE)
    assert cliente_profissional.post("/painel/casos/1/status", data={"status": "apagado"}).status_code == 400


def test_caso_inexistente_no_painel_retorna_404(cliente_admin):
    assert cliente_admin.get("/painel/casos/999").status_code == 404


def test_admin_filtra_painel_por_departamento(cliente, cliente_admin):
    cliente.post("/solicitar", data=FORM_PACIENTE)
    assert "Nenhum caso na fila" in cliente_admin.get("/painel?departamento=Cardiologia").text


# =====================================================
# Administração
# =====================================================

def test_pagina_admin_lista_usuarios(cliente_admin):
    pagina = cliente_admin.get("/admin").text
    assert "pediatra@clinica.com" in pagina and "Lotação do Pronto Atendimento" in pagina


def test_admin_atualiza_lotacao_pelo_formulario(cliente_admin, servicos):
    cliente_admin.post("/admin/lotacao", data={"ocupados": 40, "capacidade": 50})
    assert servicos.obter_lotacao()["nivel"] == "alta"


def test_admin_reprocessa_pendentes(cliente, cliente_admin, servicos):
    from tests.apoio import ClienteFixo

    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    cliente.post("/solicitar", data=FORM_PACIENTE)
    servicos.ia = TriagemIA(cliente=ClienteFixo())
    cliente_admin.post("/admin/reprocessar")
    assert servicos.listar_pendentes() == []


# =====================================================
# Cabeçalhos de segurança
# =====================================================

@pytest.mark.parametrize(
    "cabecalho, valor",
    [
        ("x-content-type-options", "nosniff"),
        ("x-frame-options", "DENY"),
        ("referrer-policy", "no-referrer"),
        ("cache-control", "no-store"),
    ],
)
def test_cabecalhos_de_seguranca(cliente, cabecalho, valor):
    assert cliente.get("/").headers[cabecalho] == valor


def test_politica_de_conteudo_bloqueia_scripts_externos(cliente):
    assert "default-src 'self'" in cliente.get("/").headers["content-security-policy"]


def test_hsts_so_em_producao(cliente, monkeypatch):
    assert "strict-transport-security" not in cliente.get("/").headers
    monkeypatch.setenv("AMBIENTE", "producao")
    assert "max-age" in cliente.get("/health").headers["strict-transport-security"]


# =====================================================
# Inicialização com variáveis de ambiente
# =====================================================

def test_inicializacao_cria_admin_pelas_variaveis(monkeypatch):
    from src import app as modulo_app

    monkeypatch.setenv("ADMIN_EMAIL", "chefe@clinica.com")
    monkeypatch.setenv("ADMIN_SENHA", SENHA_FORTE)
    modulo_app.estado.servicos = None
    try:
        servicos = modulo_app.obter_servicos()
        assert servicos.autenticar("chefe@clinica.com", SENHA_FORTE)["papel"] == "admin"
    finally:
        modulo_app.estado.servicos = None


def test_producao_sem_chave_nao_inicia(monkeypatch):
    from src import app as modulo_app

    monkeypatch.setenv("AMBIENTE", "producao")
    monkeypatch.delenv("SEGREDO_SESSAO")
    modulo_app.estado.servicos = None
    with pytest.raises(RuntimeError, match="obrigatória em produção"):
        modulo_app.obter_servicos()
    modulo_app.estado.servicos = None


def test_desenvolvimento_sem_chave_usa_chave_temporaria(monkeypatch):
    from src import app as modulo_app

    monkeypatch.delenv("CHAVE_CRIPTOGRAFIA")
    modulo_app.estado.servicos = None
    try:
        assert modulo_app.obter_servicos() is not None
    finally:
        modulo_app.estado.servicos = None


@pytest.mark.parametrize(
    "valor, esperado",
    [
        ("2026-11-27T13:05:00+00:00", "27/11/2026 10:05"),   # UTC -> Brasília
        ("2026-11-27T02:00:00+00:00", "26/11/2026 23:00"),   # vira o dia
        ("2026-11-27T13:05:00", "27/11/2026 10:05"),         # sem fuso: considera UTC
        ("data-invalida", "data-invalida"),
    ],
)
def test_data_no_formato_brasileiro(valor, esperado):
    from src.app import data_br

    assert data_br(valor) == esperado


def test_pagina_do_caso_mostra_origem_da_triagem(cliente, cliente_admin):
    cliente.post("/solicitar", data=FORM_PACIENTE)
    assert "IA" in cliente_admin.get("/painel/casos/1").text
