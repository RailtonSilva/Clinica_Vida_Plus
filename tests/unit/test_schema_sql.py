"""Verifica o sql/schema.sql sem precisar de um banco.

Bug real de deploy: num projeto novo do Supabase, a chave do servidor
recebeu 'permission denied for table usuarios' porque o schema não dava
permissão ao papel service_role.
"""

import re
from pathlib import Path

import pytest

SQL = (Path(__file__).resolve().parents[2] / "sql" / "schema.sql").read_text(encoding="utf-8").lower()
TABELAS = re.findall(r"create table if not exists (\w+)", SQL)


def test_schema_cria_as_4_tabelas():
    assert sorted(TABELAS) == ["agendamentos", "casos", "configuracoes", "usuarios"]


@pytest.mark.parametrize("tabela", TABELAS)
def test_toda_tabela_tem_rls_ligado(tabela):
    assert f"alter table {tabela}" in SQL
    assert re.search(rf"alter table {tabela}\s+enable row level security", SQL)


@pytest.mark.parametrize("tabela", TABELAS)
def test_servidor_tem_permissao_em_toda_tabela(tabela):
    grant = re.search(r"grant select, insert, update, delete on ([\w,\s]+) to service_role", SQL)
    assert grant, "falta o grant para service_role"
    assert tabela in [t.strip() for t in grant.group(1).split(",")]


def test_servidor_pode_usar_as_sequencias_dos_ids():
    assert "grant usage, select on all sequences in schema public to service_role" in SQL


def test_acesso_publico_continua_bloqueado():
    assert "revoke all on usuarios, casos, agendamentos, configuracoes from anon, authenticated" in SQL
    assert not re.search(r"grant .* to (anon|authenticated)", SQL)
