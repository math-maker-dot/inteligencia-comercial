# Inteligência Comercial, Prospecção e Networking

Sistema pessoal de inteligência comercial para assessoria de investimentos (F5 Capital | XP, Juiz de Fora/MG).

Ele pesquisa fontes públicas permitidas, identifica oportunidades de relacionamento, sugere serviços
pertinentes **como hipótese**, monta a agenda de prospecção e networking e gera relatórios diários e
semanais. **Nenhuma mensagem, contato ou ação externa é executada pelo sistema**: tudo passa pela
sua aprovação, e quem envia é você.

---

## Sumário

1. [Instalação e execução](#1-instalação-e-execução)
2. [Como usar no dia a dia](#2-como-usar-no-dia-a-dia)
3. [Fontes de dados e o que cada uma faz](#3-fontes-de-dados)
4. [Configuração](#4-configuração)
5. [Automação](#5-automação)
6. [Integração (API e ai-sdr-voice)](#6-integração)
7. [Arquitetura](#7-arquitetura)
8. [Conformidade, privacidade e limites](#8-conformidade-privacidade-e-limites)
9. [Desenvolvimento e testes](#9-desenvolvimento-e-testes)

---

## 1. Instalação e execução

Pré-requisito: **Python 3.11 ou mais novo** ([python.org](https://www.python.org/downloads/); no Windows,
marque "Add Python to PATH" na instalação).

**Windows:** dê dois cliques em `iniciar.bat`.
**macOS/Linux:** rode `./iniciar.sh`.

Na primeira vez o script cria o ambiente, instala as dependências e copia `.env.example` para `.env`.
Depois abre o navegador em **http://localhost:8000**. Para parar, feche a janela do terminal (ou Ctrl+C).

Instalação manual, se preferir:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn app.main:app --port 8000
```

Os dados ficam em `data/inteligencia.db` (SQLite). **Faça backup desse arquivo** de vez em quando.

---

## 2. Como usar no dia a dia

| Tela | Para quê |
|---|---|
| **Hoje** | Tarefas do dia e atrasadas, follow-ups vencidos, oportunidades de prioridade alta, relacionamentos parados há 30+ dias e próximos eventos. |
| **Oportunidades** | O CRM: funil por etapa, filtros (prioridade, serviço, fonte), busca, exportação CSV. |
| **Agenda** | Tarefas de prospecção e networking agrupadas por prazo. Botão "Gerar rotina desta semana". |
| **Aprovações** | Rascunhos de mensagens e integrações propostos pelo sistema, aguardando sua decisão. |
| **Eventos** | Eventos avaliados por relevância, com objetivo de networking e roteiro de execução. |
| **Relatórios** | Relatórios diários e semanais (tela, .md ou imprimir em PDF). |
| **Fontes** | Status das pesquisas automáticas, botão "Executar agora", próximas execuções e itens coletados. |

### Rotina sugerida (15 a 30 min por dia)

1. **De manhã**, abra **Hoje** ou o relatório diário.
2. Em **Aprovações**, revise os rascunhos: edite para ficar com a sua voz, aprove ou rejeite.
3. Envie **você mesmo** as mensagens aprovadas (LinkedIn, Instagram, e-mail...) e clique em
   "Marquei como enviada". A interação entra no histórico e a oportunidade avança no funil.
4. Faça as tarefas da **Agenda** (interações em publicações, cafés, follow-ups, eventos).
5. Quando vir algo relevante no **LinkedIn/Instagram/Facebook**, cadastre em **Nova oportunidade**
   colando o texto do post/perfil e deixe marcado "Analisar automaticamente".
6. Depois de um evento, use "Registrar pessoa que conheci aqui" na página do evento.

### O que o sistema entrega para cada oportunidade

Origem da informação (fonte, link e data) · contexto identificado · **fatos** (o que está na fonte)
separados de **hipóteses** (a validar em conversa) · justificativa · serviço potencialmente pertinente ·
prioridade (com pontuação 0–100) · próxima ação recomendada com data · sugestão de abordagem ·
grau de confiança da análise.

**Prioridade** mede o potencial de relacionamento agora (força do sinal, quão recente, se é da região,
se há canal profissional). **Confiança** mede a solidez da base factual (qualidade da fonte, quantidade
de fatos, data, identificação clara). Nenhuma das duas usa renda ou patrimônio, que o sistema nunca presume.

### Etapas do funil

Identificada → Em pesquisa → Pronta para abordagem → Contato iniciado → Em relacionamento →
Reunião agendada → Cliente (ou Descartada).

---

## 3. Fontes de dados

Todas gratuitas. Nenhuma raspagem de redes sociais.

| Fonte | Como | Frequência | Vira |
|---|---|---|---|
| **Dados Abertos CNPJ** (Receita Federal) | Arquivos oficiais mensais | Mensal (dia 8) | Empresas e filiais abertas nos últimos 45 dias nos municípios monitorados (sem MEI por padrão) |
| **Notícias** | Google News RSS e Bing News RSS (buscas por setor e por cidade da região) + feeds RSS da Tribuna de Minas e do g1 Zona da Mata | A cada 2 h, das 7h às 21h | Notícias dos últimos 7 dias com sinal profissional (abertura, expansão, novo cargo...) e menção à região |
| **Diários oficiais** | API pública do [Querido Diário](https://queridodiario.ok.org.br/) | Diária | Trechos com inauguração, ampliação, alvará, habite-se, homologação (entram "em pesquisa") |
| **Eventos** | Agendas públicas com dados schema.org/Event (padrão: Sympla JF), só se o robots.txt permitir; Google News e Bing News RSS | A cada 2 h, das 7h às 21h | Eventos avaliados, com objetivo e roteiro |
| **Instagram** (opcional) | Graph API oficial da Meta | Diária | Publicações de perfis profissionais que você escolher e de hashtags locais |
| **LinkedIn / Facebook** | **Cadastro manual** (colar o texto) | Quando você quiser | Oportunidade analisada na hora |

**Como os nomes são escolhidos.** Empresa, pessoa e cargo são extraídos do texto completo da notícia
(manchete, resumo, conteúdo do feed e, quando o robots.txt do portal permite, o corpo da matéria), e não só
da manchete. Padrões como "Clínica X", "X Ltda", "o empresário Fulano" e "Fulano, sócio da X" valem mais;
órgãos públicos e nomes de lugares são descartados. Quando uma pessoa é citada, ela vira o nome da
oportunidade e a empresa vai para "organização". Nome com baixa confiança entra "em pesquisa", com aviso.

**Eventos.** A data é lida do texto ("12 de dezembro às 19h", "dia 12/12", "nesta quinta-feira (10)"); quando
a notícia cita várias datas, vale a primeira que ainda não passou. Horários com fuso (schema.org) são convertidos
para o horário de Brasília. Eventos que já passaram, notícias que contam um evento encerrado ("reuniu",
"aconteceu") e notícias com mais de 10 dias são descartados. As listas, o painel, os relatórios e a API só mostram
eventos de hoje em diante; eventos sem data saem da lista após 10 dias. Todo dia às 0h10 (e ao abrir o sistema),
eventos sugeridos que passaram viram "Encerrado" e tarefas de inscrição/preparação deles são canceladas.

**BrasilAPI (CNPJ).** Informe o CNPJ no cadastro (ou ele é detectado no texto) e o sistema consulta a
[BrasilAPI](https://brasilapi.com.br/docs#tag/CNPJ), que é gratuita, para preencher razão social, nome
fantasia, CNAE, sócios e administradores (QSA), endereço comercial, data de abertura e porte. As consultas
são espaçadas (`IC_BRASILAPI_INTERVALO`), repetidas com espera em caso de limite (HTTP 429) ou instabilidade,
e guardadas por 30 dias. Telefone, e-mail e capital social **não são guardados**, e o porte é a
classificação cadastral da Receita: **não indica faturamento, renda ou patrimônio**. Na tela da oportunidade,
o botão "Atualizar dados do CNPJ" refaz a consulta; os coletores consultam sozinhos os CNPJs que encontram
(`IC_BRASILAPI_AUTO`, até `IC_BRASILAPI_MAX_POR_EXECUCAO` por execução).

**Por que LinkedIn e Facebook são manuais?** Nenhuma das duas oferece API para buscar pessoas ou
publicações de terceiros, e os termos de uso proíbem coleta automatizada. O caminho permitido é você
navegar normalmente e registrar no sistema o que encontrar; a análise, a abordagem e o acompanhamento
ficam automáticos.

### CNPJ: como configurar

A Receita publica os arquivos todo mês, mas **mudou o endereço de download algumas vezes**. Hoje eles
ficam num compartilhamento público acessível a partir de
[gov.br/receitafederal/dados](https://www.gov.br/receitafederal/dados) ("Cadastro Nacional da Pessoa Jurídica").

- **Opção A (automática):** configure `IC_CNPJ_BASE_URL` com o endereço da pasta que contém as
  subpastas `AAAA-MM/` e, se o compartilhamento exigir, `IC_CNPJ_TOKEN` (o identificador do link
  compartilhado). O coletor baixa um arquivo por vez, lê em streaming e apaga em seguida. São alguns GB
  por mês; a execução pode levar de 30 minutos a algumas horas, conforme a internet.
- **Opção B (manual):** baixe os arquivos `Municipios.zip`, `Cnaes.zip`, `Estabelecimentos0..9.zip`,
  `Empresas0..9.zip` e `Simples.zip` para uma pasta (ex.: `C:\dados\cnpj\2026-11\`) e configure
  `IC_CNPJ_PASTA_LOCAL=C:\dados\cnpj`.

Ajustes úteis: `IC_CNPJ_CIDADES` (municípios), `IC_CNPJ_DIAS` (janela de abertura),
`IC_CNPJ_CNAES` (setores de interesse por prefixo de CNAE), `IC_CNPJ_INCLUIR_MEI`.

### Instagram: como configurar (opcional)

Exige uma **conta profissional do Instagram (Business ou Criador) ligada a uma página do Facebook** e um
app no [Meta for Developers](https://developers.facebook.com/).

1. Crie o app (tipo "Business"), adicione o produto **Instagram** com login pelo Facebook.
2. Gere um token de usuário com as permissões `instagram_basic` e `pages_show_list`/`pages_read_engagement`
   (o Graph API Explorer serve para isso) e troque por um token de longa duração.
3. Descubra o ID da sua conta do Instagram (`/me/accounts` → página → `instagram_business_account`).
4. Preencha no `.env`: `IC_INSTAGRAM_ACCESS_TOKEN`, `IC_INSTAGRAM_USER_ID` e
   - `IC_INSTAGRAM_PERFIS`: perfis **profissionais** públicos para acompanhar (empresas, entidades), via *Business Discovery*;
   - `IC_INSTAGRAM_HASHTAGS`: hashtags locais. A busca por hashtag exige o recurso
     **Instagram Public Content Access** (revisão do app pela Meta) e é limitada a 30 hashtags por 7 dias.

O sistema só lê. Curtir, comentar, seguir e mandar mensagem continuam sendo com você.

---

## 4. Configuração

Tudo fica no arquivo `.env` (modelo comentado em `.env.example`). Principais variáveis:

| Variável | Padrão | Para quê |
|---|---|---|
| `IC_DATABASE_URL` | SQLite em `data/` | Trocar para Postgres sem mudar código |
| `IC_CIDADE_BASE`, `IC_CIDADES_REGIAO` | Juiz de Fora + Zona da Mata | Prioriza e filtra pela região |
| `IC_ANTHROPIC_API_KEY` | vazio | Liga a camada de IA (opcional) |
| `IC_ANTHROPIC_MODEL` | `claude-opus-5-5` | `claude-haiku-5-5` é bem mais barato |
| `IC_SCHEDULER_ENABLED` | `true` | Agendador interno |
| `IC_NOTICIAS_BUSCAS`, `IC_NOTICIAS_FEEDS` | buscas e feeds locais | Personalizar as notícias |
| `IC_EVENTOS_PAGINAS`, `IC_EVENTOS_BUSCAS` | Sympla JF + buscas | Personalizar eventos (adicione agendas da ACIJF, Sebrae etc.) |
| `IC_CNPJ_*` | ver seção 3 | Coletor de CNPJ |
| `IC_INSTAGRAM_*` | vazio | Coletor do Instagram |
| `IC_API_TOKEN`, `IC_WEBHOOK_URL` | vazio | Integrações |

### IA opcional

Sem chave, o motor de regras faz toda a análise (sem custo). Com `IC_ANTHROPIC_API_KEY`, o texto da
análise e da abordagem é refinado pela Claude API, seguindo as mesmas regras de conformidade; a IA não
pode aumentar a confiança dada pelas regras, e qualquer falha volta para as regras. Para obter acesso:
`ant auth login` (login no Console da Anthropic) ou crie uma chave em console.anthropic.com.

---

## 5. Automação

Com a aplicação aberta, o agendador roda sozinho (fuso America/Sao_Paulo):

| Quando | O quê |
|---|---|
| A cada 2 h, das 7h às 21h (`IC_COLETA_FREQUENTE_HORAS`) | Notícias e eventos |
| Todo dia 7h / 7h10 | Diários oficiais, Instagram |
| Dia 8 de cada mês, 3h | Empresas novas (CNPJ) |
| Segunda 6h | Rotina comercial da semana (tarefas com objetivos) |
| Seg a sex 7h30 | Relatório diário |
| Segunda 7h40 | Relatório semanal |

Se o computador estiver desligado no horário, o job roda quando a aplicação voltar (até 6 h de tolerância).

**Rodar sem a interface aberta** (Agendador de Tarefas do Windows, cron etc.), com `IC_SCHEDULER_ENABLED=false`:

```bash
python -m app.cli coletar todos        # notícias, diário oficial, eventos, Instagram
python -m app.cli coletar cnpj
python -m app.cli rotina
python -m app.cli relatorio diario     # ou: semanal
```

---

## 6. Integração

### API REST

Documentação interativa em **http://localhost:8000/docs**. Sem `IC_API_TOKEN`, só aceita chamadas do
próprio computador; com token, use `Authorization: Bearer <token>`.

| Método | Rota | Uso |
|---|---|---|
| GET | `/api/v1/oportunidades?etapa=&prioridade=&desde=` | Lista leads (formato `inteligencia-comercial/lead@1`) |
| GET | `/api/v1/oportunidades/{id}` | Um lead |
| POST | `/api/v1/oportunidades` | Cria (e analisa) uma oportunidade vinda de outro sistema; `chave_externa` evita duplicidade |
| POST | `/api/v1/oportunidades/{id}/enriquecer?cnpj=` | Completa os dados cadastrais pelo CNPJ (BrasilAPI) |
| POST | `/api/v1/oportunidades/{id}/interacoes` | Registra resultado de contato (ex.: ligação do SDR) |
| GET | `/api/v1/eventos`, `/api/v1/tarefas` | Agenda e eventos |
| GET | `/api/v1/relatorios/ultimo?tipo=diario` | Último relatório em Markdown |

### Webhook para o ai-sdr-voice

Na oportunidade, "Enviar para o ai-sdr-voice (com aprovação)" cria um pedido na fila. **Só depois de
você aprovar** o sistema envia `POST IC_WEBHOOK_URL` com:

```json
{"evento": "lead.aprovado", "lead": {"schema": "inteligencia-comercial/lead@1", "nome": "...", "empresa": "...",
 "score": 72, "prioridade": "alta", "origem": {"tipo": "noticia", "url": "..."}, "servicos": [...], "...": "..."}}
```

O cabeçalho `X-Assinatura-SHA256` traz o HMAC-SHA256 do corpo usando `IC_API_TOKEN`, para o receptor
validar a origem. Do lado do ai-sdr-voice, basta um endpoint que receba esse JSON e crie o lead no CRM
dele (o `score` 0–100 é compatível com score de lead); no sentido inverso, ele pode registrar o resultado
das ligações em `/api/v1/oportunidades/{id}/interacoes`.

---

## 7. Arquitetura

```
app/
  main.py            aplicação FastAPI (interface + API)
  config.py          configuração (.env)
  db.py, models.py   SQLAlchemy: oportunidades, interações, tarefas, eventos, aprovações, coletas, relatórios
  domain.py          vocabulário: serviços, etapas, fontes, tipos de tarefa
  services/          regras de negócio independentes
    analise.py         motor de regras (sinais, serviços, prioridade, confiança, abordagem)
    ia.py              camada opcional Claude API
    oportunidades.py   CRM
    tarefas.py         agenda
    eventos.py         avaliação de eventos, objetivo, roteiro e tarefas
    aprovacoes.py      fila de aprovação de ações externas
    rotina.py          rotina comercial semanal
    relatorios.py      relatórios diário e semanal
    integracao.py      formato de lead e webhook
  coletores/         um módulo por fonte (cnpj, noticias, diario_oficial, eventos, instagram) + executor comum
  agendador.py       jobs recorrentes (APScheduler)
  cli.py             linha de comando
  web/ + templates/  telas (Jinja) e API REST
tests/               testes por etapa
```

Fluxo de um item coletado: **coletor** lê a fonte → **executor** deduplica e registra → cria a
**oportunidade** → **motor de análise** preenche fatos, hipóteses, serviços, prioridade, confiança e
abordagem → **próxima ação** vai para a agenda → **rascunho** vai para a fila de aprovação → entra nos
**relatórios**.

Para adicionar uma fonte nova, crie uma classe em `app/coletores/` herdando de `Coletor`, implemente
`coletar()` devolvendo `Achado`s e registre em `app/coletores/__init__.py`.

---

## 8. Conformidade, privacidade e limites

- **Não presume renda, patrimônio ou perfil de investidor.** O motor ignora referências a bens e estilo
  de vida (e avisa quando aparecem) e não usa capital social nem porte de empresa para isso.
- **Só sinais profissionais públicos.** Frases sobre vida pessoal, família ou saúde são descartadas da análise.
- **Fatos x hipóteses** sempre separados; serviços são hipóteses a validar em conversa.
- **Nenhuma ação externa automática.** Mensagens, contatos, inscrições e integrações só com sua aprovação.
- **Fontes permitidas.** APIs oficiais, feeds RSS e dados abertos; páginas de agenda só com robots.txt permitindo; nada de raspagem de redes sociais.
- **Dados mínimos.** Do CNPJ não são guardados telefone nem e-mail. Os canais registrados são os profissionais e públicos.
- **LGPD:** a base legal típica para esse tratamento é o legítimo interesse, com dados públicos e
  profissionais; atenda pedidos de exclusão apagando a oportunidade (botão "Excluir"). Valide com a área
  de compliance da F5/XP as regras de comunicação (CVM/ANBIMA) antes de publicar conteúdos ou usar modelos de mensagem.
- **Limites conhecidos:** a extração automática do nome da empresa em notícias e diários é heurística
  (quando incerta, a oportunidade entra "em pesquisa"); o endereço dos dados do CNPJ pode mudar; a busca
  por hashtag do Instagram depende de aprovação da Meta.

---

## 9. Desenvolvimento e testes

```bash
pip install -r requirements.txt
pytest -q
```

Os testes cobrem cada etapa (CRM, análise, coletores com dados simulados no formato real das fontes,
eventos, automação/relatórios, integrações e API).
