"""Testes unitários dos serviços (regras + IA + criptografia + banco em memória)."""

from datetime import datetime, timedelta, timezone

import pytest

from src.repositorio import RepositorioMemoria
from src.servicos import (
    MAX_TENTATIVAS_LOGIN,
    ErroAutenticacao,
    NaoEncontrado,
    Servicos,
    validar_contato,
    validar_email,
)
from tests.apoio import CHAVE_INDICE_TESTE, CHAVE_TESTE, SENHA_FORTE, ClienteFixo, ClienteForaDoAr
from src.ia import TriagemIA


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.agora

    def avancar(self, minutos):
        self.agora += timedelta(minutes=minutos)


def criar_servicos(cliente=None, relogio=None):
    return Servicos(
        RepositorioMemoria(), CHAVE_TESTE, CHAVE_INDICE_TESTE,
        ia=TriagemIA(cliente=cliente or ClienteFixo()), relogio=relogio,
    )


# =====================================================
# Validações simples
# =====================================================

@pytest.mark.parametrize("email", ["ana@clinica.com", " ANA@Clinica.com.br "])
def test_email_valido(email):
    assert validar_email(email) == email.strip().lower()


@pytest.mark.parametrize("email", ["", "ana", "ana@", "@clinica.com", "ana @x.com", "a@b.c"])
def test_email_invalido(email):
    with pytest.raises(ValueError):
        validar_email(email)


@pytest.mark.parametrize("contato, valido", [("81999998888", True), ("1234567", False), ("", False)])
def test_contato(contato, valido):
    if valido:
        assert validar_contato(contato) == contato
    else:
        with pytest.raises(ValueError):
            validar_contato(contato)


# =====================================================
# receber_mensagem
# =====================================================

def test_mensagem_triada_pela_ia_e_guardada_criptografada():
    # Arrange
    servicos = criar_servicos(ClienteFixo("dermatologia", "verde", "Mancha na pele"))
    # Act
    resultado = servicos.receber_mensagem("Maria Silva", "81999998888", "Tenho uma mancha na pele")
    # Assert: resposta ao paciente
    assert resultado["protocolo"] == 1
    assert resultado["status"] == "triado"
    assert resultado["encaminhamento"] == "pronto_atendimento"
    # Assert: o banco não tem nenhum dado aberto
    registro = servicos.repo.obter("casos", 1)
    texto_do_banco = str(registro)
    assert "Maria" not in texto_do_banco and "mancha" not in texto_do_banco.lower()
    # Assert: o profissional consegue ler
    caso = servicos.obter_caso(1)
    assert caso["nome"] == "Maria Silva"
    assert caso["mensagem"] == "Tenho uma mancha na pele"
    assert caso["departamento"] == "Dermatologia"


def test_ia_recebe_so_a_mensagem_sem_nome_nem_contato():
    cliente = ClienteFixo()
    servicos = criar_servicos(cliente)
    servicos.receber_mensagem("Maria Silva", "81999998888", "Tosse seca há três dias")
    enviado = str(cliente.chamadas[0])
    assert "Maria" not in enviado and "81999998888" not in enviado


def test_ia_fora_do_ar_guarda_o_caso_para_triagem_manual():
    servicos = criar_servicos(ClienteForaDoAr())
    resultado = servicos.receber_mensagem("João Santos", "81988887777", "Dor nas costas há uma semana")
    assert resultado["status"] == "aguardando_triagem_manual"
    assert "guardada" in resultado["resposta"]
    caso = servicos.obter_caso(resultado["protocolo"])
    assert caso["mensagem"] == "Dor nas costas há uma semana"
    assert caso["prioridade"] is None


def test_ia_fora_do_ar_com_sinal_de_alarme_ainda_prioriza():
    servicos = criar_servicos(ClienteForaDoAr())
    resultado = servicos.receber_mensagem("João Santos", "81988887777", "Estou com dor no peito forte")
    caso = servicos.obter_caso(resultado["protocolo"])
    assert caso["prioridade"] == "laranja"
    assert caso["origem_triagem"] == "regra_seguranca"
    assert "192" in resultado["resposta"]


def test_ia_classifica_errado_e_regra_corrige():
    servicos = criar_servicos(ClienteFixo("clinico_geral", "azul", "Rotina"))
    resultado = servicos.receber_mensagem("Ana Lima", "81977776666", "Meu filho está tendo convulsão")
    caso = servicos.obter_caso(resultado["protocolo"])
    assert caso["prioridade"] == "vermelho"
    assert caso["elevada_por_regra"] is True
    assert "192" in resultado["resposta"]


