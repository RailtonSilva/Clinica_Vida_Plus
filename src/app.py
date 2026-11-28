"""API e site da Clínica Médica & Agendamento (FastAPI + HTML/CSS)."""

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from src import config
from src.classificador_regras import ClassificadorRegras
from src.dados_demo import carregar_dados_demo
from src.ia import TriagemIA
from src.monitoramento import iniciar_sentry, registrar_erro
from src.repositorio import ErroBanco, criar_repositorio
from src.seguranca import criar_token_sessao, gerar_chave, ler_token_sessao
from src.servicos import ErroAutenticacao, NaoEncontrado, Servicos
from src.triagem import CATEGORIAS, PRIORIDADES

log = logging.getLogger("clinica")
RAIZ = Path(__file__).resolve().parent.parent
NOME_COOKIE = "sessao"

app = FastAPI(title="Clínica Médica & Agendamento")
app.mount("/static", StaticFiles(directory=RAIZ / "static"), name="static")
templates = Jinja2Templates(directory=RAIZ / "templates")
templates.env.globals.update(
    modo_demo=config.modo_demo,
    PRIORIDADES=PRIORIDADES,
    DEPARTAMENTOS=sorted(CATEGORIAS.values()),
    ORIGENS={
        "ia": "IA",
        "ia_reprocessamento": "IA (reprocessado depois de uma falha)",
        "manual": "Profissional (triagem manual)",
        "regra_seguranca": "Regra de sinais de alarme (IA indisponível)",
        "regras": "Classificador por regras (modo demonstração)",
    },
)
HORARIO_BRASILIA = timezone(timedelta(hours=-3))


def data_br(valor) -> str:
    """'2026-11-27T13:05:00+00:00' -> '27/11/2026 10:05' (horário de Brasília)."""
    try:
        data = datetime.fromisoformat(str(valor))
    except ValueError:
        return str(valor)
    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)
    return data.astimezone(HORARIO_BRASILIA).strftime("%d/%m/%Y %H:%M")


templates.env.filters["data_br"] = data_br


# =====================================================
# Inicialização (as chaves vêm das variáveis de ambiente)
# =====================================================

class Estado:
    servicos: Servicos | None = None
    segredo_sessao: str = ""


estado = Estado()


def _chave_ou_temporaria(valor: str, nome: str) -> str:
    if valor:
        return valor
    if config.em_producao():
        raise RuntimeError(f"{nome} é obrigatória em produção")
    log.warning("%s não definida: usando chave temporária (só para desenvolvimento)", nome)
    return gerar_chave()


def _preparar_contas_e_dados(servicos: Servicos) -> None:
    """Cria o admin, a conta demo e os dados fictícios (se configurados)."""
    if config.obter("ADMIN_EMAIL") and config.obter("ADMIN_SENHA"):
        try:
            servicos.garantir_admin(
                config.obter("ADMIN_NOME", "Administrador"),
                config.obter("ADMIN_EMAIL"), config.obter("ADMIN_SENHA"),
            )
        except ValueError as erro:
            raise ValueError(f"ADMIN_EMAIL/ADMIN_SENHA inválidos: {erro}") from erro
    if config.obter("DEMO_EMAIL") and config.obter("DEMO_SENHA"):
        try:
            servicos.garantir_demo(
                config.obter("DEMO_NOME", "Conta de Demonstração"),
                config.obter("DEMO_EMAIL"), config.obter("DEMO_SENHA"),
            )
        except ValueError as erro:
            raise ValueError(f"DEMO_EMAIL/DEMO_SENHA inválidos: {erro}") from erro
    if config.modo_demo():
        carregar_dados_demo(servicos)


def obter_servicos() -> Servicos:
    """Monta o sistema na 1ª requisição.

    Só guarda em `estado` DEPOIS que tudo deu certo. Se o banco falhar
    (ex.: projeto pausado no Supabase), a próxima requisição tenta de novo,
    em vez de seguir sem o admin e a conta demo.
    """
    if estado.servicos is None:
        iniciar_sentry()
        segredo = _chave_ou_temporaria(config.segredo_sessao(), "SEGREDO_SESSAO")
        servicos = Servicos(
            criar_repositorio(),
            _chave_ou_temporaria(config.chave_criptografia(), "CHAVE_CRIPTOGRAFIA"),
            _chave_ou_temporaria(config.chave_indice(), "CHAVE_INDICE"),
            # Sem chave de IA: modo demonstração (classificador por regras, sem custo)
            ia=TriagemIA() if config.ia_configurada() else ClassificadorRegras(),
        )
        _preparar_contas_e_dados(servicos)
        estado.segredo_sessao = segredo
        estado.servicos = servicos
    return estado.servicos


