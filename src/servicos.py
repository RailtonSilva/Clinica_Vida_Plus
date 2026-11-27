"""
Serviços: juntam regras, IA, criptografia e banco.

O app (rotas) só chama os métodos daqui. Toda criptografia acontece
nesta camada: o repositório recebe e devolve dados já criptografados.
"""

import re
from datetime import datetime, timedelta, timezone

from src.ia import MENSAGEM_EMERGENCIA, IAIndisponivel, TriagemIA, resposta_segura
from src.monitoramento import registrar_erro
from src.notificacoes import enviar_email, montar_alerta_caso
from src.regras import (
    aplicar_desconto_idade,
    calcular_multa_cancelamento,
    calcular_valor_consulta,
    validar_horario,
    validar_idade,
    validar_nome_paciente,
)
from src.seguranca import Criptografia, gerar_hash_senha, indice_cego, validar_forca_senha, verificar_senha
from src.triagem import (
    CATEGORIAS,
    PRIORIDADES,
    ENCAMINHAMENTO_ELETIVO,
    ENCAMINHAMENTO_PA,
    aplicar_regra_seguranca,
    calcular_lotacao,
    decidir_encaminhamento,
    detectar_sinais_alarme,
    estimar_espera,
    ordenar_fila,
    validar_classificacao,
    validar_mensagem,
)

STATUS_TRIADO = "triado"
STATUS_PENDENTE = "aguardando_triagem_manual"
STATUS_EM_ATENDIMENTO = "em_atendimento"
STATUS_CONCLUIDO = "concluido"
STATUS_ATIVOS = (STATUS_TRIADO, STATUS_PENDENTE, STATUS_EM_ATENDIMENTO)

MAX_TENTATIVAS_LOGIN = 5
MINUTOS_BLOQUEIO = 15
LOTACAO_PADRAO = {"ocupados": 0, "capacidade": 50}

RESPOSTA_PENDENTE = (
    "Recebemos sua solicitação. Nosso sistema automático está temporariamente "
    "indisponível, mas sua mensagem foi guardada e um profissional vai analisá-la em breve."
)
AVISO_ELETIVO = (
    " No momento o pronto atendimento está com alta demanda. Como o seu caso não "
    "parece urgente, vamos entrar em contato para agendar uma consulta."
)

CAMPOS_CIFRADOS_CASO = ("nome", "contato", "mensagem", "motivo", "resposta")


class ErroAutenticacao(Exception):
    pass


class NaoEncontrado(Exception):
    pass


def validar_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email) or len(email) > 120:
        raise ValueError("E-mail inválido")
    return email


def validar_contato(contato: str) -> str:
    contato = (contato or "").strip()
    if len(contato) < 8 or len(contato) > 120:
        raise ValueError("Informe um telefone ou e-mail para contato")
    return contato