@pytest.mark.parametrize(
    "ocupados, prioridade, encaminhamento",
    [(48, "verde", "agendamento_eletivo"), (48, "amarelo", "pronto_atendimento"), (10, "verde", "pronto_atendimento")],
)
def test_superlotacao_muda_encaminhamento(ocupados, prioridade, encaminhamento):
    servicos = criar_servicos(ClienteFixo("clinico_geral", prioridade, "Teste"))
    servicos.atualizar_lotacao(ocupados, 50)
    resultado = servicos.receber_mensagem("Ana Lima", "81977776666", "Tosse e coriza há dias")
    assert resultado["encaminhamento"] == encaminhamento
    assert ("alta demanda" in resultado["resposta"]) is (encaminhamento == "agendamento_eletivo")


@pytest.mark.parametrize(
    "nome, contato, mensagem",
    [("Jo", "81999998888", "Tosse há dias"), ("Maria", "123", "Tosse há dias"), ("Maria", "81999998888", "curta")],
)
def test_dados_invalidos_nao_sao_guardados(nome, contato, mensagem):
    servicos = criar_servicos()
    with pytest.raises(ValueError):
        servicos.receber_mensagem(nome, contato, mensagem)
    assert servicos.repo.listar("casos") == []


# =====================================================
# Fila, triagem manual e reprocessamento
# =====================================================

def test_fila_por_departamento_inclui_pendentes():
    servicos = criar_servicos(ClienteFixo("pediatria", "verde", "Tosse"))
    servicos.receber_mensagem("Ana Lima", "81977776666", "Meu filho tem tosse")
    servicos.ia = TriagemIA(cliente=ClienteFixo("cardiologia", "amarelo", "Palpitação"))
    servicos.receber_mensagem("José Lima", "81977776665", "Coração acelerado")
    servicos.ia = TriagemIA(cliente=ClienteForaDoAr())
    servicos.receber_mensagem("Rui Lima", "81977776664", "Dor nas costas faz tempo")

    fila = servicos.listar_fila("Pediatria")
    assert [c["nome"] for c in fila] == ["Rui Lima", "Ana Lima"]   # pendente vem antes do verde
    assert fila[0]["espera_estimada_min"] is None


def test_triagem_manual_classifica_caso_pendente():
    servicos = criar_servicos(ClienteForaDoAr())
    protocolo = servicos.receber_mensagem("Rui Lima", "81977776664", "Dor nas costas faz tempo")["protocolo"]
    caso = servicos.triagem_manual(protocolo, "clinico_geral", "verde", "Lombalgia", profissional_id=3)
    assert caso["status"] == "triado"
    assert caso["origem_triagem"] == "manual"
    assert caso["triado_por"] == 3
    assert caso["motivo"] == "Lombalgia"


def test_triagem_manual_invalida_ou_inexistente():
    servicos = criar_servicos(ClienteForaDoAr())
    protocolo = servicos.receber_mensagem("Rui Lima", "81977776664", "Dor nas costas faz tempo")["protocolo"]
    with pytest.raises(ValueError):
        servicos.triagem_manual(protocolo, "clinico_geral", "roxo", "Lombalgia", 1)
    with pytest.raises(NaoEncontrado):
        servicos.triagem_manual(999, "clinico_geral", "verde", "Lombalgia", 1)


def test_nao_atende_caso_sem_triagem():
    servicos = criar_servicos(ClienteForaDoAr())
    protocolo = servicos.receber_mensagem("Rui Lima", "81977776664", "Dor nas costas faz tempo")["protocolo"]
    with pytest.raises(ValueError, match="triagem manual"):
        servicos.alterar_status(protocolo, "em_atendimento")


def test_fluxo_de_status_e_saida_da_fila():
    servicos = criar_servicos()
    protocolo = servicos.receber_mensagem("Rui Lima", "81977776664", "Tosse há três dias")["protocolo"]
    assert servicos.alterar_status(protocolo, "em_atendimento")["status"] == "em_atendimento"
    servicos.alterar_status(protocolo, "concluido")
    assert servicos.listar_fila() == []
    with pytest.raises(ValueError):
        servicos.alterar_status(protocolo, "cancelado")


def test_reprocessar_quando_a_ia_volta():
    servicos = criar_servicos(ClienteForaDoAr())
    servicos.receber_mensagem("Rui Lima", "81977776664", "Tosse há três dias")
    servicos.receber_mensagem("Ana Lima", "81977776663", "Pinta antiga nas costas")
    assert servicos.reprocessar_pendentes() == {"reprocessados": 0, "continuam_pendentes": 2}

    servicos.ia = TriagemIA(cliente=ClienteFixo())       # a IA voltou
    assert servicos.reprocessar_pendentes() == {"reprocessados": 2, "continuam_pendentes": 0}
    assert servicos.listar_pendentes() == []


def test_lotacao_invalida_nao_e_salva():
    servicos = criar_servicos()
    with pytest.raises(ValueError):
        servicos.atualizar_lotacao(10, 0)
    assert servicos.obter_lotacao()["capacidade"] == 50


