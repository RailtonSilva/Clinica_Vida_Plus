"""
Ferramentas compartilhadas pelos testes.

Aqui ficam as "IAs falsas": elas imitam o cliente da Anthropic,
então o código real (TriagemIA) é testado de verdade, sem gastar
chamadas pagas nem depender da internet.
"""

import base64
import json

CHAVE_TESTE = base64.urlsafe_b64encode(b"k" * 32).decode()
CHAVE_INDICE_TESTE = base64.urlsafe_b64encode(b"i" * 32).decode()
SEGREDO_TESTE = "segredo-de-sessao-so-para-testes"
SENHA_FORTE = "Senha@Forte123"


class Bloco:
    def __init__(self, texto):
        self.type = "text"
        self.text = texto


class Resposta:
    def __init__(self, texto):
        self.content = [Bloco(texto)]


class _Mensagens:
    def __init__(self, dono):
        self.dono = dono

    def create(self, **kwargs):
        self.dono.chamadas.append(kwargs)
        return self.dono.responder(kwargs["messages"][0]["content"])


class ClienteFalso:
    """Imita anthropic.Anthropic(). Subclasses definem `responder`."""

    def __init__(self):
        self.chamadas = []
        self.messages = _Mensagens(self)

    def responder(self, mensagem):
        raise NotImplementedError


class ClienteFixo(ClienteFalso):
    """Sempre devolve a mesma classificação."""

    def __init__(self, categoria="clinico_geral", prioridade="verde", motivo="Sintomas leves",
                 resposta="Recebemos sua mensagem."):
        super().__init__()
        self.dados = {"categoria": categoria, "prioridade": prioridade,
                      "motivo": motivo, "resposta_paciente": resposta}

    def responder(self, mensagem):
        return Resposta(json.dumps(self.dados, ensure_ascii=False))


class ClienteTexto(ClienteFalso):
    """Devolve exatamente o texto informado (para testar respostas estranhas)."""

    def __init__(self, texto):
        super().__init__()
        self.texto = texto

    def responder(self, mensagem):
        return Resposta(self.texto)


class ClienteForaDoAr(ClienteFalso):
    """Simula a IA fora do ar (timeout, erro de rede...)."""

    def responder(self, mensagem):
        raise TimeoutError("A IA não respondeu a tempo")
