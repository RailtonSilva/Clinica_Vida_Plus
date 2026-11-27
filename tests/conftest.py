import os

import pytest

from tests.apoio import CHAVE_INDICE_TESTE, CHAVE_TESTE, SEGREDO_TESTE


@pytest.fixture(autouse=True)
def ambiente_de_teste(monkeypatch):
    """Garante que nenhum teste use chaves reais nem serviços externos."""
    for variavel in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "RESEND_API_KEY", "SENTRY_DSN",
                     "ADMIN_EMAIL", "ADMIN_SENHA"):
        monkeypatch.delenv(variavel, raising=False)
    if os.environ.get("RODAR_IA_REAL") != "1":
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("AMBIENTE", "teste")
    monkeypatch.setenv("CHAVE_CRIPTOGRAFIA", CHAVE_TESTE)
    monkeypatch.setenv("CHAVE_INDICE", CHAVE_INDICE_TESTE)
    monkeypatch.setenv("SEGREDO_SESSAO", SEGREDO_TESTE)