class Servicos:
    def __init__(self, repo, chave_cripto: str, chave_indice: str, ia=None, relogio=None):
        self.repo = repo
        self.cripto = Criptografia(chave_cripto)
        self.chave_indice = chave_indice
        self.ia = ia or TriagemIA()
        self.relogio = relogio or (lambda: datetime.now(timezone.utc))

    # =====================================================
    # Lotação do pronto atendimento
    # =====================================================

    def obter_lotacao(self) -> dict:
        dados = self.repo.obter_configuracao("lotacao_pa", LOTACAO_PADRAO)
        return dict(dados, **calcular_lotacao(dados["ocupados"], dados["capacidade"]))

    def atualizar_lotacao(self, ocupados: int, capacidade: int) -> dict:
        calcular_lotacao(ocupados, capacidade)  # valida antes de salvar
        self.repo.salvar_configuracao("lotacao_pa", {"ocupados": ocupados, "capacidade": capacidade})
        return self.obter_lotacao()

    # =====================================================
    # Casos (mensagens dos pacientes)
    # =====================================================

    def _cifrar_caso(self, dados: dict) -> dict:
        return {
            (f"{c}_cifrado" if c in CAMPOS_CIFRADOS_CASO else c): (
                self.cripto.criptografar(v) if c in CAMPOS_CIFRADOS_CASO else v
            )
            for c, v in dados.items()
        }

    def _abrir_caso(self, registro: dict) -> dict:
        caso = {k: v for k, v in registro.items() if not k.endswith("_cifrado")}
        for campo in CAMPOS_CIFRADOS_CASO:
            caso[campo] = self.cripto.descriptografar(registro.get(f"{campo}_cifrado"))
        return caso

    def receber_mensagem(self, nome: str, contato: str, mensagem: str) -> dict:
        nome = validar_nome_paciente(nome)
        contato = validar_contato(contato)
        mensagem = validar_mensagem(mensagem)
        lotacao = self.obter_lotacao()

        try:
            classificacao = aplicar_regra_seguranca(self.ia.classificar(mensagem), mensagem)
            status, origem = STATUS_TRIADO, getattr(self.ia, "origem", "ia")
            resposta = resposta_segura(classificacao)
        except IAIndisponivel as erro:
            # A IA parou: guardamos tudo para triagem manual.
            registrar_erro(erro, "triagem_ia")
            alarme = detectar_sinais_alarme(mensagem)
            status = STATUS_PENDENTE
            if alarme:
                origem = "regra_seguranca"
                classificacao = {
                    "categoria": "emergencia", "prioridade": alarme,
                    "departamento": CATEGORIAS["emergencia"],
                    "motivo": "Sinal de alarme detectado (IA indisponível)",
                    "elevada_por_regra": True,
                }
                resposta = MENSAGEM_EMERGENCIA
            else:
                origem = None
                classificacao = {
                    "categoria": None, "prioridade": None, "departamento": None,
                    "motivo": None, "elevada_por_regra": False,
                }
                resposta = RESPOSTA_PENDENTE

        if classificacao["prioridade"]:
            encaminhamento = decidir_encaminhamento(classificacao["prioridade"], lotacao["nivel"])
        else:
            encaminhamento = ENCAMINHAMENTO_PA
        if encaminhamento == ENCAMINHAMENTO_ELETIVO:
            resposta += AVISO_ELETIVO

        registro = self.repo.inserir("casos", self._cifrar_caso({
            "nome": nome,
            "contato": contato,
            "mensagem": mensagem,
            "motivo": classificacao["motivo"],
            "resposta": resposta,
            "categoria": classificacao["categoria"],
            "prioridade": classificacao["prioridade"],
            "departamento": classificacao["departamento"],
            "elevada_por_regra": classificacao["elevada_por_regra"],
            "origem_triagem": origem,
            "status": status,
            "encaminhamento": encaminhamento,
            "criado_em": self.relogio().isoformat(),
        }))

        if classificacao["prioridade"] in ("vermelho", "laranja"):
            self._avisar_equipe(registro["id"], classificacao["prioridade"], classificacao["departamento"])

        return {
            "protocolo": registro["id"],
            "status": status,
            "encaminhamento": encaminhamento,
            "resposta": resposta,
        }

    def _avisar_equipe(self, caso_id: int, prioridade: str, departamento: str) -> None:
        try:
            emails = [
                u["email"] for u in self.listar_usuarios()
                if u["aprovado"] and u["ativo"] and u.get("departamento") in (departamento, None)
            ]
            alerta = montar_alerta_caso(caso_id, prioridade, departamento)
            enviar_email(emails, alerta["assunto"], alerta["html"])
        except Exception as erro:  # aviso por e-mail nunca pode impedir o registro
            registrar_erro(erro, "aviso_equipe")

    def obter_caso(self, caso_id: int) -> dict:
        registro = self.repo.obter("casos", caso_id)
        if not registro:
            raise NaoEncontrado("Caso não encontrado")
        return self._abrir_caso(registro)

    def listar_fila(self, departamento: str | None = None) -> list[dict]:
        nivel = self.obter_lotacao()["nivel"]
        casos = [
            self._abrir_caso(r) for r in self.repo.listar("casos")
            if r["status"] in STATUS_ATIVOS
        ]
        if departamento:
            # Casos sem triagem aparecem para todos os departamentos
            casos = [c for c in casos if c["departamento"] in (departamento, None)]

        fila = ordenar_fila(casos)
        posicao_por_departamento = {}
        for posicao, caso in enumerate(fila, start=1):
            caso["posicao"] = posicao
            # A espera é calculada dentro do departamento (cada um tem sua equipe)
            departamento = caso["departamento"] or "sem_triagem"
            posicao_por_departamento[departamento] = posicao_por_departamento.get(departamento, 0) + 1
            caso["posicao_departamento"] = posicao_por_departamento[departamento]
            if caso["prioridade"]:
                espera = estimar_espera(caso["posicao_departamento"], caso["prioridade"], nivel)
                caso["espera_estimada_min"] = espera
                caso["acima_do_tempo_alvo"] = espera > PRIORIDADES[caso["prioridade"]][2]
            else:
                caso["espera_estimada_min"] = None
                caso["acima_do_tempo_alvo"] = False
        return fila

    def listar_pendentes(self) -> list[dict]:
        return [self._abrir_caso(r) for r in self.repo.listar("casos", status=STATUS_PENDENTE)]

    def triagem_manual(self, caso_id: int, categoria: str, prioridade: str, motivo: str, profissional_id: int) -> dict:
        self.obter_caso(caso_id)
        classificacao = validar_classificacao(
            {"categoria": categoria, "prioridade": prioridade, "motivo": motivo}
        )
        self.repo.atualizar("casos", caso_id, {
            "categoria": classificacao["categoria"],
            "prioridade": classificacao["prioridade"],
            "departamento": classificacao["departamento"],
            "motivo_cifrado": self.cripto.criptografar(classificacao["motivo"]),
            "status": STATUS_TRIADO,
            "origem_triagem": "manual",
            "triado_por": profissional_id,
        })
        return self.obter_caso(caso_id)

    def alterar_status(self, caso_id: int, status: str) -> dict:
        if status not in (STATUS_EM_ATENDIMENTO, STATUS_CONCLUIDO):
            raise ValueError("Status inválido")
        caso = self.obter_caso(caso_id)
        if caso["status"] == STATUS_PENDENTE:
            raise ValueError("Faça a triagem manual antes de atender")
        self.repo.atualizar("casos", caso_id, {"status": status})
        return self.obter_caso(caso_id)

    def reprocessar_pendentes(self) -> dict:
        """Quando a IA volta, tenta classificar os casos que ficaram pendentes."""
        resultado = {"reprocessados": 0, "continuam_pendentes": 0}
        for caso in self.listar_pendentes():
            try:
                classificacao = aplicar_regra_seguranca(
                    self.ia.classificar(caso["mensagem"]), caso["mensagem"]
                )
            except IAIndisponivel:
                resultado["continuam_pendentes"] += 1
                continue
            self.repo.atualizar("casos", caso["id"], {
                "categoria": classificacao["categoria"],
                "prioridade": classificacao["prioridade"],
                "departamento": classificacao["departamento"],
                "elevada_por_regra": classificacao["elevada_por_regra"],
                "motivo_cifrado": self.cripto.criptografar(classificacao["motivo"]),
                "status": STATUS_TRIADO,
                "origem_triagem": "ia_reprocessamento",
            })
            resultado["reprocessados"] += 1
        return resultado

    # =====================================================
    # Usuários (acesso liberado pelo administrador)
    # =====================================================

    def _abrir_usuario(self, registro: dict) -> dict:
        return {
            "id": registro["id"],
            "nome": self.cripto.descriptografar(registro["nome_cifrado"]),
            "email": self.cripto.descriptografar(registro["email_cifrado"]),
            "papel": registro["papel"],
            "departamento": registro.get("departamento"),
            "aprovado": registro["aprovado"],
            "ativo": registro["ativo"],
            "criado_em": registro.get("criado_em"),
        }

    def _buscar_por_email(self, email: str) -> dict | None:
        indice = indice_cego(email, self.chave_indice)
        encontrados = self.repo.listar("usuarios", email_indice=indice)
        return encontrados[0] if encontrados else None

    def solicitar_cadastro(self, nome: str, email: str, senha: str, departamento: str) -> dict:
        nome = validar_nome_paciente(nome)
        email = validar_email(email)
        validar_forca_senha(senha)
        if departamento not in CATEGORIAS.values():
            raise ValueError("Departamento inválido")
        if self._buscar_por_email(email):
            raise ValueError("Já existe um cadastro com este e-mail")

        registro = self.repo.inserir("usuarios", {
            "nome_cifrado": self.cripto.criptografar(nome),
            "email_cifrado": self.cripto.criptografar(email),
            "email_indice": indice_cego(email, self.chave_indice),
            "senha_hash": gerar_hash_senha(senha),
            "papel": "profissional",
            "departamento": departamento,
            "aprovado": False,
            "ativo": True,
            "tentativas_falhas": 0,
            "bloqueado_ate": None,
        })
        return self._abrir_usuario(registro)

    def garantir_admin(self, nome: str, email: str, senha: str) -> dict | None:
        """Cria o primeiro administrador, se ainda não houver nenhum."""
        if self.repo.listar("usuarios", papel="admin"):
            return None
        validar_forca_senha(senha)
        email = validar_email(email)
        registro = self.repo.inserir("usuarios", {
            "nome_cifrado": self.cripto.criptografar(validar_nome_paciente(nome)),
            "email_cifrado": self.cripto.criptografar(email),
            "email_indice": indice_cego(email, self.chave_indice),
            "senha_hash": gerar_hash_senha(senha),
            "papel": "admin",
            "departamento": None,
            "aprovado": True,
            "ativo": True,
            "tentativas_falhas": 0,
            "bloqueado_ate": None,
        })
        return self._abrir_usuario(registro)

    def garantir_demo(self, nome: str, email: str, senha: str) -> dict | None:
        """Cria a conta de demonstração, se ainda não existir.

        É um profissional SEM departamento: enxerga todos os departamentos
        (para quem visita a demo ver a fila completa), mas não tem nenhum
        poder de administrador. O cadastro e a aprovação normais sempre
        exigem um departamento, então só esta conta fica assim.
        """
        validar_forca_senha(senha)
        email = validar_email(email)
        if self._buscar_por_email(email):
            return None
        registro = self.repo.inserir("usuarios", {
            "nome_cifrado": self.cripto.criptografar(validar_nome_paciente(nome)),
            "email_cifrado": self.cripto.criptografar(email),
            "email_indice": indice_cego(email, self.chave_indice),
            "senha_hash": gerar_hash_senha(senha),
            "papel": "profissional",
            "departamento": None,
            "aprovado": True,
            "ativo": True,
            "tentativas_falhas": 0,
            "bloqueado_ate": None,
        })
        return self._abrir_usuario(registro)

    def autenticar(self, email: str, senha: str) -> dict:
        erro_padrao = ErroAutenticacao("E-mail ou senha incorretos")
        try:
            email = validar_email(email)
        except ValueError:
            raise erro_padrao

        registro = self._buscar_por_email(email)
        if not registro:
            raise erro_padrao

        agora = self.relogio()
        bloqueio = registro.get("bloqueado_ate")
        if bloqueio and datetime.fromisoformat(bloqueio) > agora:
            raise ErroAutenticacao("Conta bloqueada por excesso de tentativas. Tente mais tarde.")

        if not verificar_senha(senha, registro["senha_hash"]):
            tentativas = registro.get("tentativas_falhas", 0) + 1
            campos = {"tentativas_falhas": tentativas}
            if tentativas >= MAX_TENTATIVAS_LOGIN:
                campos = {
                    "tentativas_falhas": 0,
                    "bloqueado_ate": (agora + timedelta(minutes=MINUTOS_BLOQUEIO)).isoformat(),
                }
            self.repo.atualizar("usuarios", registro["id"], campos)
            raise erro_padrao

        if not registro["ativo"]:
            raise ErroAutenticacao("Acesso revogado pelo administrador")
        if not registro["aprovado"]:
            raise ErroAutenticacao("Cadastro aguardando aprovação do administrador")

        self.repo.atualizar("usuarios", registro["id"], {"tentativas_falhas": 0, "bloqueado_ate": None})
        return self._abrir_usuario(registro)

    def obter_usuario(self, usuario_id: int) -> dict | None:
        registro = self.repo.obter("usuarios", usuario_id)
        return self._abrir_usuario(registro) if registro else None

    def listar_usuarios(self) -> list[dict]:
        return [self._abrir_usuario(r) for r in self.repo.listar("usuarios")]

    def aprovar_usuario(self, usuario_id: int, papel: str, departamento: str | None) -> dict:
        if not self.repo.obter("usuarios", usuario_id):
            raise NaoEncontrado("Usuário não encontrado")
        if papel not in ("admin", "profissional"):
            raise ValueError("Papel inválido")
        if papel == "profissional" and departamento not in CATEGORIAS.values():
            raise ValueError("Departamento inválido")
        self.repo.atualizar("usuarios", usuario_id, {
            "aprovado": True, "ativo": True, "papel": papel,
            "departamento": departamento if papel == "profissional" else None,
        })
        usuario = self.obter_usuario(usuario_id)
        enviar_email(
            [usuario["email"]], "Seu acesso à Clínica foi liberado",
            "<p>Seu acesso ao painel da clínica foi aprovado pelo administrador.</p>",
        )
        return usuario

    def revogar_usuario(self, usuario_id: int, admin_id: int) -> dict:
        if usuario_id == admin_id:
            raise ValueError("Você não pode revogar o seu próprio acesso")
        if not self.repo.obter("usuarios", usuario_id):
            raise NaoEncontrado("Usuário não encontrado")
        self.repo.atualizar("usuarios", usuario_id, {"ativo": False})
        return self.obter_usuario(usuario_id)

    # =====================================================
    # Agendamentos (regras originais do projeto)
    # =====================================================

    def _abrir_agendamento(self, registro: dict) -> dict:
        agendamento = {k: v for k, v in registro.items() if k != "paciente_cifrado"}
        agendamento["paciente"] = self.cripto.descriptografar(registro["paciente_cifrado"])
        agendamento.pop("criado_em", None)
        return agendamento

    def criar_agendamento(self, paciente, idade, especialidade, horario, tem_convenio) -> dict:
        paciente = validar_nome_paciente(paciente)
        idade = validar_idade(idade)
        horario = validar_horario(horario)
        valor_base = calcular_valor_consulta(especialidade, tem_convenio)
        valor_final = aplicar_desconto_idade(valor_base, idade)

        if self.repo.listar("agendamentos", horario=horario, especialidade=especialidade):
            raise ValueError("Horário já ocupado")

        registro = self.repo.inserir("agendamentos", {
            "paciente_cifrado": self.cripto.criptografar(paciente),
            "idade": idade,
            "especialidade": especialidade,
            "horario": horario,
            "tem_convenio": tem_convenio,
            "valor_base": valor_base,
            "valor_final": valor_final,
        })
        return self._abrir_agendamento(registro)

    def listar_agendamentos(self) -> list[dict]:
        return [self._abrir_agendamento(r) for r in self.repo.listar("agendamentos")]

    def obter_agendamento(self, agendamento_id: int) -> dict:
        registro = self.repo.obter("agendamentos", agendamento_id)
        if not registro:
            raise NaoEncontrado("Agendamento não encontrado")
        return self._abrir_agendamento(registro)

    def cancelar_agendamento(self, agendamento_id: int, horas_antecedencia: float) -> dict:
        agendamento = self.obter_agendamento(agendamento_id)
        multa = calcular_multa_cancelamento(agendamento["valor_final"], horas_antecedencia)
        self.repo.remover("agendamentos", agendamento_id)
        return {"mensagem": "Agendamento cancelado", "id": agendamento_id, "multa": multa}
