"""Testes da camada de dados: memória e Supabase (com servidor simulado)."""

import json

import httpx
import pytest

from src.repositorio import ErroBanco, RepositorioMemoria, RepositorioSupabase, criar_repositorio


# =====================================================
# RepositorioMemoria
# =====================================================

def test_memoria_inserir_obter_listar_atualizar_remover():
    repo = RepositorioMemoria()
    a = repo.inserir("casos", {"status": "triado"})
    b = repo.inserir("casos", {"status": "concluido"})
    assert (a["id"], b["id"]) == (1, 2)
    assert repo.obter("casos", 1)["status"] == "triado"
    assert [c["id"] for c in repo.listar("casos", status="concluido")] == [2]
    assert repo.atualizar("casos", 1, {"status": "concluido"})["status"] == "concluido"
    assert repo.remover("casos", 1) is True
    assert repo.obter("casos", 1) is None


def test_memoria_id_nao_repete_depois_de_remover():
    repo = RepositorioMemoria()
    repo.inserir("agendamentos", {})
    repo.remover("agendamentos", 1)
    assert repo.inserir("agendamentos", {})["id"] == 2


def test_memoria_devolve_copias():
    repo = RepositorioMemoria()
    repo.inserir("casos", {"status": "triado"})
    copia = repo.obter("casos", 1)
    copia["status"] = "alterado fora"
    assert repo.obter("casos", 1)["status"] == "triado"


def test_memoria_operacoes_em_registro_inexistente():
    repo = RepositorioMemoria()
    assert repo.atualizar("casos", 9, {"a": 1}) is None
    assert repo.remover("casos", 9) is False


def test_memoria_configuracoes():
    repo = RepositorioMemoria()
    assert repo.obter_configuracao("lotacao_pa", {"x": 1}) == {"x": 1}
    repo.salvar_configuracao("lotacao_pa", {"ocupados": 5, "capacidade": 10})
    assert repo.obter_configuracao("lotacao_pa")["ocupados"] == 5


# =====================================================
# RepositorioSupabase (servidor falso com httpx.MockTransport)
# =====================================================

CHAVE_NOVA = "sb_secret_abc123_teste"                       # formato atual do Supabase
CHAVE_LEGADA = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.assinatura"  # JWT antigo


def criar_supabase(responder, chave=CHAVE_NOVA):
    requisicoes = []

    def manipulador(request):
        requisicoes.append(request)
        return responder(request)

    cliente = httpx.Client(transport=httpx.MockTransport(manipulador))
    return RepositorioSupabase("https://projeto.supabase.co/", chave, cliente), requisicoes


def test_supabase_inserir_envia_chave_e_json():
    repo, reqs = criar_supabase(lambda r: httpx.Response(201, json=[{"id": 1, "status": "triado"}]))
    assert repo.inserir("casos", {"status": "triado"}) == {"id": 1, "status": "triado"}
    req = reqs[0]
    assert req.method == "POST"
    assert str(req.url) == "https://projeto.supabase.co/rest/v1/casos"
    assert req.headers["apikey"] == CHAVE_NOVA
    assert json.loads(req.content) == {"status": "triado"}


def test_supabase_chave_nova_nao_vai_no_authorization():
    # As chaves sb_secret_ não são JWT: o Supabase recusa se forem no Authorization
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[]))
    repo.listar("casos")
    repo.salvar_configuracao("lotacao_pa", {})
    for req in reqs:
        assert req.headers["apikey"] == CHAVE_NOVA
        assert "Authorization" not in req.headers


def test_supabase_chave_legada_jwt_continua_no_authorization():
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[]), chave=CHAVE_LEGADA)
    repo.listar("casos")
    assert reqs[0].headers["apikey"] == CHAVE_LEGADA
    assert reqs[0].headers["Authorization"] == f"Bearer {CHAVE_LEGADA}"


def test_supabase_obter_e_listar_usam_filtros():
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[{"id": 3}]))
    assert repo.obter("casos", 3) == {"id": 3}
    assert repo.listar("casos", status="triado") == [{"id": 3}]
    assert reqs[0].url.params["id"] == "eq.3"
    assert reqs[1].url.params["status"] == "eq.triado"
    assert reqs[1].url.params["order"] == "id.asc"


def test_supabase_registro_inexistente():
    repo, _ = criar_supabase(lambda r: httpx.Response(200, json=[]))
    assert repo.obter("casos", 9) is None
    assert repo.atualizar("casos", 9, {"a": 1}) is None
    assert repo.remover("casos", 9) is False


