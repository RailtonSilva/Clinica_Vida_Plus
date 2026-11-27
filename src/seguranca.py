"""
Segurança da Clínica Médica.

1. Senhas: hash com scrypt (função lenta de propósito, dificulta ataques
   de força bruta). A senha original nunca é guardada.
2. Dados sensíveis: criptografia AES-256-GCM campo a campo. O banco
   (Supabase) só recebe o texto já criptografado.
3. Busca sem descriptografar: "índice cego" com HMAC-SHA256
   (ex.: achar um usuário pelo e-mail sem guardar o e-mail aberto).
4. Sessão: cookie assinado com HMAC-SHA256 e com prazo de validade.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Parâmetros do scrypt (custo recomendado pela OWASP para scrypt)
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1

PREFIXO_VERSAO = "v1"  # permite trocar a chave no futuro (rotação)


# =====================================================
# Senhas
# =====================================================

def validar_forca_senha(senha: str) -> str:
    """Mínimo 10 caracteres, com maiúscula, minúscula, número e símbolo."""
    if not isinstance(senha, str) or len(senha) < 10:
        raise ValueError("Senha deve ter pelo menos 10 caracteres")
    if len(senha) > 128:
        raise ValueError("Senha deve ter no máximo 128 caracteres")
    if not re.search(r"[A-Z]", senha):
        raise ValueError("Senha deve ter pelo menos uma letra maiúscula")
    if not re.search(r"[a-z]", senha):
        raise ValueError("Senha deve ter pelo menos uma letra minúscula")
    if not re.search(r"[0-9]", senha):
        raise ValueError("Senha deve ter pelo menos um número")
    if not re.search(r"[^A-Za-z0-9]", senha):
        raise ValueError("Senha deve ter pelo menos um símbolo")
    return senha


def gerar_hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    resumo = hashlib.scrypt(
        senha.encode(), salt=sal, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return "scrypt${}${}${}${}${}".format(
        SCRYPT_N, SCRYPT_R, SCRYPT_P,
        base64.b64encode(sal).decode(), base64.b64encode(resumo).decode(),
    )


def verificar_senha(senha: str, hash_guardado: str) -> bool:
    try:
        algoritmo, n, r, p, sal_b64, resumo_b64 = hash_guardado.split("$")
        if algoritmo != "scrypt":
            return False
        resumo = hashlib.scrypt(
            senha.encode(), salt=base64.b64decode(sal_b64),
            n=int(n), r=int(r), p=int(p), dklen=32,
        )
    except (ValueError, TypeError):
        return False
    # compare_digest evita "ataque de tempo" (comparação em tempo constante)
    return hmac.compare_digest(resumo, base64.b64decode(resumo_b64))


# =====================================================
# Criptografia de campos (AES-256-GCM)
# =====================================================

def gerar_chave() -> str:
    """Gera uma chave nova de 256 bits em base64 (para colocar no .env)."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _decodificar_chave(chave_b64: str) -> bytes:
    try:
        chave = base64.urlsafe_b64decode(chave_b64)
    except (ValueError, TypeError):
        raise ValueError("Chave de criptografia inválida")
    if len(chave) != 32:
        raise ValueError("Chave de criptografia deve ter 32 bytes (256 bits)")
    return chave


class Criptografia:
    """Criptografa e descriptografa textos com AES-256-GCM.

    O GCM também garante integridade: se alguém alterar o texto
    criptografado no banco, a descriptografia falha.
    """

    def __init__(self, chave_b64: str):
        self._aes = AESGCM(_decodificar_chave(chave_b64))

    def criptografar(self, texto: str | None) -> str | None:
        if texto is None:
            return None
        nonce = os.urandom(12)  # número único por mensagem
        cifrado = self._aes.encrypt(nonce, str(texto).encode(), None)
        return PREFIXO_VERSAO + ":" + base64.urlsafe_b64encode(nonce + cifrado).decode()

    def descriptografar(self, token: str | None) -> str | None:
        if token is None:
            return None
        try:
            versao, dados_b64 = token.split(":", 1)
            if versao != PREFIXO_VERSAO:
                raise ValueError
            dados = base64.urlsafe_b64decode(dados_b64)
            return self._aes.decrypt(dados[:12], dados[12:], None).decode()
        except Exception:
            raise ValueError("Não foi possível descriptografar o dado")


def indice_cego(valor: str, chave_b64: str) -> str:
    """HMAC-SHA256 do valor normalizado: permite buscar sem descriptografar."""
    normalizado = valor.strip().lower().encode()
    return hmac.new(_decodificar_chave(chave_b64), normalizado, hashlib.sha256).hexdigest()


# =====================================================
# Sessão assinada
# =====================================================

def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode().rstrip("=")


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def criar_token_sessao(dados: dict, segredo: str, horas: int = 8) -> str:
    if not segredo:
        raise ValueError("Segredo de sessão não configurado")
    conteudo = dict(dados, exp=int(time.time()) + horas * 3600, nonce=secrets.token_hex(8))
    corpo = _b64(json.dumps(conteudo, separators=(",", ":")).encode())
    assinatura = _b64(hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).digest())
    return corpo + "." + assinatura


def ler_token_sessao(token: str | None, segredo: str) -> dict | None:
    """Devolve os dados da sessão ou None se o token for falso ou estiver vencido."""
    if not token or "." not in token or not segredo:
        return None
    corpo, assinatura = token.rsplit(".", 1)
    esperada = _b64(hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(assinatura, esperada):
        return None
    try:
        dados = json.loads(_de_b64(corpo))
    except (ValueError, TypeError):
        return None
    if dados.get("exp", 0) < time.time():
        return None
    return dados
