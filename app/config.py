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

    # Instagram Graph API oficial (opcional).
    instagram_access_token: str = ""
    instagram_user_id: str = ""

    # Agendador interno de tarefas recorrentes.
    scheduler_enabled: bool = True
    timezone: str = "America/Sao_Paulo"

    # Token para a API REST de integração (ex.: ai-sdr-voice). Vazio = API só leitura local.
    api_token: str = ""
    # URL de webhook que recebe oportunidades aprovadas para integração (opcional).
    webhook_url: str = ""

    user_agent: str = "InteligenciaComercialBot/1.0 (uso pessoal; respeita robots.txt)"

    @property
    def cidades(self) -> list[str]:
        return [c.strip() for c in self.cidades_regiao.split(",") if c.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
