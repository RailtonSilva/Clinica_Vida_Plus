"""
TESTES DE INTEGRAÇÃO / API - Agendamentos
Versão 2: as rotas agora exigem login (fixture cliente_profissional).
"""

import pytest

AGENDAMENTO_VALIDO = {
    "paciente": "Maria Silva",
    "idade": 65,
    "especialidade": "cardiologia",
    "horario": "09:00",
    "tem_convenio": False,
}


@pytest.fixture
def criar_agendamento(cliente_profissional):
    """Atalho: cria um agendamento (dá para trocar campos)."""
    def _criar(**alteracoes):
        dados = {**AGENDAMENTO_VALIDO, **alteracoes}
        return cliente_profissional.post("/agendamentos", json=dados)
    return _criar


# GET /health

def test_health_retorna_ok(cliente):
    resposta = cliente.get("/health")

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


# Sem login

@pytest.mark.parametrize(
    "metodo, rota",
    [
        ("get", "/agendamentos"),
        ("get", "/agendamentos/1"),
        ("post", "/agendamentos"),
        ("delete", "/agendamentos/1?horas_antecedencia=48"),
    ],
)
def test_agendamentos_sem_login_retorna_401(cliente, metodo, rota):
    kwargs = {"json": AGENDAMENTO_VALIDO} if metodo == "post" else {}
    resposta = getattr(cliente, metodo)(rota, **kwargs)
    assert resposta.status_code == 401


# POST /agendamentos

def test_criar_agendamento_idoso_sem_convenio(criar_agendamento):
    # Act
    resposta = criar_agendamento()
    dados = resposta.json()

    # Assert
    assert resposta.status_code == 201
    assert dados["id"] == 1
    assert dados["paciente"] == "Maria Silva"
    assert dados["valor_base"] == 250.0    # cardiologia
    assert dados["valor_final"] == 200.0   # idoso: 20% de desconto


def test_criar_agendamento_crianca_com_convenio(criar_agendamento):
    resposta = criar_agendamento(
        paciente="Pedro", idade=8, especialidade="pediatria", tem_convenio=True
    )
    dados = resposta.json()

    assert resposta.status_code == 201
    assert dados["valor_base"] == 90.0     # 180 com 50% de convênio
    assert dados["valor_final"] == 81.0    # criança: mais 10% de desconto


def test_nome_do_paciente_fica_criptografado_no_banco(criar_agendamento, servicos):
    criar_agendamento()
    assert "Maria" not in str(servicos.repo.obter("agendamentos", 1))


def test_criar_agendamento_horario_fora_do_expediente(criar_agendamento):
    resposta = criar_agendamento(horario="19:00")

    assert resposta.status_code == 400
    assert "fora do funcionamento" in resposta.json()["detail"]


def test_criar_agendamento_especialidade_invalida(criar_agendamento):
    resposta = criar_agendamento(especialidade="ortopedia")

    assert resposta.status_code == 400
    assert resposta.json()["detail"] == "Especialidade não atendida pela clínica"


def test_criar_agendamento_nome_curto(criar_agendamento):
    resposta = criar_agendamento(paciente="Jo")

    assert resposta.status_code == 400
    assert resposta.json()["detail"] == "Nome deve ter pelo menos 3 caracteres"


def test_criar_agendamento_horario_ja_ocupado(criar_agendamento):
    # Arrange: o primeiro agendamento ocupa o horário
    criar_agendamento()

    # Act: tenta marcar outro no mesmo horário e especialidade
    resposta = criar_agendamento(paciente="José Santos")

    # Assert
    assert resposta.status_code == 400
    assert resposta.json()["detail"] == "Horário já ocupado"


def test_criar_agendamento_com_tipo_errado_retorna_422(criar_agendamento):
    resposta = criar_agendamento(idade="sessenta")
    assert resposta.status_code == 422


# GET /agendamentos

def test_listar_sem_agendamentos_retorna_lista_vazia(cliente_profissional):
    resposta = cliente_profissional.get("/agendamentos")

    assert resposta.status_code == 200
    assert resposta.json() == []


def test_listar_mostra_agendamentos_criados(cliente_profissional, criar_agendamento):
    # Arrange
    criar_agendamento()
    criar_agendamento(paciente="Pedro", idade=8, especialidade="pediatria")

    # Act
    resposta = cliente_profissional.get("/agendamentos")
    lista = resposta.json()

    # Assert
    assert resposta.status_code == 200
    assert len(lista) == 2
    assert lista[0]["paciente"] == "Maria Silva"
    assert lista[1]["paciente"] == "Pedro"


# GET /agendamentos/{id}

def test_buscar_agendamento_existente(cliente_profissional, criar_agendamento):
    criado = criar_agendamento().json()

    resposta = cliente_profissional.get(f"/agendamentos/{criado['id']}")

    assert resposta.status_code == 200
    assert resposta.json() == criado


def test_buscar_agendamento_inexistente_retorna_404(cliente_profissional):
    resposta = cliente_profissional.get("/agendamentos/999")

    assert resposta.status_code == 404
    assert resposta.json()["detail"] == "Agendamento não encontrado"


# DELETE /agendamentos/{id}

def test_cancelar_com_antecedencia_sem_multa(cliente_profissional, criar_agendamento):
    criado = criar_agendamento().json()

    resposta = cliente_profissional.delete(f"/agendamentos/{criado['id']}?horas_antecedencia=48")

    assert resposta.status_code == 200
    assert resposta.json()["multa"] == 0.0

    # Depois de cancelar, o agendamento não existe mais
    assert cliente_profissional.get(f"/agendamentos/{criado['id']}").status_code == 404


def test_cancelar_em_cima_da_hora_cobra_multa(cliente_profissional, criar_agendamento):
    criado = criar_agendamento().json()   # valor_final = 200

    resposta = cliente_profissional.delete(f"/agendamentos/{criado['id']}?horas_antecedencia=2")

    assert resposta.status_code == 200
    assert resposta.json()["multa"] == 100.0   # 50% de 200


def test_cancelar_agendamento_inexistente_retorna_404(cliente_profissional):
    resposta = cliente_profissional.delete("/agendamentos/999?horas_antecedencia=48")

    assert resposta.status_code == 404


def test_cancelar_com_antecedencia_negativa_retorna_400(cliente_profissional, criar_agendamento):
    criado = criar_agendamento().json()

    resposta = cliente_profissional.delete(f"/agendamentos/{criado['id']}?horas_antecedencia=-5")

    assert resposta.status_code == 400
    assert resposta.json()["detail"] == "Antecedência não pode ser negativa"


def test_cancelar_sem_informar_antecedencia_retorna_422(cliente_profissional, criar_agendamento):
    criado = criar_agendamento().json()
    assert cliente_profissional.delete(f"/agendamentos/{criado['id']}").status_code == 422
