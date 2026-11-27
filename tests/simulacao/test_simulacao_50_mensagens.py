"""
SIMULAÇÃO: 50 pacientes pedindo atendimento.

Objetivo: provar que o sistema funciona e erra o mínimo possível,
mesmo quando a IA falha ou classifica errado.

Cenários:
1. IA perfeita (base de comparação)
2. IA instável: falhas, respostas quebradas e classificações erradas
3. IA totalmente fora do ar
4. Pronto atendimento superlotado
5. As 50 mensagens pela API, como no uso real
6. (Opcional) IA REAL do Claude, para medir a acurácia de verdade
"""

import json
import os

import pytest
from fastapi.testclient import TestClient

from src import app as modulo_app
from src.ia import TriagemIA
from src.repositorio import RepositorioMemoria
from src.servicos import Servicos
from src.triagem import detectar_sinais_alarme, ordem_prioridade
from tests.apoio import CHAVE_INDICE_TESTE, CHAVE_TESTE, SEGREDO_TESTE, SENHA_FORTE, ClienteFalso, Resposta
from tests.simulacao.mensagens import MENSAGENS

GABARITO = {item["mensagem"]: item for item in MENSAGENS}


class IASimulada(ClienteFalso):
    """Imita o Claude respondendo com base no gabarito, com defeitos de propósito.

    - falhas: posições em que a IA "cai" (timeout)
    - quebradas: posições em que a IA devolve texto que não é JSON
    - erradas: posições em que a IA classifica como AZUL (o pior erro possível)
    """

    def __init__(self, falhas=(), quebradas=(), erradas=()):
        super().__init__()
        self.falhas, self.quebradas, self.erradas = set(falhas), set(quebradas), set(erradas)
        self.posicao = {item["mensagem"]: i for i, item in enumerate(MENSAGENS)}

    def responder(self, mensagem):
        i = self.posicao[mensagem]
        if i in self.falhas:
            raise TimeoutError("IA não respondeu")
        if i in self.quebradas:
            return Resposta("Desculpe, não consegui entender.")
        esperado = GABARITO[mensagem]
        prioridade = "azul" if i in self.erradas else esperado["prioridade"]
        return Resposta(json.dumps({
            "categoria": esperado["categorias"][0], "prioridade": prioridade,
            "motivo": mensagem[:60], "resposta_paciente": "Recebemos sua solicitação.",
        }))


def novo_sistema(cliente_ia):
    return Servicos(RepositorioMemoria(), CHAVE_TESTE, CHAVE_INDICE_TESTE, ia=TriagemIA(cliente=cliente_ia))


def enviar_todas(servicos):
    return [
        servicos.receber_mensagem(f"Paciente {i:02d}", f"8199999{i:04d}", item["mensagem"])
        for i, item in enumerate(MENSAGENS)
    ]


# =====================================================
# 0. O gabarito está coerente com a regra de sinais de alarme
# =====================================================

@pytest.mark.parametrize("item", MENSAGENS, ids=lambda item: item["mensagem"][:40])
def test_gabarito_bate_com_a_deteccao_de_alarme(item):
    detectado = detectar_sinais_alarme(item["mensagem"])
    assert (detectado is not None) is item["alarme"]
    if detectado:
        assert ordem_prioridade(detectado) <= ordem_prioridade(item["prioridade"])


# =====================================================
# 1. IA perfeita
# =====================================================

def test_ia_perfeita_classifica_as_50_corretamente():
    servicos = novo_sistema(IASimulada())
    resultados = enviar_todas(servicos)

    assert [r["protocolo"] for r in resultados] == list(range(1, 51))
    for item, resultado in zip(MENSAGENS, resultados):
        caso = servicos.obter_caso(resultado["protocolo"])
        assert caso["prioridade"] == item["prioridade"], item["mensagem"]
        assert caso["categoria"] in item["categorias"], item["mensagem"]


# =====================================================
# 2. IA instável (o cenário mais importante)
# =====================================================

FALHAS = {i for i in range(50) if i % 10 == 3}       # 5 quedas
QUEBRADAS = {5, 22, 39}                              # 3 respostas sem JSON
ERRADAS = {i for i in range(50) if i % 9 == 0} - FALHAS - QUEBRADAS   # 6 classificações erradas


