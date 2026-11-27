"""
Configurações do sistema, lidas das variáveis de ambiente.

Nenhuma chave ou senha fica escrita no código. Em produção (Vercel),
os valores são cadastrados em Settings > Environment Variables.
Em desenvolvimento, use o arquivo .env (veja .env.example).
"""

import os


def obter(nome: str, padrao: str = "") -> str:
    """Lê uma variável de ambiente (sempre na hora, para facilitar os testes)."""
    return os.environ.get(nome, padrao).strip()


def modo_demo() -> bool:
    """MODO_DEMO=1 mostra a faixa de aviso e carrega os dados fictícios."""
    return obter("MODO_DEMO") == "1"


def em_producao() -> bool:
    return obter("AMBIENTE", "desenvolvimento") == "producao"


def chave_criptografia() -> str:
    return obter("CHAVE_CRIPTOGRAFIA")


def chave_indice() -> str:
    return obter("CHAVE_INDICE")


def segredo_sessao() -> str:
    return obter("SEGREDO_SESSAO")


def horas_sessao() -> int:
    return int(obter("HORAS_SESSAO", "8"))


def supabase_configurado() -> bool:
    return bool(obter("SUPABASE_URL") and obter("SUPABASE_SERVICE_KEY"))


def ia_configurada() -> bool:
    return bool(obter("ANTHROPIC_API_KEY"))


def modelo_ia() -> str:
    return obter("CLAUDE_MODELO", "claude-haiku-5-5")
