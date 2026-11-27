"""
E-mails com Resend.

Regra de privacidade: o e-mail NUNCA leva dados de saúde do paciente.
Ele só avisa que existe um caso novo e pede para o profissional
entrar no painel (onde precisa estar logado).
"""

import logging

import httpx

from src import config

URL_RESEND = "https://api.resend.com/emails"
log = logging.getLogger("clinica.email")


def montar_alerta_caso(caso_id: int, prioridade: str, departamento: str) -> dict:
    return {
        "assunto": f"[{prioridade.upper()}] Novo caso no {departamento} - protocolo #{caso_id}",
        "html": (
            f"<p>Há um novo caso com prioridade <strong>{prioridade}</strong> "
            f"no departamento <strong>{departamento}</strong>.</p>"
            f"<p>Protocolo: #{caso_id}. Acesse o painel para ver os detalhes.</p>"
        ),
    }


def enviar_email(para: list[str], assunto: str, html: str, cliente_http=None) -> bool:
    """Envia um e-mail. Devolve True se deu certo. Nunca derruba o sistema."""
    chave = config.obter("RESEND_API_KEY")
    remetente = config.obter("EMAIL_REMETENTE")
    if not chave or not remetente or not para:
        log.info("E-mail não enviado: Resend não configurado ou sem destinatário")
        return False

    http = cliente_http or httpx.Client(timeout=10.0)
    try:
        resposta = http.post(
            URL_RESEND,
            headers={"Authorization": f"Bearer {chave}"},
            json={"from": remetente, "to": para, "subject": assunto, "html": html},
        )
        return resposta.status_code < 400
    except httpx.HTTPError:
        log.warning("Falha ao enviar e-mail pelo Resend")
        return False
