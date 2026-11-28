"""
Camada de dados.

- RepositorioMemoria: guarda tudo em dicionários (desenvolvimento e testes).
- RepositorioSupabase: usa o banco Postgres do Supabase pela API REST.

Os dois têm os mesmos métodos, então o resto do sistema não precisa
saber qual está sendo usado. Os campos sensíveis já chegam aqui
CRIPTOGRAFADOS: o banco nunca vê o texto aberto.
"""

import copy
from datetime import datetime, timezone

import httpx

from src import config

TABELAS = ("usuarios", "casos", "agendamentos")


def agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RepositorioMemoria:
    def __init__(self):
        self.dados = {tabela: {} for tabela in TABELAS}
        self.proximo_id = {tabela: 1 for tabela in TABELAS}
        self.configuracoes = {}

    # ---------- genéricos ----------

    def inserir(self, tabela: str, registro: dict) -> dict:
        novo = copy.deepcopy(registro)
        novo["id"] = self.proximo_id[tabela]
        novo.setdefault("criado_em", agora_iso())
        self.proximo_id[tabela] += 1
        self.dados[tabela][novo["id"]] = novo
        return copy.deepcopy(novo)

    def obter(self, tabela: str, registro_id: int) -> dict | None:
        registro = self.dados[tabela].get(registro_id)
        return copy.deepcopy(registro) if registro else None

    def listar(self, tabela: str, **filtros) -> list[dict]:
        registros = [
            copy.deepcopy(r)
            for r in self.dados[tabela].values()
            if all(r.get(campo) == valor for campo, valor in filtros.items())
        ]
        return sorted(registros, key=lambda r: r["id"])

    def atualizar(self, tabela: str, registro_id: int, campos: dict) -> dict | None:
        if registro_id not in self.dados[tabela]:
            return None
        self.dados[tabela][registro_id].update(copy.deepcopy(campos))
        return self.obter(tabela, registro_id)

    def remover(self, tabela: str, registro_id: int) -> bool:
        return self.dados[tabela].pop(registro_id, None) is not None

    # ---------- configurações (ex.: lotação do PA) ----------

    def obter_configuracao(self, chave: str, padrao=None):
        return copy.deepcopy(self.configuracoes.get(chave, padrao))

    def salvar_configuracao(self, chave: str, valor) -> None:
        self.configuracoes[chave] = copy.deepcopy(valor)


class ErroBanco(Exception):
    """Falha ao falar com o Supabase."""


def normalizar_url_supabase(url: str) -> str:
    """Aceita a Project URL com ou sem /rest/v1 e recusa o endereço do painel.

    Bugs reais de deploy: usar o endereço do painel (supabase.com/dashboard/...)
    ou a URL terminada em /rest/v1, que ficava duplicada (/rest/v1/rest/v1).
    """
    url = (url or "").strip().rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise ValueError("SUPABASE_URL inválida: use a Project URL, no formato https://xxxx.supabase.co")
    if "/dashboard" in url or "supabase.com/" in url:
        raise ValueError(
            "SUPABASE_URL inválida: esse é o endereço do painel. "
            "Use a Project URL, no formato https://xxxx.supabase.co"
        )
    if url.endswith("/rest/v1"):
        url = url[: -len("/rest/v1")]
    return url


def _verificar_resposta(resposta) -> list:
    """Erros HTTP e respostas que não são JSON viram ErroBanco, com o motivo."""
    if resposta.status_code >= 400:
        motivo = ""
        try:
            motivo = str(resposta.json().get("message", ""))[:200]
        except (ValueError, AttributeError):
            pass
        raise ErroBanco(f"Erro do banco: HTTP {resposta.status_code}" + (f" ({motivo})" if motivo else ""))
    if not resposta.content:
        return []
    try:
        return resposta.json()
    except ValueError:
        raise ErroBanco("Resposta do banco não é JSON: confira a SUPABASE_URL (https://xxxx.supabase.co)")


class RepositorioSupabase:
    """Acesso ao Supabase pela API REST (PostgREST).

    Usa a Secret key (sb_secret_...) ou a antiga service_role, que só podem existir no servidor (Vercel),
    nunca no navegador. As tabelas têm RLS ligado (veja sql/schema.sql).
    """

    def __init__(self, url: str, chave: str, cliente_http: httpx.Client | None = None):
        self.base = normalizar_url_supabase(url) + "/rest/v1"
        self.http = cliente_http or httpx.Client(timeout=10.0)
        self.cabecalhos = {
            "apikey": chave,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        # Só a chave antiga (service_role, um JWT que começa com "eyJ") vai no
        # Authorization. A chave nova (sb_secret_...) não é JWT e vai só no apikey.
        if chave.startswith("eyJ"):
            self.cabecalhos["Authorization"] = f"Bearer {chave}"

    def _requisicao(self, metodo: str, caminho: str, **kwargs) -> list:
        try:
            resposta = self.http.request(
                metodo, f"{self.base}/{caminho}", headers=self.cabecalhos, **kwargs
            )
        except httpx.HTTPError as erro:
            raise ErroBanco(f"Sem conexão com o banco: {type(erro).__name__}") from erro
        return _verificar_resposta(resposta)

    def inserir(self, tabela: str, registro: dict) -> dict:
        return self._requisicao("POST", tabela, json=registro)[0]

    def obter(self, tabela: str, registro_id: int) -> dict | None:
        linhas = self._requisicao("GET", tabela, params={"id": f"eq.{registro_id}"})
        return linhas[0] if linhas else None

    def listar(self, tabela: str, **filtros) -> list[dict]:
        params = {campo: f"eq.{valor}" for campo, valor in filtros.items()}
        params["order"] = "id.asc"
        return self._requisicao("GET", tabela, params=params)

    def atualizar(self, tabela: str, registro_id: int, campos: dict) -> dict | None:
        linhas = self._requisicao(
            "PATCH", tabela, params={"id": f"eq.{registro_id}"}, json=campos
        )
        return linhas[0] if linhas else None

    def remover(self, tabela: str, registro_id: int) -> bool:
        linhas = self._requisicao("DELETE", tabela, params={"id": f"eq.{registro_id}"})
        return bool(linhas)

    def obter_configuracao(self, chave: str, padrao=None):
        linhas = self._requisicao("GET", "configuracoes", params={"chave": f"eq.{chave}"})
        return linhas[0]["valor"] if linhas else padrao

    def salvar_configuracao(self, chave: str, valor) -> None:
        cabecalhos = dict(self.cabecalhos, Prefer="resolution=merge-duplicates")
        try:
            resposta = self.http.post(
                f"{self.base}/configuracoes", headers=cabecalhos,
                json={"chave": chave, "valor": valor},
            )
        except httpx.HTTPError as erro:
            raise ErroBanco("Sem conexão com o banco") from erro
        _verificar_resposta(resposta)


def criar_repositorio():
    """Supabase se estiver configurado; senão, memória (só para desenvolvimento)."""
    if config.supabase_configurado():
        return RepositorioSupabase(config.obter("SUPABASE_URL"), config.obter("SUPABASE_SERVICE_KEY"))
    if config.em_producao():
        raise RuntimeError("Em produção o Supabase é obrigatório (SUPABASE_URL e SUPABASE_SERVICE_KEY)")
    return RepositorioMemoria()
