"""Integração: mensagens dos pacientes, fila e triagem manual (API JSON)."""

import pytest

from src.ia import TriagemIA
from tests.apoio import ClienteFixo, ClienteForaDoAr

MENSAGEM = {"nome": "Maria Silva", "contato": "81999998888", "mensagem": "Meu filho está com tosse há dois dias"}


# POST /api/mensagens (público)

def test_paciente_envia_mensagem_sem_login(cliente):
    resposta = cliente.post("/api/mensagens", json=MENSAGEM)
    dados = resposta.json()

    assert resposta.status_code == 201
    assert dados == {
        "protocolo": 1, "status": "triado",
        "encaminhamento": "pronto_atendimento", "resposta": "Recebemos sua mensagem.",
    }


def test_resposta_ao_paciente_nao_mostra_classificacao_interna(cliente):
    dados = cliente.post("/api/mensagens", json=MENSAGEM).json()
    assert "prioridade" not in dados and "motivo" not in dados


@pytest.mark.parametrize(
    "campo, valor, detalhe",
    [
        ("nome", "Jo", "Nome deve ter pelo menos 3 caracteres"),
        ("contato", "123", "Informe um telefone ou e-mail para contato"),
        ("mensagem", "oi", "Mensagem deve ter pelo menos 10 caracteres"),
    ],
)
def test_mensagem_invalida_retorna_400(cliente, campo, valor, detalhe):
    resposta = cliente.post("/api/mensagens", json={**MENSAGEM, campo: valor})
    assert resposta.status_code == 400
    assert resposta.json()["detail"] == detalhe


def test_mensagem_sem_campo_obrigatorio_retorna_422(cliente):
    assert cliente.post("/api/mensagens", json={"nome": "Maria Silva"}).status_code == 422


def test_ia_fora_do_ar_mensagem_e_guardada(cliente, servicos):
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    resposta = cliente.post("/api/mensagens", json=MENSAGEM)
    assert resposta.status_code == 201
    assert resposta.json()["status"] == "aguardando_triagem_manual"
    assert servicos.obter_caso(1)["mensagem"] == MENSAGEM["mensagem"]


# GET /api/fila

def test_fila_exige_login(cliente):
    assert cliente.get("/api/fila").status_code == 401


def test_profissional_ve_so_o_seu_departamento(cliente, cliente_profissional, servicos):
    cliente.post("/api/mensagens", json=MENSAGEM)                                 # pediatria
    servicos.ia = TriagemIA(cliente=ClienteFixo("cardiologia", "amarelo", "Palpitação"))
    cliente.post("/api/mensagens", json={**MENSAGEM, "mensagem": "Coração acelerado à noite"})

    fila = cliente_profissional.get("/api/fila?departamento=Cardiologia").json()  # tenta burlar o filtro

    assert [c["departamento"] for c in fila] == ["Pediatria"]


def test_admin_ve_todos_ordenados_por_prioridade(cliente, cliente_admin, servicos):
    cliente.post("/api/mensagens", json=MENSAGEM)                                 # verde
    servicos.ia = TriagemIA(cliente=ClienteFixo("emergencia", "vermelho", "Inconsciente"))
    cliente.post("/api/mensagens", json={**MENSAGEM, "mensagem": "Meu pai está inconsciente"})

    fila = cliente_admin.get("/api/fila").json()

    assert [c["prioridade"] for c in fila] == ["vermelho", "verde"]
    assert fila[0]["posicao"] == 1 and fila[0]["espera_estimada_min"] == 0


# GET /api/casos/{id}

def test_profissional_abre_caso_do_seu_departamento(cliente, cliente_profissional):
    cliente.post("/api/mensagens", json=MENSAGEM)
    caso = cliente_profissional.get("/api/casos/1").json()
    assert caso["nome"] == "Maria Silva"
    assert caso["mensagem"] == MENSAGEM["mensagem"]