# =====================================================
# Cabeçalhos de segurança em todas as respostas
# =====================================================

@app.middleware("http")
async def cabecalhos_seguranca(request: Request, call_next):
    resposta = await call_next(request)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.headers["X-Frame-Options"] = "DENY"
    resposta.headers["Referrer-Policy"] = "no-referrer"
    resposta.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    resposta.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self'; script-src 'self'; "
        "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"
    )
    if config.em_producao():
        resposta.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    if request.url.path not in ("/health",) and not request.url.path.startswith("/static"):
        resposta.headers["Cache-Control"] = "no-store"
    return resposta


@app.exception_handler(ErroBanco)
async def erro_banco(request: Request, erro: ErroBanco):
    log.error("Banco indisponível em %s: %s", request.url.path, erro)
    registrar_erro(erro, "banco")
    return JSONResponse(
        status_code=503,
        content={"detail": "Sistema temporariamente indisponível. Se for urgente, ligue 192 (SAMU)."},
    )


# =====================================================
# Login e permissões
# =====================================================

class LoginNecessario(Exception):
    pass


class AcessoNegado(Exception):
    pass


@app.exception_handler(LoginNecessario)
async def redirecionar_login(request: Request, erro: LoginNecessario):
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(AcessoNegado)
async def pagina_proibida(request: Request, erro: AcessoNegado):
    return templates.TemplateResponse(
        request, "erro.html", {"mensagem": "Acesso restrito ao administrador."}, status_code=403
    )


def usuario_logado(request: Request) -> dict | None:
    servicos = obter_servicos()
    dados = ler_token_sessao(request.cookies.get(NOME_COOKIE), estado.segredo_sessao)
    if not dados:
        return None
    usuario = servicos.obter_usuario(dados.get("uid"))
    # Confere no banco a cada requisição: revogação vale na hora
    if not usuario or not usuario["ativo"] or not usuario["aprovado"]:
        return None
    return usuario


def exigir_usuario(request: Request) -> dict:
    usuario = usuario_logado(request)
    if not usuario:
        raise HTTPException(status_code=401, detail="Faça login para continuar")
    return usuario


def exigir_admin(usuario: dict = Depends(exigir_usuario)) -> dict:
    if usuario["papel"] != "admin":
        raise HTTPException(status_code=403, detail="Acesso restrito ao administrador")
    return usuario


def pagina_usuario(request: Request) -> dict:
    usuario = usuario_logado(request)
    if not usuario:
        raise LoginNecessario()
    return usuario


def pagina_admin(usuario: dict = Depends(pagina_usuario)) -> dict:
    if usuario["papel"] != "admin":
        raise AcessoNegado()
    return usuario


def pode_ver_caso(usuario: dict, caso: dict) -> bool:
    if usuario["papel"] == "admin" or usuario["departamento"] is None:  # admin ou conta de demonstração
        return True
    return caso["departamento"] in (usuario["departamento"], None)


def erro_400(funcao, *args, **kwargs):
    """Executa a função e converte erros de regra em HTTP 400 / 404."""
    try:
        return funcao(*args, **kwargs)
    except NaoEncontrado as erro:
        raise HTTPException(status_code=404, detail=str(erro))
    except ValueError as erro:
        raise HTTPException(status_code=400, detail=str(erro))


# =====================================================
# Rotas públicas
# =====================================================

@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def pagina_inicial(request: Request):
    return templates.TemplateResponse(request, "index.html", {"usuario": usuario_logado(request)})


@app.post("/solicitar", response_class=HTMLResponse)
def solicitar_pelo_site(
    request: Request, nome: str = Form(""), contato: str = Form(""), mensagem: str = Form("")
):
    try:
        resultado = obter_servicos().receber_mensagem(nome, contato, mensagem)
    except ValueError as erro:
        return templates.TemplateResponse(
            request, "index.html",
            {"erro": str(erro), "nome": nome, "contato": contato, "mensagem": mensagem},
            status_code=400,
        )
    return templates.TemplateResponse(request, "resultado.html", {"resultado": resultado}, status_code=201)


