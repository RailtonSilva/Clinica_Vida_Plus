"""Testes unitários de senha, criptografia e sessão."""

import base64
import time

import pytest

from src.seguranca import (
    Criptografia,
    criar_token_sessao,
    gerar_chave,
    gerar_hash_senha,
    indice_cego,
    ler_token_sessao,
    validar_forca_senha,
    verificar_senha,
)
from tests.apoio import CHAVE_TESTE

SEGREDO = "segredo-unitario"


# =====================================================
# Força da senha
# =====================================================

@pytest.mark.parametrize("senha", ["Senha@Forte1", "Abcdefg#12", "A" * 60 + "a1!"])
def test_senha_forte_e_aceita(senha):
    assert validar_forca_senha(senha) == senha


@pytest.mark.parametrize(
    "senha, motivo",
    [
        ("Ab1!ab1!a", "10 caracteres"),       # 9: um a menos que o mínimo
        ("senha@forte1", "maiúscula"),
        ("SENHA@FORTE1", "minúscula"),
        ("Senha@Forte", "número"),
        ("SenhaForte12", "símbolo"),
        ("Aa1!" * 33, "128"),                 # 132 caracteres
    ],
)
def test_senha_fraca_e_recusada(senha, motivo):
    with pytest.raises(ValueError, match=motivo):
        validar_forca_senha(senha)


# =====================================================
# Hash de senha (scrypt)
# =====================================================

def test_hash_nao_guarda_a_senha_e_confere():
    # Act
    hash_gerado = gerar_hash_senha("Senha@Forte123")
    # Assert
    assert "Senha@Forte123" not in hash_gerado
    assert hash_gerado.startswith("scrypt$")
    assert verificar_senha("Senha@Forte123", hash_gerado) is True


def test_mesma_senha_gera_hashes_diferentes():
    # o "sal" aleatório impede descobrir senhas iguais comparando hashes
    assert gerar_hash_senha("Senha@Forte123") != gerar_hash_senha("Senha@Forte123")


@pytest.mark.parametrize(
    "tentativa, hash_guardado",
    [
        ("senha@forte123", None),          # senha errada (minúscula)
        ("", None),
        ("Senha@Forte123", "texto-qualquer"),
        ("Senha@Forte123", "bcrypt$1$2$3$a$b"),
    ],
)
def test_verificacao_de_senha_falha(tentativa, hash_guardado):
    hash_guardado = hash_guardado or gerar_hash_senha("Senha@Forte123")
    assert verificar_senha(tentativa, hash_guardado) is False


# =====================================================
# Criptografia AES-256-GCM
# =====================================================

@pytest.mark.parametrize(
    "texto",
    ["Maria Silva", "Dor no peito há 2 horas", "", "ç ã é 🩺 emoji", "x" * 5000],
)
def test_criptografar_e_descriptografar(texto):
    # Arrange
    cripto = Criptografia(CHAVE_TESTE)
    # Act
    cifrado = cripto.criptografar(texto)
    # Assert
    assert cifrado.startswith("v1:")
    assert texto == "" or texto not in cifrado
    assert cripto.descriptografar(cifrado) == texto


def test_none_continua_none():
    cripto = Criptografia(CHAVE_TESTE)
    assert cripto.criptografar(None) is None
    assert cripto.descriptografar(None) is None


def test_mesmo_texto_gera_cifras_diferentes():
    cripto = Criptografia(CHAVE_TESTE)
    assert cripto.criptografar("Maria") != cripto.criptografar("Maria")


def test_dado_alterado_no_banco_e_detectado():
    # Arrange: alguém mexe em 1 caractere do texto criptografado
    # (troca um byte do conteúdo decodificado, e não uma letra do base64:
    #  a última letra do base64 pode ter bits de enchimento que são ignorados)
    cripto = Criptografia(CHAVE_TESTE)
    cifrado = cripto.criptografar("Paciente com febre")
    dados = bytearray(base64.urlsafe_b64decode(cifrado[3:]))
    dados[20] ^= 0x01
    adulterado = "v1:" + base64.urlsafe_b64encode(bytes(dados)).decode()
    # Act / Assert
    with pytest.raises(ValueError, match="descriptografar"):
        cripto.descriptografar(adulterado)


def test_chave_errada_nao_abre_o_dado():
    cifrado = Criptografia(CHAVE_TESTE).criptografar("segredo")
    with pytest.raises(ValueError):
        Criptografia(gerar_chave()).descriptografar(cifrado)


@pytest.mark.parametrize(
    "chave",
    ["", "curta", base64.urlsafe_b64encode(b"x" * 16).decode(), "%%%não-é-base64%%%"],
)
def test_chave_invalida_gera_erro(chave):
    with pytest.raises(ValueError):
        Criptografia(chave)


@pytest.mark.parametrize("token", ["sem-versao", "v2:abc", "v1:%%%"])
def test_token_malformado_gera_erro(token):
    with pytest.raises(ValueError):
        Criptografia(CHAVE_TESTE).descriptografar(token)


def test_gerar_chave_tem_256_bits():
    assert len(base64.urlsafe_b64decode(gerar_chave())) == 32


# =====================================================
# Índice cego (busca sem descriptografar)
# =====================================================

def test_indice_cego_ignora_maiusculas_e_espacos():
    assert indice_cego(" Ana@Clinica.com ", CHAVE_TESTE) == indice_cego("ana@clinica.com", CHAVE_TESTE)


def test_indice_cego_nao_revela_o_email():
    indice = indice_cego("ana@clinica.com", CHAVE_TESTE)
    assert "ana" not in indice and len(indice) == 64


def test_indice_cego_muda_com_outra_chave():
    assert indice_cego("ana@clinica.com", CHAVE_TESTE) != indice_cego("ana@clinica.com", gerar_chave())


# =====================================================
# Token de sessão
# =====================================================

def test_token_valido_devolve_os_dados():
    token = criar_token_sessao({"uid": 7}, SEGREDO)
    assert ler_token_sessao(token, SEGREDO)["uid"] == 7


@pytest.mark.parametrize(
    "token",
    [None, "", "sem-ponto", "abc.def", "eyJ1aWQiOjF9.assinatura-falsa"],
)
def test_token_invalido_devolve_none(token):
    assert ler_token_sessao(token, SEGREDO) is None


def test_token_com_dados_trocados_e_recusado():
    # Arrange: tenta trocar o uid sem saber o segredo
    token = criar_token_sessao({"uid": 1}, SEGREDO)
    falso = criar_token_sessao({"uid": 999}, "outro-segredo").split(".")[0] + "." + token.split(".")[1]
    # Assert
    assert ler_token_sessao(falso, SEGREDO) is None


def test_token_vencido_e_recusado(monkeypatch):
    token = criar_token_sessao({"uid": 1}, SEGREDO, horas=1)
    agora = time.time()
    monkeypatch.setattr("src.seguranca.time.time", lambda: agora + 3601)
    assert ler_token_sessao(token, SEGREDO) is None


def test_token_sem_segredo_gera_erro():
    with pytest.raises(ValueError):
        criar_token_sessao({"uid": 1}, "")
