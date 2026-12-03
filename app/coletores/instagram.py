"""Coletor do Instagram pela Graph API oficial da Meta (sem raspagem).

Dois modos, ambos opcionais e configurados no .env:
- Perfis acompanhados (Business Discovery): lê as publicações recentes de perfis profissionais
  públicos que você escolher (empresas, entidades) e destaca as que têm sinal profissional.
- Hashtags (Hashtag Search): publicações recentes com hashtags locais. A Meta limita a 30
  hashtags distintas por 7 dias e exige o recurso "Instagram Public Content Access".

Nenhuma interação (curtir, comentar, seguir, mensagem) é feita pelo sistema.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client
from app.coletores.noticias import limpar_html
from app.config import get_settings
from app.services.analise import detectar_sinais

GRAPH = "https://graph.facebook.com/{v}/{path}"


class ColetorInstagram(Coletor):
    nome = "instagram"
    titulo = "Instagram (API oficial)"
    descricao = "Publicações recentes de perfis profissionais acompanhados e de hashtags locais, via Graph API da Meta."
    frequencia = "diaria"

    def __init__(self, respostas: dict | None = None):
        self._fake = respostas  # {"perfil:<user>": json, "hashtag:<tag>": json} para testes

    def _get(self, client, path: str, params: dict) -> dict:
        cfg = get_settings()
        r = client.get(GRAPH.format(v=cfg.instagram_api_versao, path=path),
                       params={**params, "access_token": cfg.instagram_access_token})
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message", r.text)
            except ValueError:
                msg = r.text
            raise RuntimeError(f"Graph API: {msg[:300]}")
        return r.json()

    def _perfil(self, client, usuario: str) -> dict:
        if self._fake is not None:
            return self._fake.get(f"perfil:{usuario}", {})
        cfg = get_settings()
        campos = f"business_discovery.username({usuario}){{username,name,website,media.limit(15){{caption,permalink,timestamp}}}}"
        return self._get(client, cfg.instagram_user_id, {"fields": campos}).get("business_discovery", {})

    def _hashtag(self, client, tag: str) -> list[dict]:
        if self._fake is not None:
            return self._fake.get(f"hashtag:{tag}", [])
        cfg = get_settings()
        hid = self._get(client, "ig_hashtag_search", {"user_id": cfg.instagram_user_id, "q": tag}).get("data", [{}])[0].get("id")
        if not hid:
            return []
        return self._get(client, f"{hid}/recent_media", {"user_id": cfg.instagram_user_id,
                                                         "fields": "caption,permalink,timestamp"}).get("data", [])

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        if self._fake is None and not (cfg.instagram_access_token and cfg.instagram_user_id):
            return []  # não configurado: nada a fazer
        limite = datetime.now() - timedelta(days=15)
        achados: list[Achado] = []
        with http_client() as c:
            for usuario in cfg._lista(cfg.instagram_perfis):
                perfil = self._perfil(c, usuario)
                nome = perfil.get("name") or usuario
                for m in (perfil.get("media") or {}).get("data", []):
                    a = self._achado(m, limite, nome=nome, usuario=usuario, site=perfil.get("website"))
                    if a:
                        achados.append(a)
            for tag in cfg._lista(cfg.instagram_hashtags)[:30]:
                for m in self._hashtag(c, tag.lstrip("#")):
                    a = self._achado(m, limite, hashtag=tag)
                    if a:
                        achados.append(a)
        return achados

    def _achado(self, m: dict, limite: datetime, *, nome: str | None = None, usuario: str | None = None,
                site: str | None = None, hashtag: str | None = None) -> Achado | None:
        legenda = limpar_html(m.get("caption") or "")
        try:
            pub = datetime.fromisoformat((m.get("timestamp") or "").replace("+0000", "+00:00")).replace(tzinfo=None)
        except ValueError:
            pub = None
        if pub and pub < limite:
            return None
        sinais, _ = detectar_sinais(legenda)
        if not sinais or all(s.codigo == "tema_financeiro" for s in sinais):
            return None
        canais = "\n".join(filter(None, [f"Instagram: @{usuario}" if usuario else None, site]))
        return Achado(
            chave=chave_hash(m.get("permalink") or m.get("id") or legenda[:120]), tipo="oportunidade",
            titulo=legenda[:140], url=m.get("permalink"), publicado_em=pub,
            dados={
                "nome": nome or f"Publicação com #{hashtag}", "tipo": "empresa", "organizacao": nome,
                "fonte_tipo": "instagram", "fonte_nome": f"@{usuario}" if usuario else f"#{hashtag}",
                "contexto": legenda[:2000], "canais": canais or None,
                "etapa": "identificada" if usuario else "em_pesquisa",
                "notas": None if usuario else "Encontrada por hashtag: abra o link para ver quem publicou.",
                **({"_chave_op": f"instagram:@{usuario.lower()}"} if usuario else {}),
            },
        )
