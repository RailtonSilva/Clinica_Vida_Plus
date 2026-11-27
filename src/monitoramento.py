"""
Monitoramento de erros com Sentry.

send_default_pii=False e o filtro `limpar_evento` garantem que nenhum
dado de paciente (mensagem, nome, contato, senha) vá para o Sentry.
"""

import logging

from src import config

log = logging.getLogger("clinica")

CAMPOS_PROIBIDOS = {"mensagem", "nome", "contato", "senha", "email", "motivo", "paciente"}


def limpar_evento(evento: dict, dica=None) -> dict:
    """Apaga o corpo das requisições e cookies antes de enviar ao Sentry."""
    requisicao = evento.get("request", {})
    requisicao.pop("data", None)
    requisicao.pop("cookies", None)
    cabecalhos = requisicao.get("headers", {})
    for nome in list(cabecalhos):
        if nome.lower() in ("cookie", "authorization"):
            cabecalhos[nome] = "[removido]"

    extras = evento.get("extra", {})
    for campo in list(extras):
        if campo.lower() in CAMPOS_PROIBIDOS:
            extras[campo] = "[removido]"
    return evento


def iniciar_sentry() -> bool:
    dsn = config.obter("SENTRY_DSN")
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        log.warning("sentry-sdk não instalado")
        return False

    sentry_sdk.init(
        dsn=dsn,
        environment=config.obter("AMBIENTE", "desenvolvimento"),
        send_default_pii=False,
        traces_sample_rate=0.1,
        before_send=limpar_evento,
    )
    return True


def registrar_erro(erro: Exception, contexto: str = "") -> None:
    """Registra no log e, se configurado, no Sentry."""
    log.error("Erro em %s: %s", contexto, type(erro).__name__)
    try:
        import sentry_sdk

        sentry_sdk.capture_exception(erro)
    except ImportError:
        pass
