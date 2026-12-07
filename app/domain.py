"""Vocabulário do domínio: serviços, etapas do funil, prioridades e tipos de fonte.

Os códigos são estáveis (usados no banco e na API); os rótulos são para a interface.
"""
from enum import StrEnum


class Servico(StrEnum):
    CARTEIRA = "carteira"
    PLANEJAMENTO = "planejamento"
    PREVIDENCIA = "previdencia"
    PROTECAO = "protecao"
    IMOVEIS_AUTOS = "imoveis_autos"
    CONSORCIO = "consorcio"
    ORGANIZACAO = "organizacao"
    EMPRESARIAL = "empresarial"


SERVICOS_LABEL = {
    Servico.CARTEIRA: "Assessoria e construção/revisão de carteira",
    Servico.PLANEJAMENTO: "Planejamento financeiro e patrimonial",
    Servico.PREVIDENCIA: "Previdência privada e longo prazo",
    Servico.PROTECAO: "Proteção patrimonial e familiar",
    Servico.IMOVEIS_AUTOS: "Estratégia para aquisição de imóveis e automóveis",
    Servico.CONSORCIO: "Consórcios",
    Servico.ORGANIZACAO: "Organização financeira para objetivos",
    Servico.EMPRESARIAL: "Gestão de caixa e investimentos da empresa",
}


class Etapa(StrEnum):
    IDENTIFICADA = "identificada"
    EM_PESQUISA = "em_pesquisa"
    PRONTA = "pronta_para_abordagem"
    CONTATO = "contato_iniciado"
    RELACIONAMENTO = "em_relacionamento"
    REUNIAO = "reuniao_agendada"
    CLIENTE = "cliente"
    DESCARTADA = "descartada"


ETAPAS_LABEL = {
    Etapa.IDENTIFICADA: "Identificada",
    Etapa.EM_PESQUISA: "Em pesquisa",
    Etapa.PRONTA: "Pronta para abordagem",
    Etapa.CONTATO: "Contato iniciado",
    Etapa.RELACIONAMENTO: "Em relacionamento",
    Etapa.REUNIAO: "Reunião agendada",
    Etapa.CLIENTE: "Cliente",
    Etapa.DESCARTADA: "Descartada",
}

ETAPAS_ATIVAS = [e for e in Etapa if e not in (Etapa.CLIENTE, Etapa.DESCARTADA)]


class Nivel(StrEnum):
    ALTA = "alta"
    MEDIA = "media"
    BAIXA = "baixa"


NIVEL_LABEL = {Nivel.ALTA: "Alta", Nivel.MEDIA: "Média", Nivel.BAIXA: "Baixa"}


class TipoFonte(StrEnum):
    MANUAL = "manual"
    CNPJ = "cnpj"
    NOTICIA = "noticia"
    DIARIO_OFICIAL = "diario_oficial"
    EVENTO = "evento"
    INSTAGRAM = "instagram"
    LINKEDIN = "linkedin"
    FACEBOOK = "facebook"
    SITE = "site"
    INDICACAO = "indicacao"


FONTES_LABEL = {
    TipoFonte.MANUAL: "Cadastro manual",
    TipoFonte.CNPJ: "Dados abertos CNPJ (Receita Federal)",
    TipoFonte.NOTICIA: "Notícia",
    TipoFonte.DIARIO_OFICIAL: "Diário oficial",
    TipoFonte.EVENTO: "Evento",
    TipoFonte.INSTAGRAM: "Instagram",
    TipoFonte.LINKEDIN: "LinkedIn (registro manual)",
    TipoFonte.FACEBOOK: "Facebook (registro manual)",
    TipoFonte.SITE: "Site de empresa/organização",
    TipoFonte.INDICACAO: "Indicação",
}


class TipoTarefa(StrEnum):
    CONEXAO = "conexao"
    INTERACAO = "interacao"
    EVENTO = "evento"
    FOLLOW_UP = "follow_up"
    PESQUISA = "pesquisa"
    RELACIONAMENTO = "relacionamento"
    CONTEUDO = "conteudo"


TAREFAS_LABEL = {
    TipoTarefa.CONEXAO: "Estabelecer conexão",
    TipoTarefa.INTERACAO: "Interagir com publicação/contato",
    TipoTarefa.EVENTO: "Participar de evento",
    TipoTarefa.FOLLOW_UP: "Follow-up",
    TipoTarefa.PESQUISA: "Pesquisar/validar informação",
    TipoTarefa.RELACIONAMENTO: "Cultivar relacionamento",
    TipoTarefa.CONTEUDO: "Produzir/compartilhar conteúdo",
}


class StatusTarefa(StrEnum):
    PENDENTE = "pendente"
    FEITA = "feita"
    CANCELADA = "cancelada"


class StatusEvento(StrEnum):
    SUGERIDO = "sugerido"
    INTERESSE = "interesse"
    INSCRITO = "inscrito"
    PARTICIPOU = "participou"
    DESCARTADO = "descartado"
    ENCERRADO = "encerrado"  # a data passou sem decisão; fica oculto das listas


EVENTOS_LABEL = {
    StatusEvento.SUGERIDO: "Sugerido",
    StatusEvento.INTERESSE: "Tenho interesse",
    StatusEvento.INSCRITO: "Inscrito",
    StatusEvento.PARTICIPOU: "Participei",
    StatusEvento.DESCARTADO: "Descartado",
    StatusEvento.ENCERRADO: "Encerrado (data passou)",
}


class StatusAprovacao(StrEnum):
    PENDENTE = "pendente"
    APROVADA = "aprovada"
    REJEITADA = "rejeitada"
    EXECUTADA = "executada"


APROVACAO_LABEL = {
    StatusAprovacao.PENDENTE: "Aguardando sua aprovação",
    StatusAprovacao.APROVADA: "Aprovada (execute você mesmo)",
    StatusAprovacao.REJEITADA: "Rejeitada",
    StatusAprovacao.EXECUTADA: "Executada por você",
}


def label(mapping: dict, value) -> str:
    try:
        return mapping[type(next(iter(mapping)))(value)]
    except (ValueError, KeyError, StopIteration):
        return str(value or "")