def test_supabase_atualizar_e_remover():
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[{"id": 1, "status": "x"}]))
    assert repo.atualizar("casos", 1, {"status": "x"})["status"] == "x"
    assert repo.remover("casos", 1) is True
    assert [r.method for r in reqs] == ["PATCH", "DELETE"]


def test_supabase_configuracoes():
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[{"chave": "lotacao_pa", "valor": {"ocupados": 1}}]))
    assert repo.obter_configuracao("lotacao_pa") == {"ocupados": 1}
    repo.salvar_configuracao("lotacao_pa", {"ocupados": 2})
    assert reqs[1].headers["Prefer"] == "resolution=merge-duplicates"


def test_supabase_configuracao_ausente_usa_padrao():
    repo, _ = criar_supabase(lambda r: httpx.Response(200, json=[]))
    assert repo.obter_configuracao("lotacao_pa", "padrao") == "padrao"


@pytest.mark.parametrize("codigo", [400, 401, 500])
def test_supabase_erro_http_vira_erro_banco(codigo):
    repo, _ = criar_supabase(lambda r: httpx.Response(codigo, json={"message": "erro"}))
    with pytest.raises(ErroBanco, match=str(codigo)):
        repo.listar("casos")
    with pytest.raises(ErroBanco):
        repo.salvar_configuracao("lotacao_pa", {})


def test_supabase_sem_conexao_vira_erro_banco():
    def cair(request):
        raise httpx.ConnectError("sem rede")

    repo, _ = criar_supabase(cair)
    with pytest.raises(ErroBanco, match="Sem conexão"):
        repo.obter("casos", 1)
    with pytest.raises(ErroBanco):
        repo.salvar_configuracao("lotacao_pa", {})


# =====================================================
# criar_repositorio
# =====================================================

def test_sem_supabase_usa_memoria():
    assert isinstance(criar_repositorio(), RepositorioMemoria)


def test_com_supabase_usa_supabase(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://projeto.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "chave")
    assert isinstance(criar_repositorio(), RepositorioSupabase)


def test_producao_sem_supabase_nao_inicia(monkeypatch):
    monkeypatch.setenv("AMBIENTE", "producao")
    with pytest.raises(RuntimeError, match="Supabase é obrigatório"):
        criar_repositorio()


# =====================================================
# Endereço do Supabase (bugs reais de deploy)
# =====================================================

from src.repositorio import normalizar_url_supabase  # noqa: E402


@pytest.mark.parametrize(
    "url",
    [
        "https://abc123.supabase.co",
        "https://abc123.supabase.co/",
        "https://abc123.supabase.co/rest/v1",       # copiado da página Data API
        "https://abc123.supabase.co/rest/v1/",
        "  https://abc123.supabase.co  ",
    ],
)
def test_url_do_supabase_e_normalizada(url):
    assert normalizar_url_supabase(url) == "https://abc123.supabase.co"


def test_url_normalizada_nao_duplica_rest_v1():
    repo, reqs = criar_supabase(lambda r: httpx.Response(200, json=[]))
    repo = RepositorioSupabase("https://abc123.supabase.co/rest/v1", CHAVE_NOVA, repo.http)
    repo.listar("usuarios")
    assert str(reqs[0].url).startswith("https://abc123.supabase.co/rest/v1/usuarios?")


@pytest.mark.parametrize(
    "url, motivo",
    [
        ("https://supabase.com/dashboard/project/abc123", "painel"),   # endereço do painel
        ("abc123.supabase.co", "https://"),                            # sem protocolo
        ("", "https://"),
    ],
)
def test_url_invalida_tem_mensagem_clara(url, motivo):
    with pytest.raises(ValueError, match=motivo):
        normalizar_url_supabase(url)


# =====================================================
# Mensagens de erro do banco
# =====================================================

def test_erro_do_banco_mostra_codigo_e_motivo():
    resposta = {"code": "42501", "message": "permission denied for table usuarios"}
    repo, _ = criar_supabase(lambda r: httpx.Response(403, json=resposta))
    with pytest.raises(ErroBanco, match=r"HTTP 403 .*permission denied for table usuarios"):
        repo.listar("usuarios")


def test_resposta_que_nao_e_json_vira_erro_do_banco():
    # Foi o que aconteceu com a URL do painel: 200 OK com uma página HTML
    repo, _ = criar_supabase(lambda r: httpx.Response(200, text="<!DOCTYPE html><html>painel</html>"))
    with pytest.raises(ErroBanco, match="não é JSON"):
        repo.listar("usuarios")