@pytest.fixture(scope="module")
def simulacao_instavel():
    servicos = novo_sistema(IASimulada(FALHAS, QUEBRADAS, ERRADAS))
    return servicos, enviar_todas(servicos)


def test_nenhuma_mensagem_se_perde(simulacao_instavel):
    servicos, resultados = simulacao_instavel
    assert len(servicos.repo.listar("casos")) == 50
    assert len({r["protocolo"] for r in resultados}) == 50
    for i, item in enumerate(MENSAGENS):
        assert servicos.obter_caso(i + 1)["mensagem"] == item["mensagem"]


def test_falhas_da_ia_ficam_para_triagem_manual(simulacao_instavel):
    servicos, resultados = simulacao_instavel
    pendentes = {r["protocolo"] - 1 for r in resultados if r["status"] == "aguardando_triagem_manual"}
    assert pendentes == FALHAS | QUEBRADAS
    assert len(servicos.listar_pendentes()) == 8


def test_nenhum_caso_grave_fica_com_prioridade_baixa(simulacao_instavel):
    """Mesmo com a IA errando ou fora do ar, quem tem sinal de alarme
    fica no mínimo laranja e recebe a orientação de ligar 192."""
    servicos, resultados = simulacao_instavel
    for i, item in enumerate(MENSAGENS):
        if not item["alarme"]:
            continue
        caso = servicos.obter_caso(i + 1)
        assert caso["prioridade"] in ("vermelho", "laranja"), item["mensagem"]
        assert ordem_prioridade(caso["prioridade"]) <= ordem_prioridade(item["prioridade"])
        assert "192" in resultados[i]["resposta"]


def test_erros_da_ia_sem_sinal_de_alarme_sao_registrados(simulacao_instavel):
    """Limitação conhecida: sem sinal de alarme, um erro da IA passa.
    O teste deixa isso explícito (e o profissional pode corrigir no painel)."""
    servicos, _ = simulacao_instavel
    passaram = [i for i in ERRADAS if not MENSAGENS[i]["alarme"] and MENSAGENS[i]["prioridade"] != "azul"]
    for i in passaram:
        assert servicos.obter_caso(i + 1)["prioridade"] == "azul"


def test_fila_comeca_pelos_casos_mais_graves(simulacao_instavel):
    servicos, _ = simulacao_instavel
    fila = servicos.listar_fila()
    primeiros = [c["prioridade"] for c in fila[:6]]
    assert primeiros == ["vermelho"] * 6
    ordens = [ordem_prioridade(c["prioridade"]) if c["prioridade"] else 2.5 for c in fila]
    assert ordens == sorted(ordens)


def test_profissional_recupera_e_classifica_os_pendentes():
    servicos = novo_sistema(IASimulada(FALHAS, QUEBRADAS))
    enviar_todas(servicos)
    for caso in servicos.listar_pendentes():
        esperado = GABARITO[caso["mensagem"]]
        servicos.triagem_manual(caso["id"], esperado["categorias"][0], esperado["prioridade"], "Triagem manual", 1)
    assert servicos.listar_pendentes() == []


def test_quando_a_ia_volta_os_pendentes_sao_reprocessados():
    servicos = novo_sistema(IASimulada(FALHAS, QUEBRADAS))
    enviar_todas(servicos)
    servicos.ia = TriagemIA(cliente=IASimulada())     # IA voltou ao normal
    assert servicos.reprocessar_pendentes() == {"reprocessados": 8, "continuam_pendentes": 0}


# =====================================================
# 3. IA totalmente fora do ar
# =====================================================

def test_ia_fora_do_ar_todas_guardadas_e_graves_priorizadas():
    servicos = novo_sistema(IASimulada(falhas=range(50)))
    resultados = enviar_todas(servicos)

    assert all(r["status"] == "aguardando_triagem_manual" for r in resultados)
    for i, item in enumerate(MENSAGENS):
        caso = servicos.obter_caso(i + 1)
        if item["alarme"]:
            assert caso["prioridade"] in ("vermelho", "laranja")
        else:
            assert caso["prioridade"] is None
    # Os casos com alarme vêm primeiro na fila, mesmo sem IA
    assert all(c["prioridade"] for c in servicos.listar_fila()[:14])


# =====================================================
# 4. Pronto atendimento superlotado
# =====================================================