# =====================================================
# Usuários e login
# =====================================================

def test_cadastro_fica_aguardando_aprovacao():
    servicos = criar_servicos()
    usuario = servicos.solicitar_cadastro("Dra. Ana", "ana@clinica.com", SENHA_FORTE, "Pediatria")
    assert usuario["aprovado"] is False
    with pytest.raises(ErroAutenticacao, match="aguardando aprovação"):
        servicos.autenticar("ana@clinica.com", SENHA_FORTE)


def test_email_e_nome_ficam_criptografados_no_banco():
    servicos = criar_servicos()
    servicos.solicitar_cadastro("Dra. Ana", "ana@clinica.com", SENHA_FORTE, "Pediatria")
    registro = str(servicos.repo.obter("usuarios", 1))
    assert "ana@clinica.com" not in registro and "Dra. Ana" not in registro and SENHA_FORTE not in registro


@pytest.mark.parametrize(
    "nome, email, senha, departamento",
    [
        ("Dra. Ana", "ana@clinica.com", "fraca", "Pediatria"),
        ("Dra. Ana", "email-invalido", SENHA_FORTE, "Pediatria"),
        ("Dra. Ana", "ana@clinica.com", SENHA_FORTE, "Ortopedia"),
        ("A", "ana@clinica.com", SENHA_FORTE, "Pediatria"),
    ],
)
def test_cadastro_invalido(nome, email, senha, departamento):
    with pytest.raises(ValueError):
        criar_servicos().solicitar_cadastro(nome, email, senha, departamento)


def test_email_duplicado_e_recusado_mesmo_com_maiusculas():
    servicos = criar_servicos()
    servicos.solicitar_cadastro("Dra. Ana", "ana@clinica.com", SENHA_FORTE, "Pediatria")
    with pytest.raises(ValueError, match="Já existe"):
        servicos.solicitar_cadastro("Outra Ana", "ANA@clinica.com", SENHA_FORTE, "Pediatria")


def test_login_depois_da_aprovacao_do_admin():
    servicos = criar_servicos()
    usuario = servicos.solicitar_cadastro("Dra. Ana", "ana@clinica.com", SENHA_FORTE, "Pediatria")
    servicos.aprovar_usuario(usuario["id"], "profissional", "Pediatria")
    assert servicos.autenticar("ANA@clinica.com", SENHA_FORTE)["nome"] == "Dra. Ana"


@pytest.mark.parametrize("email, senha", [("ana@clinica.com", "Errada@12345"), ("nao@existe.com", SENHA_FORTE), ("x", "y")])
def test_login_com_dados_errados_tem_mensagem_generica(email, senha):
    servicos = criar_servicos()
    servicos.garantir_admin("Ana Admin", "ana@clinica.com", SENHA_FORTE)
    with pytest.raises(ErroAutenticacao, match="E-mail ou senha incorretos"):
        servicos.autenticar(email, senha)


def test_conta_bloqueia_apos_5_erros_e_libera_depois_de_15_minutos():
    relogio = Relogio()
    servicos = criar_servicos(relogio=relogio)
    servicos.garantir_admin("Ana Admin", "ana@clinica.com", SENHA_FORTE)

    for _ in range(MAX_TENTATIVAS_LOGIN):
        with pytest.raises(ErroAutenticacao):
            servicos.autenticar("ana@clinica.com", "Errada@12345")

    # Bloqueada: nem a senha certa entra
    with pytest.raises(ErroAutenticacao, match="bloqueada"):
        servicos.autenticar("ana@clinica.com", SENHA_FORTE)

    relogio.avancar(14)
    with pytest.raises(ErroAutenticacao, match="bloqueada"):
        servicos.autenticar("ana@clinica.com", SENHA_FORTE)

    relogio.avancar(2)   # passou dos 15 minutos
    assert servicos.autenticar("ana@clinica.com", SENHA_FORTE)["papel"] == "admin"


def test_acesso_revogado_nao_entra():
    servicos = criar_servicos()
    admin = servicos.garantir_admin("Ana Admin", "admin@clinica.com", SENHA_FORTE)
    usuario = servicos.solicitar_cadastro("Dr. Rui", "rui@clinica.com", SENHA_FORTE, "Cardiologia")
    servicos.aprovar_usuario(usuario["id"], "profissional", "Cardiologia")
    servicos.revogar_usuario(usuario["id"], admin["id"])
    with pytest.raises(ErroAutenticacao, match="revogado"):
        servicos.autenticar("rui@clinica.com", SENHA_FORTE)


def test_admin_nao_revoga_a_si_mesmo_e_admin_unico():
    servicos = criar_servicos()
    admin = servicos.garantir_admin("Ana Admin", "admin@clinica.com", SENHA_FORTE)
    assert servicos.garantir_admin("Outro", "outro@clinica.com", SENHA_FORTE) is None
    with pytest.raises(ValueError):
        servicos.revogar_usuario(admin["id"], admin["id"])