class MensagemInput(BaseModel):
    nome: str
    contato: str
    mensagem: str


@app.post("/api/mensagens", status_code=201)
def receber_mensagem(dados: MensagemInput):
    return erro_400(obter_servicos().receber_mensagem, dados.nome, dados.contato, dados.mensagem)


# =====================================================
# Login, cadastro e saída
# =====================================================

@app.get("/login", response_class=HTMLResponse)
def pagina_login(request: Request):
    return templates.TemplateResponse(request, "login.html", {})


@app.post("/login")
def fazer_login(request: Request, email: str = Form(""), senha: str = Form("")):
    try:
        usuario = obter_servicos().autenticar(email, senha)
    except ErroAutenticacao as erro:
        return templates.TemplateResponse(
            request, "login.html", {"erro": str(erro), "email": email}, status_code=401
        )
    token = criar_token_sessao({"uid": usuario["id"]}, estado.segredo_sessao, config.horas_sessao())
    resposta = RedirectResponse("/admin" if usuario["papel"] == "admin" else "/painel", status_code=303)
    resposta.set_cookie(
        NOME_COOKIE, token, httponly=True, secure=config.em_producao(),
        samesite="strict", max_age=config.horas_sessao() * 3600,
    )
    return resposta


@app.post("/logout")
def sair():
    resposta = RedirectResponse("/login", status_code=303)
    resposta.delete_cookie(NOME_COOKIE)
    return resposta


@app.get("/cadastro", response_class=HTMLResponse)
def pagina_cadastro(request: Request):
    return templates.TemplateResponse(request, "cadastro.html", {})


@app.post("/cadastro", response_class=HTMLResponse)
def solicitar_cadastro(
    request: Request, nome: str = Form(""), email: str = Form(""),
    senha: str = Form(""), departamento: str = Form(""),
):
    try:
        obter_servicos().solicitar_cadastro(nome, email, senha, departamento)
    except ValueError as erro:
        return templates.TemplateResponse(
            request, "cadastro.html", {"erro": str(erro), "nome": nome, "email": email}, status_code=400
        )
    return templates.TemplateResponse(request, "cadastro_enviado.html", {}, status_code=201)


# =====================================================
# Painel do profissional (HTML)
# =====================================================

@app.get("/painel", response_class=HTMLResponse)
def painel(request: Request, departamento: str = "", usuario: dict = Depends(pagina_usuario)):
    servicos = obter_servicos()
    if usuario["papel"] != "admin":
        departamento = usuario["departamento"]
    fila = servicos.listar_fila(departamento or None)
    return templates.TemplateResponse(request, "painel.html", {
        "usuario": usuario, "fila": fila, "lotacao": servicos.obter_lotacao(),
        "departamento": departamento,
        "pendentes": [c for c in fila if c["status"] == "aguardando_triagem_manual"],
    })


def _caso_permitido(caso_id: int, usuario: dict) -> dict:
    try:
        caso = obter_servicos().obter_caso(caso_id)
    except NaoEncontrado:
        raise HTTPException(status_code=404, detail="Caso não encontrado")
    if not pode_ver_caso(usuario, caso):
        raise HTTPException(status_code=403, detail="Caso de outro departamento")
    return caso


@app.get("/painel/casos/{caso_id}", response_class=HTMLResponse)
def pagina_caso(request: Request, caso_id: int, usuario: dict = Depends(pagina_usuario)):
    caso = _caso_permitido(caso_id, usuario)
    return templates.TemplateResponse(
        request, "caso.html", {"usuario": usuario, "caso": caso, "categorias": CATEGORIAS}
    )


@app.post("/painel/casos/{caso_id}/triagem")
def triagem_manual_pagina(
    caso_id: int, categoria: str = Form(""), prioridade: str = Form(""),
    motivo: str = Form(""), usuario: dict = Depends(pagina_usuario),
):
    _caso_permitido(caso_id, usuario)
    erro_400(obter_servicos().triagem_manual, caso_id, categoria, prioridade, motivo, usuario["id"])
    return RedirectResponse(f"/painel/casos/{caso_id}", status_code=303)


@app.post("/painel/casos/{caso_id}/status")
def status_pagina(caso_id: int, status: str = Form(""), usuario: dict = Depends(pagina_usuario)):
    _caso_permitido(caso_id, usuario)
    erro_400(obter_servicos().alterar_status, caso_id, status)
    return RedirectResponse(f"/painel/casos/{caso_id}", status_code=303)