def test_superlotacao_libera_o_pa_para_quem_precisa():
    servicos = novo_sistema(IASimulada())
    servicos.atualizar_lotacao(48, 50)    # 96%
    resultados = enviar_todas(servicos)

    for item, resultado in zip(MENSAGENS, resultados):
        if item["prioridade"] in ("verde", "azul"):
            assert resultado["encaminhamento"] == "agendamento_eletivo", item["mensagem"]
        else:
            assert resultado["encaminhamento"] == "pronto_atendimento", item["mensagem"]

    eletivos = sum(r["encaminhamento"] == "agendamento_eletivo" for r in resultados)
    assert eletivos == 26     # 14 verdes + 12 azuis saíram da fila do PA


# =====================================================
# 5. As 50 mensagens pela API (como no uso real)
# =====================================================

def test_50_mensagens_pela_api():
    servicos = novo_sistema(IASimulada(FALHAS, QUEBRADAS, ERRADAS))
    servicos.garantir_admin("Ana Administradora", "admin@clinica.com", SENHA_FORTE)
    modulo_app.estado.servicos = servicos
    modulo_app.estado.segredo_sessao = SEGREDO_TESTE
    try:
        paciente = TestClient(modulo_app.app)
        for i, item in enumerate(MENSAGENS):
            resposta = paciente.post("/api/mensagens", json={
                "nome": f"Paciente {i:02d}", "contato": f"8199999{i:04d}", "mensagem": item["mensagem"],
            })
            assert resposta.status_code == 201, item["mensagem"]

        admin = TestClient(modulo_app.app)
        admin.post("/login", data={"email": "admin@clinica.com", "senha": SENHA_FORTE})
        fila = admin.get("/api/fila").json()
        assert len(fila) == 50
        assert fila[0]["prioridade"] == "vermelho"
    finally:
        modulo_app.estado.servicos = None


# =====================================================
# 6. IA REAL (opcional: gasta créditos da API)
#    Rodar: RODAR_IA_REAL=1 ANTHROPIC_API_KEY=... pytest -m ia_real -s
# =====================================================

@pytest.mark.ia_real
@pytest.mark.skipif(
    not (os.environ.get("RODAR_IA_REAL") == "1" and os.environ.get("ANTHROPIC_API_KEY")),
    reason="IA real desligada (defina RODAR_IA_REAL=1 e ANTHROPIC_API_KEY)",
)
def test_ia_real_com_50_mensagens():
    servicos = Servicos(RepositorioMemoria(), CHAVE_TESTE, CHAVE_INDICE_TESTE, ia=TriagemIA())
    resultados = enviar_todas(servicos)

    acertos_categoria = acertos_prioridade = subtriagem = 0
    falhas = 0
    linhas = []
    for i, (item, resultado) in enumerate(zip(MENSAGENS, resultados)):
        caso = servicos.obter_caso(resultado["protocolo"])
        if caso["prioridade"] is None:
            falhas += 1
            linhas.append(f"{i + 1:02d} FALHA DA IA  | {item['mensagem'][:50]}")
            continue
        acertos_categoria += caso["categoria"] in item["categorias"]
        acertos_prioridade += caso["prioridade"] == item["prioridade"]
        # subtriagem grave: classificou 2 ou mais níveis abaixo do esperado
        if ordem_prioridade(caso["prioridade"]) - ordem_prioridade(item["prioridade"]) >= 2:
            subtriagem += 1
        linhas.append(f"{i + 1:02d} {caso['prioridade']:<8} (esperado {item['prioridade']:<8}) | {item['mensagem'][:50]}")

    respondidas = 50 - falhas
    print("\n".join(linhas))
    print(f"\nRespondidas: {respondidas}/50 | Categoria: {acertos_categoria}/{respondidas} | "
          f"Prioridade exata: {acertos_prioridade}/{respondidas} | Subtriagem grave: {subtriagem}")

    assert falhas <= 2, "A IA falhou em mais de 2 mensagens"
    assert acertos_categoria / respondidas >= 0.80
    assert acertos_prioridade / respondidas >= 0.60
    assert subtriagem == 0, "A IA rebaixou algum caso em 2 níveis ou mais"
    for i, item in enumerate(MENSAGENS):
        if item["alarme"]:
            assert servicos.obter_caso(i + 1)["prioridade"] in ("vermelho", "laranja")
