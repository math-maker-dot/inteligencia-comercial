"""Motor de análise de oportunidades.

Duas camadas:
1. Regras (sempre ativas, sem custo): detectam *sinais profissionais públicos* no texto
   (abertura de empresa, expansão, mudança de cargo...), mapeiam para serviços como
   hipótese, calculam prioridade/confiança e montam uma abordagem contextualizada.
2. IA opcional (app.services.ia): se houver chave configurada, refina o texto da análise,
   sempre sob as mesmas regras de conformidade.

Princípios (contexto.md, seções 3, 7 e 8):
- Nunca presumir renda, patrimônio, perfil de investidor ou interesse financeiro.
- Usar apenas sinais profissionais/empresariais públicos; vida pessoal e familiar é ignorada.
- Separar fatos (trechos da fonte) de hipóteses (a validar em conversa).
- Abordagem consultiva e natural: reconhecer o fato, gerar valor, sem oferta de produto.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import Nivel, Servico, TipoFonte
from app.models import Oportunidade


def _norm(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt or "").encode("ascii", "ignore").decode()
    return txt.lower()


@dataclass(frozen=True)
class Sinal:
    codigo: str
    nome: str
    padroes: tuple[str, ...]
    peso: int  # força comercial do sinal (0-40)
    servicos: tuple[Servico, ...]
    hipotese: str
    gancho: str  # como reconhecer o fato na abordagem
    proxima_acao: str


SINAIS: tuple[Sinal, ...] = (
    Sinal(
        "abertura", "Abertura de empresa/negócio",
        (r"\binaugur", r"\babr(e|iu|imos|iram)\b", r"\babertura d[aoe]", r"\bnov[oa] (empresa|negocio|clinica|escritorio|loja|restaurante|consultorio)",
         r"\bcnpj aberto", r"\bempresa aberta", r"\bcomec(a|ou|amos) a funcionar", r"\bacaba(mos)? de abrir"),
        35,
        (Servico.EMPRESARIAL, Servico.ORGANIZACAO, Servico.PROTECAO),
        "Empresa em fase inicial costuma organizar caixa, separar finanças PF/PJ e pensar em proteção dos sócios — validar se há interesse.",
        "parabenizar pela abertura e se colocar como contato local do ecossistema empreendedor",
        "Interagir com a publicação/notícia e enviar mensagem de parabéns, sem oferta.",
    ),
    Sinal(
        "expansao", "Expansão / nova unidade / investimento",
        (r"\bexpans", r"\bnova (unidade|filial|sede|fabrica|planta)", r"\bsegunda unidade", r"\bampli(a|ou|acao|ando)",
         r"\binvest(e|iu|imento) de r\$", r"\bnovas vagas", r"\bcontrat(a|ando) \d+", r"\bcresc(e|eu|imento) de \d+"),
        38,
        (Servico.EMPRESARIAL, Servico.IMOVEIS_AUTOS, Servico.CONSORCIO, Servico.PROTECAO),
        "Expansão pode envolver planejamento de caixa, aquisição de imóvel/equipamentos ou veículos — validar a necessidade real.",
        "reconhecer o crescimento da empresa e mostrar interesse genuíno pela trajetória",
        "Comentar a notícia/publicação e propor um café para conhecer a história da empresa.",
    ),
    Sinal(
        "carreira", "Mudança profissional / novo cargo",
        (r"\bnovo (cargo|desafio|emprego)", r"\bassum(e|iu|indo) (o cargo|a diretoria|a gerencia|a presidencia|como)",
         r"\bpromovid", r"\bnomead", r"\bpass(a|ou) a (atuar|integrar|liderar)", r"\bcomec(o|ei) hoje",
         r"\bnova posicao", r"\bnovo socio", r"\btorn(a|ou)-se socio"),
        28,
        (Servico.PLANEJAMENTO, Servico.CARTEIRA, Servico.PREVIDENCIA),
        "Mudanças de carreira costumam ser momento de rever planejamento e objetivos de longo prazo — hipótese a confirmar em conversa.",
        "parabenizar pela nova fase profissional",
        "Enviar parabéns pela nova posição e acompanhar o conteúdo da pessoa.",
    ),
    Sinal(
        "inicio_carreira_liberal", "Início/consolidação de profissional liberal",
        (r"\babr(i|iu) (meu|o) (consultorio|escritorio)", r"\bprimeiro consultorio", r"\bnovo consultorio",
         r"\bconclu(i|iu) (a )?residencia", r"\btitulo de especialista", r"\baprovad[oa] na oab", r"\bsocio do escritorio"),
        30,
        (Servico.ORGANIZACAO, Servico.PREVIDENCIA, Servico.PROTECAO, Servico.IMOVEIS_AUTOS),
        "Profissionais liberais em nova fase costumam estruturar previdência, proteção de renda e organização financeira — validar.",
        "reconhecer a conquista profissional",
        "Parabenizar e acompanhar; buscar contato em comum ou evento da categoria.",
    ),
    Sinal(
        "aposentadoria", "Aposentadoria / transição de carreira",
        (r"\baposent", r"\bencerr(a|ou) (a )?carreira", r"\bdeix(a|ou) a (presidencia|diretoria) apos"),
        30,
        (Servico.PLANEJAMENTO, Servico.CARTEIRA, Servico.PREVIDENCIA),
        "Transições de carreira podem envolver planejamento de longo prazo e sucessão — tratar com cuidado e só como hipótese.",
        "reconhecer a trajetória profissional",
        "Mensagem de reconhecimento pela trajetória; sem menção a investimentos.",
    ),
    Sinal(
        "sucessao", "Venda, fusão ou sucessão empresarial",
        (r"\bfus(ao|ionam)", r"\baquisi(cao|cao de)", r"\badquir(e|iu|ida)", r"\bvend(e|eu|a) (a empresa|o negocio|sua participacao)",
         r"\bsucessao", r"\bnova geracao"),
        32,
        (Servico.PLANEJAMENTO, Servico.PROTECAO, Servico.EMPRESARIAL),
        "Eventos societários podem levar a revisão de planejamento patrimonial e sucessório — não presumir valores nem liquidez.",
        "reconhecer o marco da empresa",
        "Acompanhar a notícia e buscar apresentação por contato em comum.",
    ),
    Sinal(
        "imovel_obra", "Obra, sede própria ou aquisição de bens",
        (r"\bsede propria", r"\bnova sede", r"\b(inicio|inici(a|ou)) (das|a) obras?", r"\bconstru(cao|indo) (da|de|do)", r"\brenov(a|ou) a frota",
         r"\bfrota", r"\bequipamentos novos"),
        26,
        (Servico.IMOVEIS_AUTOS, Servico.CONSORCIO, Servico.EMPRESARIAL),
        "Projetos de obra, sede ou frota podem ter interesse em estratégias de aquisição (consórcio, planejamento) — validar.",
        "comentar o projeto da nova sede/estrutura",
        "Comentar a publicação e perguntar sobre o projeto quando houver oportunidade.",
    ),
    Sinal(
        "reconhecimento", "Prêmio, destaque ou palestra",
        (r"\bpremi(o|ad)", r"\breconhecimento", r"\bdestaque (do|da|em)", r"\bhomenage", r"\bpalestr(a|ou|ante)",
         r"\bpainelista", r"\bmelhores (empresas|profissionais)"),
        18,
        (Servico.PLANEJAMENTO,),
        "Reconhecimento público abre espaço para relacionamento; não indica, por si só, necessidade financeira.",
        "parabenizar pelo reconhecimento/palestra e comentar o conteúdo",
        "Interagir com o conteúdo e registrar para conversar no próximo evento.",
    ),
    Sinal(
        "tema_financeiro", "Interesse público em temas financeiros",
        (r"\beducacao financeira", r"\bplanejamento financeiro", r"\binvestimentos?\b", r"\bprevidencia", r"\bindependencia financeira",
         r"\bsucessao patrimonial", r"\bconsorcio"),
        22,
        (Servico.PLANEJAMENTO, Servico.CARTEIRA, Servico.PREVIDENCIA),
        "A pessoa/empresa tratou publicamente de tema financeiro — pode haver abertura para troca de ideias, não necessariamente para contratação.",
        "comentar o tema que a pessoa trouxe com uma contribuição útil",
        "Comentar com uma contribuição de conteúdo (sem oferta) e seguir a pessoa.",
    ),
    Sinal(
        "evento_local", "Participação em evento/associação local",
        (r"\bacijf\b", r"\bcdl\b", r"\bsebrae", r"\bfiemg", r"\brotary", r"\blions", r"\bbni\b", r"\bjovens empreendedores",
         r"\bassociacao comercial", r"\bnetworking", r"\bencontro de (empresarios|empreendedores)"),
        15,
        (),
        "Participa de ambientes de networking locais — oportunidade de conhecer pessoalmente.",
        "mencionar o evento/associação em comum",
        "Procurar a pessoa no próximo encontro da associação/evento.",
    ),
)

# Palavras de vida pessoal que o motor NÃO usa como sinal comercial (privacidade/LGPD).
TERMOS_PESSOAIS = (r"\bcasament", r"\bnoiv", r"\bgravid", r"\bnasc(eu|imento) d[oa] (meu|minha)", r"\bdivorci",
                   r"\bheranca", r"\bfalec", r"\bdoenca", r"\bcirurgia", r"\bviagem", r"\bferias")

# Indícios que o motor nunca usa para presumir renda/patrimônio.
TERMOS_PRESUNCAO = (r"\bcarro de luxo", r"\bmansao", r"\bcobertura", r"\blancha", r"\bjatinho", r"\brelogio",
                    r"\bviagem internacional", r"\bmedic[oa]s? ganham", r"\bricos?\b", r"\bmilionari")

CONFIABILIDADE_FONTE = {
    TipoFonte.CNPJ: 3, TipoFonte.DIARIO_OFICIAL: 3, TipoFonte.NOTICIA: 2, TipoFonte.SITE: 2,
    TipoFonte.EVENTO: 2, TipoFonte.INDICACAO: 2, TipoFonte.LINKEDIN: 2, TipoFonte.INSTAGRAM: 1,
    TipoFonte.FACEBOOK: 1, TipoFonte.MANUAL: 1,
}


@dataclass
class Analise:
    sinais: list[Sinal] = field(default_factory=list)
    fatos: list[str] = field(default_factory=list)
    hipoteses: list[str] = field(default_factory=list)
    servicos: list[str] = field(default_factory=list)
    pontuacao: int = 0
    prioridade: str = Nivel.BAIXA
    confianca: str = Nivel.BAIXA
    justificativa: str = ""
    abordagem: str = ""
    proxima_acao: str = ""
    proxima_acao_data: date | None = None
    alertas: list[str] = field(default_factory=list)
    origem: str = "regras"


def _frases(texto: str) -> list[str]:
    partes = re.split(r"(?<=[.!?])\s+|\n+", texto or "")
    return [p.strip() for p in partes if len(p.strip()) > 3]


def _primeiro_nome(nome: str) -> str:
    return (nome or "").strip().split(" ")[0] if nome else ""


def detectar_sinais(texto: str) -> tuple[list[Sinal], list[str]]:
    """Devolve os sinais detectados e as frases (fatos) que os comprovam."""
    achados: list[Sinal] = []
    fatos: list[str] = []
    for frase in _frases(texto):
        fn = _norm(frase)
        if any(re.search(p, fn) for p in TERMOS_PESSOAIS):
            continue  # nunca usar vida pessoal como sinal
        hit = False
        for s in SINAIS:
            if any(re.search(p, fn) for p in s.padroes):
                if s not in achados:
                    achados.append(s)
                hit = True
        if hit and frase not in fatos:
            fatos.append(frase)
    return achados, fatos


def _recencia(dias: int | None) -> int:
    if dias is None:
        return 5
    if dias <= 7:
        return 20
    if dias <= 30:
        return 14
    if dias <= 90:
        return 7
    return 0


def analisar(
    *,
    nome: str,
    texto: str,
    fonte_tipo: str = TipoFonte.MANUAL,
    fonte_nome: str | None = None,
    organizacao: str | None = None,
    cargo: str | None = None,
    cidade: str | None = None,
    data_fato: date | None = None,
    tem_canal: bool = False,
    tipo: str = "pessoa",
    hoje: date | None = None,
) -> Analise:
    """Analisa um contexto textual e produz a recomendação comercial (sem efeitos colaterais)."""
    hoje = hoje or date.today()
    cfg = get_settings()
    a = Analise()
    a.sinais, a.fatos = detectar_sinais(texto)

    tn = _norm(texto)
    if any(re.search(p, tn) for p in TERMOS_PRESUNCAO):
        a.alertas.append("O texto contém referências a estilo de vida/bens. Elas foram ignoradas: não use isso para presumir renda ou patrimônio.")
    if any(re.search(p, tn) for p in TERMOS_PESSOAIS):
        a.alertas.append("Trechos de vida pessoal/familiar foram desconsiderados na análise (privacidade).")

    # Serviços: união ordenada dos sinais, priorizando os de maior peso.
    for s in sorted(a.sinais, key=lambda s: -s.peso):
        for sv in s.servicos:
            if sv.value not in a.servicos:
                a.servicos.append(sv.value)
    a.servicos = a.servicos[:4]
    a.hipoteses = [s.hipotese for s in sorted(a.sinais, key=lambda s: -s.peso)]

    # Pontuação 0-100
    forca = sum(sorted((s.peso for s in a.sinais), reverse=True)[:2])  # dois sinais mais fortes
    forca = min(forca, 50)
    dias = (hoje - data_fato).days if data_fato else None
    local = 0
    cidades = [_norm(c) for c in cfg.cidades]
    alvo = _norm(" ".join(filter(None, [cidade, texto])))
    if cidade and _norm(cidade) == _norm(cfg.cidade_base):
        local = 15
    elif any(c and c in alvo for c in cidades):
        local = 10
    completude = 5 if organizacao else 0
    completude += 5 if tem_canal else 0
    conf_fonte = CONFIABILIDADE_FONTE.get(fonte_tipo, 1)
    a.pontuacao = min(100, forca + _recencia(dias) + local + completude + conf_fonte * 2)

    a.prioridade = Nivel.ALTA if a.pontuacao >= 60 else Nivel.MEDIA if a.pontuacao >= 35 else Nivel.BAIXA

    # Confiança: quão sólida é a base factual da análise (não a chance de fechar negócio).
    pontos_conf = conf_fonte + min(len(a.fatos), 2) + (1 if data_fato else 0) + (1 if nome and organizacao else 0)
    if not a.sinais:
        pontos_conf = min(pontos_conf, 2)
    a.confianca = Nivel.ALTA if pontos_conf >= 6 else Nivel.MEDIA if pontos_conf >= 4 else Nivel.BAIXA

    # Justificativa
    if a.sinais:
        nomes = ", ".join(s.nome.lower() for s in a.sinais)
        a.justificativa = (
            f"Sinais públicos identificados: {nomes}."
            f"{(' Fato de hoje.' if dias == 0 else ' Fato recente (' + str(dias) + ' dias).') if dias is not None and 0 <= dias <= 30 else ''}"
            f"{' Atua na região de ' + cfg.cidade_base + '.' if local else ''}"
            " Os serviços indicados são hipóteses para uma conversa, não conclusões sobre a necessidade da pessoa."
        )
    else:
        a.justificativa = ("Nenhum sinal profissional claro foi detectado no texto. Vale como contato de relacionamento "
                           "de longo prazo; complemente o contexto antes de priorizar.")
        a.hipoteses = ["Sem sinal específico: tratar como relacionamento/networking, sem hipótese de serviço por enquanto."]

    # Próxima ação
    principal = max(a.sinais, key=lambda s: s.peso) if a.sinais else None
    a.proxima_acao = principal.proxima_acao if principal else "Pesquisar mais contexto público e acompanhar as publicações."
    prazo = {Nivel.ALTA: 2, Nivel.MEDIA: 5, Nivel.BAIXA: 10}[a.prioridade]
    a.proxima_acao_data = hoje + timedelta(days=prazo)

    a.abordagem = montar_abordagem(nome=nome, organizacao=organizacao, fonte_tipo=fonte_tipo,
                                   fonte_nome=fonte_nome, principal=principal, cargo=cargo, tipo=tipo)
    return a


def montar_abordagem(*, nome: str, organizacao: str | None, fonte_tipo: str, fonte_nome: str | None,
                     principal: Sinal | None, cargo: str | None = None, tipo: str = "pessoa") -> str:
    """Rascunho de primeira mensagem: natural, específico, sem oferta de produto."""
    pn = f"equipe {nome}" if tipo == "empresa" else (_primeiro_nome(nome) or "tudo bem")
    onde = {
        TipoFonte.NOTICIA: f"a matéria{(' na ' + fonte_nome) if fonte_nome else ''}",
        TipoFonte.LINKEDIN: "sua publicação no LinkedIn",
        TipoFonte.INSTAGRAM: "a publicação no Instagram",
        TipoFonte.CNPJ: "que vocês abriram a empresa recentemente",
        TipoFonte.DIARIO_OFICIAL: "a publicação recente",
        TipoFonte.EVENTO: "sua participação no evento",
    }.get(fonte_tipo, "a novidade")
    alvo = organizacao or "o projeto"

    if principal is None:
        corpo = (f"Olá, {pn}! Acompanho o ambiente de negócios aqui de Juiz de Fora e gostei de conhecer o trabalho "
                 f"{'da ' + organizacao if organizacao else 'de vocês'}. Fico à disposição para trocarmos contatos.")
    elif principal.codigo in ("abertura", "inicio_carreira_liberal"):
        corpo = (f"Olá, {pn}! Vi {onde} sobre {alvo} e queria dar os parabéns pela abertura. "
                 "Abrir um negócio aqui em Juiz de Fora é sempre uma boa notícia para a cidade. "
                 "Se em algum momento fizer sentido trocar contatos ou indicações do ecossistema local, conte comigo!")
    elif principal.codigo == "expansao":
        corpo = (f"Olá, {pn}! Vi {onde} sobre a expansão d{'a ' + organizacao if organizacao else 'o negócio'}. "
                 "Parabéns pelo crescimento! Fiquei curioso para conhecer melhor a história de vocês; "
                 "se topar um café qualquer dia, seria um prazer.")
    elif principal.codigo == "carreira":
        corpo = (f"Olá, {pn}! Vi a notícia da sua nova posição{' na ' + organizacao if organizacao else ''}. "
                 "Parabéns pela conquista e sucesso nesse novo desafio!")
    elif principal.codigo == "tema_financeiro":
        corpo = (f"Olá, {pn}! Li {onde} e achei muito pertinente o ponto que você trouxe. "
                 "Trabalho com planejamento financeiro aqui em Juiz de Fora e gosto de trocar ideias sobre o tema. "
                 "Obrigado por compartilhar!")
    elif principal.codigo == "evento_local":
        corpo = (f"Olá, {pn}! Vi que você também participa dos encontros de negócios aqui da cidade. "
                 "Seria bom nos conhecermos pessoalmente no próximo, que tal?")
    else:
        corpo = (f"Olá, {pn}! Vi {onde} e queria registrar meus parabéns — {principal.gancho}. "
                 "Sucesso nessa nova etapa!")

    return (
        f"{corpo}\n\n"
        "Como usar: primeiro interaja com a publicação (curtir/comentar algo genuíno). "
        "Envie a mensagem só depois, sem apresentar produtos. "
        "Se houver contato em comum, prefira pedir uma apresentação."
    )


def analisar_e_aplicar(db: Session, op: Oportunidade, *, sobrescrever: bool = True, usar_ia: bool = True) -> Analise:
    """Analisa a oportunidade e grava o resultado. Com sobrescrever=False preserva campos já preenchidos."""
    texto = "\n".join(filter(None, [op.contexto, op.fatos, op.cargo and f"Cargo: {op.cargo}"]))
    a = analisar(
        nome=op.nome, texto=texto, fonte_tipo=op.fonte_tipo, fonte_nome=op.fonte_nome,
        organizacao=op.organizacao, cargo=op.cargo, cidade=op.cidade,
        data_fato=op.identificada_em, tem_canal=bool(op.canais or op.fonte_url), tipo=op.tipo,
    )
    if usar_ia:
        from app.services import ia
        a = ia.refinar(op, a)

    def put(campo: str, valor):
        if valor in (None, "", []):
            return
        if sobrescrever or not getattr(op, campo):
            setattr(op, campo, valor)

    put("fatos", "\n".join(f"• {f}" for f in a.fatos))
    put("hipoteses", "\n".join(f"• {h}" for h in a.hipoteses))
    put("justificativa", a.justificativa + ("\n\nAtenção: " + " ".join(a.alertas) if a.alertas else ""))
    put("servicos", a.servicos)
    put("abordagem", a.abordagem)
    put("proxima_acao", a.proxima_acao)
    put("proxima_acao_data", a.proxima_acao_data)
    # Prioridade/confiança/pontuação sempre vêm da análise mais recente.
    op.pontuacao = a.pontuacao
    op.prioridade = a.prioridade
    op.confianca = a.confianca
    op.analise_origem = a.origem
    db.flush()
    return a


def criar_tarefa_proxima_acao(db: Session, op: Oportunidade):
    """Coloca a próxima ação recomendada na agenda (sem duplicar)."""
    from app.domain import TipoTarefa
    from app.services import tarefas

    if not op.proxima_acao:
        return None
    acao = _norm(op.proxima_acao)
    tipo = (TipoTarefa.EVENTO if "evento" in acao or "encontro" in acao
            else TipoTarefa.INTERACAO if "interagir" in acao or "comentar" in acao
            else TipoTarefa.PESQUISA if "pesquisar" in acao
            else TipoTarefa.CONEXAO)
    return tarefas.criar(
        db, titulo=f"{op.nome}: {op.proxima_acao}", tipo=tipo, prioridade=op.prioridade,
        vencimento=op.proxima_acao_data, oportunidade_id=op.id, origem="agente",
        objetivo="Iniciar relacionamento de forma natural, sem oferta de produto.",
        chave=f"op{op.id}:{acao[:120]}",
    )