def test_profissional_nao_abre_caso_de_outro_departamento(cliente, cliente_profissional, servicos):
    servicos.ia = TriagemIA(cliente=ClienteFixo("cardiologia", "amarelo", "Palpitação"))
    cliente.post("/api/mensagens", json=MENSAGEM)
    assert cliente_profissional.get("/api/casos/1").status_code == 403


def test_caso_inexistente_retorna_404(cliente_admin):
    assert cliente_admin.get("/api/casos/999").status_code == 404


# PUT /api/casos/{id}/triagem

def test_triagem_manual_pela_api(cliente, cliente_profissional, servicos):
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    cliente.post("/api/mensagens", json=MENSAGEM)

    resposta = cliente_profissional.put(
        "/api/casos/1/triagem", json={"categoria": "pediatria", "prioridade": "amarelo", "motivo": "Tosse persistente"}
    )

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "triado"
    assert resposta.json()["origem_triagem"] == "manual"


def test_triagem_manual_invalida_retorna_400(cliente, cliente_profissional):
    cliente.post("/api/mensagens", json=MENSAGEM)
    resposta = cliente_profissional.put(
        "/api/casos/1/triagem", json={"categoria": "pediatria", "prioridade": "roxo", "motivo": "Tosse"}
    )
    assert resposta.status_code == 400


# /api/lotacao

def test_admin_atualiza_lotacao(cliente_admin):
    resposta = cliente_admin.put("/api/lotacao", json={"ocupados": 46, "capacidade": 50})
    assert resposta.status_code == 200
    assert resposta.json()["nivel"] == "superlotado"
    assert cliente_admin.get("/api/lotacao").json()["percentual"] == 92.0


def test_profissional_nao_altera_lotacao(cliente_profissional):
    resposta = cliente_profissional.put("/api/lotacao", json={"ocupados": 1, "capacidade": 50})
    assert resposta.status_code == 403


def test_lotacao_invalida_retorna_400(cliente_admin):
    assert cliente_admin.put("/api/lotacao", json={"ocupados": 1, "capacidade": 0}).status_code == 400


def test_superlotacao_manda_caso_leve_para_agendamento(cliente, cliente_admin):
    cliente_admin.put("/api/lotacao", json={"ocupados": 50, "capacidade": 50})
    dados = cliente.post("/api/mensagens", json=MENSAGEM).json()
    assert dados["encaminhamento"] == "agendamento_eletivo"


# /api/usuarios

def test_so_admin_lista_usuarios(cliente_admin, cliente_profissional):
    assert cliente_profissional.get("/api/usuarios").status_code == 403
    usuarios = cliente_admin.get("/api/usuarios").json()
    assert {u["email"] for u in usuarios} == {"admin@clinica.com", "pediatra@clinica.com"}
    assert all("senha_hash" not in u for u in usuarios)


# Erro no banco (Supabase fora do ar)

def test_banco_fora_do_ar_retorna_503(cliente, servicos, monkeypatch):
    from src.repositorio import ErroBanco

    def falhar(*args, **kwargs):
        raise ErroBanco("Sem conexão com o banco")

    monkeypatch.setattr(servicos.repo, "inserir", falhar)
    resposta = cliente.post("/api/mensagens", json=MENSAGEM)
    assert resposta.status_code == 503
    assert "192" in resposta.json()["detail"]


def test_erro_do_banco_aparece_no_log_com_o_codigo(cliente, servicos, monkeypatch, caplog):
    from src.repositorio import ErroBanco

    def falhar(*args, **kwargs):
        raise ErroBanco("Erro do banco: HTTP 403 (permission denied for table casos)")

    monkeypatch.setattr(servicos.repo, "inserir", falhar)
    with caplog.at_level("ERROR"):
        cliente.post("/api/mensagens", json=MENSAGEM)
    assert "HTTP 403" in caplog.text and "permission denied" in caplog.text
    assert MENSAGEM["nome"] not in caplog.text and MENSAGEM["mensagem"] not in caplog.text