@pytest.mark.parametrize("papel, departamento", [("chefe", "Pediatria"), ("profissional", "Ortopedia")])
def test_aprovacao_invalida(papel, departamento):
    servicos = criar_servicos()
    usuario = servicos.solicitar_cadastro("Dr. Rui", "rui@clinica.com", SENHA_FORTE, "Cardiologia")
    with pytest.raises(ValueError):
        servicos.aprovar_usuario(usuario["id"], papel, departamento)


def test_aprovar_ou_revogar_usuario_inexistente():
    servicos = criar_servicos()
    with pytest.raises(NaoEncontrado):
        servicos.aprovar_usuario(99, "profissional", "Pediatria")
    with pytest.raises(NaoEncontrado):
        servicos.revogar_usuario(99, 1)


def test_aviso_por_email_em_caso_grave(monkeypatch):
    enviados = []
    monkeypatch.setattr("src.servicos.enviar_email", lambda para, assunto, html: enviados.append((para, assunto, html)))
    servicos = criar_servicos(ClienteFixo("emergencia", "vermelho", "Inconsciente"))
    usuario = servicos.solicitar_cadastro("Dr. Rui", "rui@clinica.com", SENHA_FORTE, "Pronto Atendimento")
    servicos.aprovar_usuario(usuario["id"], "profissional", "Pronto Atendimento")
    enviados.clear()

    servicos.receber_mensagem("Ana Lima", "81977776666", "Meu pai está inconsciente")

    para, assunto, html = enviados[0]
    assert para == ["rui@clinica.com"]
    assert "VERMELHO" in assunto
    assert "Ana" not in html and "inconsciente" not in html.lower()   # sem dados do paciente


def test_falha_no_email_nao_impede_registro(monkeypatch):
    def quebrar(*args):
        raise RuntimeError("Resend fora do ar")

    monkeypatch.setattr("src.servicos.enviar_email", quebrar)
    servicos = criar_servicos(ClienteFixo("emergencia", "vermelho", "Inconsciente"))
    resultado = servicos.receber_mensagem("Ana Lima", "81977776666", "Meu pai está inconsciente")
    assert servicos.obter_caso(resultado["protocolo"])["prioridade"] == "vermelho"


def test_espera_e_calculada_por_departamento_e_avisa_atraso():
    # Arrange: 3 casos laranja no Pronto Atendimento e 1 verde na Pediatria
    servicos = criar_servicos(ClienteFixo("emergencia", "laranja", "Dor no peito"))
    for i in range(3):
        servicos.receber_mensagem(f"Paciente {i}", "81977776666", "Estou com dor forte agora")
    servicos.ia = TriagemIA(cliente=ClienteFixo("pediatria", "verde", "Tosse"))
    servicos.receber_mensagem("Ana Lima", "81977776666", "Meu filho tem tosse leve")

    # Act
    fila = servicos.listar_fila()

    # Assert: o verde da Pediatria é o 1º do seu departamento (espera 0)
    pediatria = [c for c in fila if c["departamento"] == "Pediatria"][0]
    assert (pediatria["posicao"], pediatria["posicao_departamento"], pediatria["espera_estimada_min"]) == (4, 1, 0)
    # Assert: o 3º laranja espera 30 min, acima do tempo-alvo de 10 min
    terceiro = fila[2]
    assert terceiro["espera_estimada_min"] == 30
    assert terceiro["acima_do_tempo_alvo"] is True
    assert fila[0]["acima_do_tempo_alvo"] is False


# =====================================================
# Conta de demonstração
# =====================================================

def test_conta_demo_e_profissional_liberado_sem_departamento():
    servicos = criar_servicos()
    demo = servicos.garantir_demo("Recrutador Demo", "demo@clinica.com", SENHA_FORTE)
    assert (demo["papel"], demo["departamento"], demo["aprovado"]) == ("profissional", None, True)
    assert servicos.autenticar("demo@clinica.com", SENHA_FORTE)["id"] == demo["id"]


def test_conta_demo_nao_e_duplicada():
    servicos = criar_servicos()
    servicos.garantir_demo("Recrutador Demo", "demo@clinica.com", SENHA_FORTE)
    assert servicos.garantir_demo("Recrutador Demo", "demo@clinica.com", SENHA_FORTE) is None
    assert len(servicos.listar_usuarios()) == 1


@pytest.mark.parametrize("email, senha", [("demo-invalido", SENHA_FORTE), ("demo@clinica.com", "fraca")])
def test_conta_demo_invalida(email, senha):
    with pytest.raises(ValueError):
        criar_servicos().garantir_demo("Recrutador Demo", email, senha)