# =====================================================
# Administração (HTML)
# =====================================================

@app.get("/admin", response_class=HTMLResponse)
def pagina_admin_inicio(request: Request, usuario: dict = Depends(pagina_admin)):
    servicos = obter_servicos()
    return templates.TemplateResponse(request, "admin.html", {
        "usuario": usuario, "usuarios": servicos.listar_usuarios(),
        "lotacao": servicos.obter_lotacao(), "pendentes": len(servicos.listar_pendentes()),
    })


@app.post("/admin/usuarios/{usuario_id}/aprovar")
def aprovar(usuario_id: int, papel: str = Form("profissional"), departamento: str = Form(""),
            admin: dict = Depends(pagina_admin)):
    erro_400(obter_servicos().aprovar_usuario, usuario_id, papel, departamento or None)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/usuarios/{usuario_id}/revogar")
def revogar(usuario_id: int, admin: dict = Depends(pagina_admin)):
    erro_400(obter_servicos().revogar_usuario, usuario_id, admin["id"])
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/lotacao")
def lotacao_pagina(ocupados: int = Form(...), capacidade: int = Form(...), admin: dict = Depends(pagina_admin)):
    erro_400(obter_servicos().atualizar_lotacao, ocupados, capacidade)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/reprocessar")
def reprocessar(admin: dict = Depends(pagina_admin)):
    obter_servicos().reprocessar_pendentes()
    return RedirectResponse("/admin", status_code=303)


# =====================================================
# API JSON (precisa de login)
# =====================================================

@app.get("/api/fila")
def api_fila(departamento: str = "", usuario: dict = Depends(exigir_usuario)):
    if usuario["papel"] != "admin":
        departamento = usuario["departamento"]
    return obter_servicos().listar_fila(departamento or None)


@app.get("/api/casos/{caso_id}")
def api_caso(caso_id: int, usuario: dict = Depends(exigir_usuario)):
    return _caso_permitido(caso_id, usuario)


class TriagemInput(BaseModel):
    categoria: str
    prioridade: str
    motivo: str


@app.put("/api/casos/{caso_id}/triagem")
def api_triagem_manual(caso_id: int, dados: TriagemInput, usuario: dict = Depends(exigir_usuario)):
    _caso_permitido(caso_id, usuario)
    return erro_400(
        obter_servicos().triagem_manual, caso_id, dados.categoria, dados.prioridade, dados.motivo, usuario["id"]
    )


class LotacaoInput(BaseModel):
    ocupados: int
    capacidade: int


@app.get("/api/lotacao")
def api_lotacao(usuario: dict = Depends(exigir_usuario)):
    return obter_servicos().obter_lotacao()


@app.put("/api/lotacao")
def api_atualizar_lotacao(dados: LotacaoInput, admin: dict = Depends(exigir_admin)):
    return erro_400(obter_servicos().atualizar_lotacao, dados.ocupados, dados.capacidade)


@app.get("/api/usuarios")
def api_usuarios(admin: dict = Depends(exigir_admin)):
    return obter_servicos().listar_usuarios()


# =====================================================
# Agendamentos (rotas originais, agora com login)
# =====================================================

class AgendamentoInput(BaseModel):
    paciente: str
    idade: int
    especialidade: str
    horario: str
    tem_convenio: bool = False


@app.post("/agendamentos", status_code=201)
def criar_agendamento(dados: AgendamentoInput, usuario: dict = Depends(exigir_usuario)):
    return erro_400(
        obter_servicos().criar_agendamento,
        dados.paciente, dados.idade, dados.especialidade, dados.horario, dados.tem_convenio,
    )


@app.get("/agendamentos")
def listar_agendamentos(usuario: dict = Depends(exigir_usuario)):
    return obter_servicos().listar_agendamentos()


@app.get("/agendamentos/{agendamento_id}")
def obter_agendamento(agendamento_id: int, usuario: dict = Depends(exigir_usuario)):
    return erro_400(obter_servicos().obter_agendamento, agendamento_id)


@app.delete("/agendamentos/{agendamento_id}")
def cancelar_agendamento(agendamento_id: int, horas_antecedencia: float, usuario: dict = Depends(exigir_usuario)):
    return erro_400(obter_servicos().cancelar_agendamento, agendamento_id, horas_antecedencia)
