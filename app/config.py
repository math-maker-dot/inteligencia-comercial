"""Configuração central, lida de variáveis de ambiente ou do arquivo .env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_prefix="IC_", extra="ignore")

    # Banco de dados. SQLite por padrão; aceita qualquer URL do SQLAlchemy (ex.: Postgres).
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'inteligencia.db'}"

    # Região de atuação, usada para priorizar e filtrar oportunidades e eventos.
    cidade_base: str = "Juiz de Fora"
    uf_base: str = "MG"
    # Municípios da região (Zona da Mata) considerados próximos.
    cidades_regiao: str = (
        "Juiz de Fora,Matias Barbosa,Santos Dumont,Lima Duarte,Bicas,Ewbank da Câmara,"
        "Coronel Pacheco,Chácara,Piau,Rio Novo,Belmiro Braga,Simão Pereira,Pedro Teixeira,"
        "Santana do Deserto,Mar de Espanha,Ubá,Cataguases,Muriaé,Leopoldina,Barbacena,Três Rios"
    )

    # Chave de API para a camada de IA opcional (Anthropic). Sem chave, o sistema usa só regras.
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"  # alternativa mais barata: claude-haiku-5-5

    # Instagram Graph API oficial (opcional). Exige conta Business/Criador ligada a uma página do Facebook.
    instagram_access_token: str = ""
    instagram_user_id: str = ""  # ID da SUA conta profissional do Instagram
    instagram_api_versao: str = "v25.0"
    instagram_hashtags: str = ""  # ex.: "inauguracaojf,empreendedorismojf" (limite da Meta: 30 hashtags/7 dias)
    instagram_perfis: str = ""  # perfis profissionais públicos para acompanhar, ex.: "acijf,sebraeminas"

    # Agendador interno de tarefas recorrentes.
    scheduler_enabled: bool = True
    timezone: str = "America/Sao_Paulo"

    # Token para a API REST de integração (ex.: ai-sdr-voice). Vazio = API só leitura local.
    api_token: str = ""
    # URL de webhook que recebe oportunidades aprovadas para integração (opcional).
    webhook_url: str = ""

    # --- Coletores ---
    # Notícias: buscas no Google News RSS (separadas por "|") e feeds RSS locais (separados por ",").
    noticias_buscas: str = (
        '"Juiz de Fora" inaugura|"Juiz de Fora" nova unidade|"Juiz de Fora" expansão empresa|'
        '"Juiz de Fora" investimento empresa|"Juiz de Fora" empresário|"Juiz de Fora" assume diretoria|'
        '"Zona da Mata" empresa inaugura'
    )
    noticias_feeds: str = "https://tribunademinas.com.br/feed/,https://g1.globo.com/rss/g1/mg/zona-da-mata/"
    noticias_dias: int = 15  # ignora notícias mais antigas que isso

    # Querido Diário (diários oficiais). Código IBGE de Juiz de Fora = 3136702.
    diario_territorios: str = "3136702"
    diario_buscas: str = "inauguração|ampliação|homologação"
    diario_dias: int = 15

    # Dados abertos CNPJ (Receita Federal). Veja o README para obter o endereço atual.
    cnpj_base_url: str = "https://arquivos.receitafederal.gov.br/public.php/webdav/"
    cnpj_token: str = ""  # token do compartilhamento público (usuário do Basic auth), se exigido
    cnpj_pasta_local: str = ""  # alternativa: pasta com os .zip já baixados
    cnpj_cidades: str = "Juiz de Fora"  # municípios monitorados (nomes, separados por vírgula)
    cnpj_codigos_municipio: str = ""  # opcional: códigos da Receita, se quiser fixar (JF = 4733)
    cnpj_dias: int = 45  # empresas com início de atividade nos últimos N dias
    cnpj_incluir_mei: bool = False
    cnpj_cnaes: str = ""  # prefixos de CNAE de interesse (vazio = todos), ex.: "86,6911,6920,41,71"
    cnpj_limite: int = 300  # máximo de oportunidades criadas por execução

    # Eventos: páginas de agenda (com dados schema.org/Event) e buscas no Google News.
    eventos_paginas: str = "https://www.sympla.com.br/eventos/juiz-de-fora-mg"
    eventos_buscas: str = (
        '"Juiz de Fora" palestra empreendedorismo|"Juiz de Fora" evento empresarial|'
        '"Juiz de Fora" feira de negócios|"Juiz de Fora" networking|ACIJF evento|Sebrae "Juiz de Fora" evento'
    )

    user_agent: str = "InteligenciaComercialBot/1.0 (uso pessoal; respeita robots.txt)"

    @staticmethod
    def _lista(v: str, sep: str = ",") -> list[str]:
        return [x.strip() for x in (v or "").split(sep) if x.strip()]

    @property
    def cidades(self) -> list[str]:
        return [c.strip() for c in self.cidades_regiao.split(",") if c.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
