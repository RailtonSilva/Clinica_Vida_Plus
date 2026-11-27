"""
Classificador por regras: o MODO DEMONSTRAÇÃO, sem IA paga.

Usado quando não há ANTHROPIC_API_KEY. Classifica a mensagem por
palavras-chave e devolve o mesmo formato da IA, então o resto do
sistema funciona igual (fila, prioridade, departamento, encaminhamento).

É mais simples que uma IA: não entende contexto, gírias nem negações.
Por isso a tela e o README avisam que é um modo de demonstração.
"""

from src.triagem import CATEGORIAS, detectar_sinais_alarme, normalizar_texto

# Ordem importa: a primeira categoria encontrada vence (criança vem antes).
PALAVRAS_CATEGORIA = [
    ("pediatria", ["filho", "filha", "bebe", "crianca"]),
    ("cardiologia", ["coracao", "pressao", "palpitac", "cardiolog", "eletrocardiograma"]),
    ("dermatologia", ["pele", "mancha", "pinta", "espinha", "coceira", "cabelo",
                      "unha", "queimei", "bolha"]),
]

PALAVRAS_AMARELO = [
    "febre", "forte", "muito inchado", "nao consigo", "dor ao urinar", "diarreia",
    "vomito", "palpitac", "acelerado", "pressao esta", "se espalhando", "bolhas",
    "dor de ouvido",
]

PALAVRAS_AZUL = [
    "marcar", "agendar", "rotina", "check-up", "checkup", "renovar", "receita",
    "atestado", "retorno", "acompanhar", "acompanhamento", "resultados de exames",
    "vacinacao", "gostaria de saber", "avaliar",
]

RESPOSTA_PADRAO = "Recebemos sua solicitação. Nossa equipe vai entrar em contato em breve."
TAMANHO_MOTIVO = 80


def classificar_categoria(mensagem: str) -> str:
    texto = normalizar_texto(mensagem)
    for categoria, palavras in PALAVRAS_CATEGORIA:
        if any(palavra in texto for palavra in palavras):
            return categoria
    return "clinico_geral"


def classificar_prioridade(mensagem: str) -> str:
    """Alarme > urgente (amarelo) > rotina (azul) > o resto (verde)."""
    alarme = detectar_sinais_alarme(mensagem)
    if alarme:
        return alarme
    texto = normalizar_texto(mensagem)
    if any(palavra in texto for palavra in PALAVRAS_AMARELO):
        return "amarelo"
    if any(palavra in texto for palavra in PALAVRAS_AZUL):
        return "azul"
    return "verde"


def resumir_motivo(mensagem: str) -> str:
    texto = " ".join(mensagem.split())
    if len(texto) <= TAMANHO_MOTIVO:
        return texto
    return texto[: TAMANHO_MOTIVO - 1].rstrip() + "…"


class ClassificadorRegras:
    """Mesma interface da TriagemIA: classificar(mensagem) -> dict."""

    origem = "regras"

    def classificar(self, mensagem: str) -> dict:
        prioridade = classificar_prioridade(mensagem)
        categoria = "emergencia" if prioridade in ("vermelho", "laranja") else classificar_categoria(mensagem)
        return {
            "categoria": categoria,
            "prioridade": prioridade,
            "motivo": resumir_motivo(mensagem),
            "departamento": CATEGORIAS[categoria],
            "resposta_paciente": RESPOSTA_PADRAO,
        }
