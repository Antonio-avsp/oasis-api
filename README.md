<div align="center">

# OASIS · API, IoT e Inteligência Artificial

**Observação Agroambiental Sensorizada, Inteligente e Sustentável**

Monitoramento e classificação de uvas com câmeras IoT e visão computacional<br>
Projeto Integrador **“Inteligência de Dados no Vale do São Francisco”**

[![CI/CD](https://github.com/Antonio-avsp/oasis-api/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/Antonio-avsp/oasis-api/actions/workflows/ci-cd.yml)
[![Backup](https://github.com/Antonio-avsp/oasis-api/actions/workflows/backup.yml/badge.svg)](https://github.com/Antonio-avsp/oasis-api/actions/workflows/backup.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![ONNX Runtime](https://img.shields.io/badge/ONNX_Runtime-YOLO26-005CED?logo=onnx&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Render-2496ED?logo=docker&logoColor=white)

[**Sistema publicado**](https://oasis-br.vercel.app) ·
[**Saúde da API**](https://oasis-api-apw0.onrender.com/health) ·
[Painel (frontend)](https://github.com/Antonio-avsp/oasis-painel) ·
[Banco de dados](https://github.com/Antonio-avsp/oasis-banco) ·
[Documentação de IA](docs/yolo-embrapa.md)

</div>

---

## Sobre o projeto

Acompanhar os cachos de um vinhedo ainda depende de vistorias manuais: lentas, amostrais e difíceis de comparar ao longo do tempo. A **OASIS** instala câmeras nos talhões, recebe fotos também pelo celular do produtor e transforma cada imagem em uma **leitura classificada** — quantos cachos há, qual variedade aparece e se algo merece uma visita técnica.

Este repositório reúne o **backend** da solução e tudo o que roda fora do navegador:

- **API REST** (FastAPI) com autenticação, perfis, isolamento entre exportadoras e auditoria;
- **Inteligência Artificial**: detector de cachos e classificador de variedades (YOLO26, exportados em ONNX) treinados com fotos reais da Embrapa;
- **IoT**: firmware da ESP32-CAM, integração com ThingSpeak e gateway de borda com fila offline;
- **Integrações** com a Embrapa AgroAPI (RespondeAgro e Agritec/Zarc);
- **Infraestrutura em código**: Docker, Render, Supabase, CI/CD e backup criptografado no GitHub Actions.

### Destaques

| | |
| --- | --- |
| **0,839** de mAP50 | na localização de cachos, no teste oficial do Embrapa WGISD (e **0,951** em fotos de perto) |
| **98,3%** de acerto | na variedade pela foto (57 de 58 fotos de teste) |
| **75% → 1,4%** | de falsos alarmes da análise de cor após calibração com fotos reais |
| **59 ms** por foto | de inferência em CPU, sem PyTorch na imagem de produção |
| **185 testes** | automatizados, executados a cada push junto com build Docker e varredura de segredos |
| **US$ 0/mês** | em produção, com todos os serviços em planos gratuitos |

## Sumário

- [Arquitetura](#arquitetura)
- [Inteligência Artificial](#inteligência-artificial)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Tecnologias](#tecnologias)
- [Como executar](#como-executar)
- [Configuração](#configuração)
- [API](#api)
- [Importação de dados](#importação-de-dados)
- [Integrações externas](#integrações-externas)
- [Nuvem e implantação](#nuvem-e-implantação)
- [Segurança](#segurança)
- [Testes e qualidade](#testes-e-qualidade)
- [Documentação](#documentação)
- [Limitações conhecidas](#limitações-conhecidas)
- [Equipe](#equipe)

## Arquitetura

```mermaid
flowchart LR
  subgraph Campo["Campo (device)"]
    CAM["ESP32-CAM<br/>+ DHT22"]
    TS["Sensores<br/>ThingSpeak"]
  end
  subgraph Borda["Borda (edge)"]
    GW["Gateway<br/>brilho · nitidez · fila offline"]
  end
  subgraph Nuvem["Nuvem"]
    API["API FastAPI<br/>+ YOLO (ONNX)"]
    DB[("PostgreSQL<br/>Supabase")]
    ST[("Fotos<br/>Supabase Storage")]
  end
  FE["Painel React<br/>Vercel"]
  USR["Produtor / técnico"]
  EMB["Embrapa AgroAPI"]

  CAM -- "HTTP / MQTT" --> GW -- "HTTPS + token do dispositivo" --> API
  USR -- HTTPS --> FE -- "HTTPS + JWT" --> API
  API --> DB
  API -- "S3 assinado" --> ST
  API -- "REST" --> TS
  API -- "OAuth2" --> EMB
```

| Repositório | Papel | Hospedagem |
| --- | --- | --- |
| **[oasis-api](https://github.com/Antonio-avsp/oasis-api)** (este) | API, IA, IoT, integrações e infraestrutura | Render (Docker) + Supabase |
| [oasis-painel](https://github.com/Antonio-avsp/oasis-painel) | Aplicação web (React + TypeScript) | Vercel |
| [oasis-banco](https://github.com/Antonio-avsp/oasis-banco) | Modelo de dados, scripts SQL, visões e consultas | PostgreSQL / MySQL |

### Fluxo de uma foto

```
foto (câmera ou upload) ──▶ POST /api/v1/ingest
   validação · remoção de EXIF/GPS · letterbox 640 px
      ──▶ YOLO26n (cachos) ──▶ YOLO26n-cls (variedade, votação entre cachos)
      ──▶ análise de cor dentro de cada cacho (limiares calibrados)
      ──▶ qualidade → classificação (APROVADA · EM OBSERVAÇÃO · REVISÃO NECESSÁRIA)
      ──▶ PostgreSQL + Storage ──▶ painel, dashboard, histórico e recomendações da Embrapa
```

## Inteligência Artificial

Os modelos foram treinados com o **Embrapa WGISD** — 300 fotografias reais de campo com 4.430 cachos anotados manualmente — e rodam dentro da API com **ONNX Runtime**, em CPU.

| Modelo | Tarefa | Arquitetura | Resultado no teste |
| --- | --- | --- | --- |
| [`models/oasis-cachos.onnx`](models/oasis-cachos.json) | Localizar cachos de uva | YOLO26n (2,4 M parâmetros), versão 2.0.0 | WGISD: mAP50 **0,839** · F1 80,4% · fotos de perto: mAP50 **0,951** · recall 91% |
| [`models/oasis-variedades.onnx`](models/oasis-variedades.json) | Prever a variedade (5 do WGISD) | YOLO26n-cls | **98,3%** por foto · 93,7% por cacho |
| Análise de cor (regra) | Manchas, mofo e bagas fora de cor | HSV dentro de cada cacho | falso alarme de **1,4%** em cachos sadios |

Cada modelo vem com uma **ficha** (`.json`) com SHA-256, dados de treino, métricas e limitações. A API só carrega um modelo se o hash conferir e as classes forem compatíveis; para trocar de modelo basta publicar um novo par `.onnx` + `.json`, sem mudar código.

| Detecções | Qualidade | Classificação |
| --- | --- | --- |
| Só cachos | Boa | **APROVADA** |
| Anomalia leve (`maturacao_desigual`, `baga_irregular`, `mancha_leve`) | Atenção | **EM OBSERVAÇÃO** |
| Anomalia grave (`podridao`, `baga_murcha`, `lesao`) | Necessita atenção | **REVISÃO NECESSÁRIA** |
| Nenhum cacho identificado | Atenção | **EM OBSERVAÇÃO** (orienta revisar enquadramento e luz) |

Pipeline completo de dados, treino, avaliação e exportação: [`ml/README.md`](ml/README.md) · Documentação técnica: [`docs/yolo-embrapa.md`](docs/yolo-embrapa.md).

<details>
<summary><b>Detalhes da análise de imagem</b></summary>

O fluxo de `/ingest`: validação do arquivo (JPEG/PNG/WEBP, limite de tamanho, proteção contra imagens gigantes) → correção de orientação e **remoção de EXIF/GPS** → detector → classificação → gravação da imagem (máx. 1600 px) e da miniatura (360 px) → leitura com código `OA-00001`.

`app/services/detector.py` tem três implementações:

- **YOLO de cachos em ONNX** (`yolo`, padrão): localiza os cachos; o classificador de variedades analisa o recorte de cada cacho e a foto recebe a variedade por votação ponderada. A variedade oficial continua sendo a do talhão — a tela compara as duas. Dentro de cada cacho detectado (até 12), a análise de cor aponta manchas, mofo e bagas fora de cor, com limiares calibrados em cachos reais (`ml/reports/calibracao_cor.json`).
- **Análise de cor** (`color`, contingência sem modelo): segmentação HSV na imagem inteira. Avaliada com as fotos do WGISD, **não localiza cachos** e aponta anomalias na maioria das fotos — por isso só é usada se o modelo não puder ser carregado.
- **YOLO completo** (`.pt` com as 12 classes de `ml/dataset.yaml`): reservado ao modelo futuro, treinado com o dataset próprio do Vale.

No modo `auto`, qualquer falha ao carregar o modelo volta para a análise de cor e fica registrada no log; no modo `yolo`, a API não inicia. A análise roda fora do laço de eventos, com limite de `OASIS_ANALYSIS_TIMEOUT_SECONDS` (504 se exceder); falhas do detector devolvem 503 sem gravar a leitura. Anomalias com confiança abaixo de 0,5 são ignoradas. `GET /api/v1/analysis/model` informa o modelo em uso, a ficha, o que cada parte da análise decide e as limitações.

</details>

## Estrutura do repositório

```
oasis-api/
├── app/                      # API FastAPI
│   ├── main.py               #   inicialização, CORS, cabeçalhos de segurança, erros em português
│   ├── config.py             #   configurações (.env) e validação de produção
│   ├── models.py             #   modelo relacional (SQLAlchemy) — espelha o oasis-banco
│   ├── schemas.py            #   contrato JSON (camelCase), o mesmo tipado no frontend
│   ├── rbac.py               #   matriz de permissões, isolamento por organização, auditoria
│   ├── routers/              #   auth, users, organizations, sensors, ingest, readings,
│   │                         #   stats, imports, system, integrations
│   ├── services/             #   detector (YOLO/ONNX), classifier, storage (local/S3), imports,
│   │                         #   thingspeak, embrapa, sanitize, sensors, audit, model_card
│   ├── seed.py · cli.py      #   catálogo, primeiro administrador e comandos administrativos
│   └── demo.py               #   dados de demonstração sob comando (identificados como tal)
├── ml/                       # coleta (Embrapa WGISD), preparo, treino, avaliação, exportação ONNX
│   └── reports/              #   relatórios versionados: métricas, matrizes, curvas, calibração
├── models/                   # modelos publicados (.onnx) + fichas (.json)
├── iot/
│   ├── esp32-cam/            # firmware: captura, NTP, DHT22, HTTP multipart ou MQTT, deep sleep
│   └── esp32-thingspeak/     # firmware dos sensores que publicam no ThingSpeak
├── edge/                     # gateway de borda: qualidade da imagem, redimensionamento, fila offline
├── deploy/                   # Caddy (HTTPS), backup/restauração e papéis do Supabase
├── docs/                     # nuvem, produção, segurança e documentação de IA
├── tests/                    # 185 testes (Pytest)
├── .github/workflows/        # CI/CD (testes, Docker, gitleaks, deploy) e backup diário
├── Dockerfile · docker-compose.yml · docker-compose.prod.yml · render.yaml
└── requirements*.txt         # API · desenvolvimento · treinamento (ml)
```

## Tecnologias

| Camada | Tecnologias |
| --- | --- |
| API | Python 3.11, FastAPI, Pydantic, SQLAlchemy 2, PyJWT, Uvicorn |
| IA | Ultralytics YOLO26 (treino), PyTorch (treino), ONNX / ONNX Runtime (produção), NumPy, Pillow |
| Dados | PostgreSQL (Supabase), MySQL/MariaDB e SQLite (desenvolvimento), armazenamento S3 |
| IoT | ESP32-CAM (Arduino), DHT22, MQTT, ThingSpeak |
| Integrações | Embrapa AgroAPI (OAuth2): RespondeAgro v1 e Agritec v2 |
| Infraestrutura | Docker, Render, Supabase, Vercel, GitHub Actions, gitleaks, Caddy |
| Qualidade | Pytest, `httpx.MockTransport` (integrações simuladas), CI a cada push |

## Como executar

### Ambiente local

```bash
python -m venv .venv
source .venv/bin/activate            # Windows (Git Bash): source .venv/Scripts/activate
pip install -r requirements-dev.txt
cp .env.example .env                 # defina JWT_SECRET (e, se quiser, OASIS_ADMIN_PASSWORD)
python -m uvicorn app.main:app --reload
```

- API: http://localhost:8000 · documentação interativa (fora de produção): http://localhost:8000/docs
- Frontend: no [oasis-painel](https://github.com/Antonio-avsp/oasis-painel), `npm run dev` já encaminha `/api` para `localhost:8000`.

Na primeira execução a API cria as tabelas, o catálogo de variedades e o **administrador inicial** (`OASIS_ADMIN_EMAIL`). Se `OASIS_ADMIN_PASSWORD` estiver vazio, uma senha aleatória é exibida **uma única vez** no terminal — troque-a em *Minha conta*. Nenhum sensor ou leitura é criado automaticamente.

### Com Docker e PostgreSQL

```bash
git clone https://github.com/Antonio-avsp/oasis-banco ../oasis-banco
cp .env.example .env               # defina JWT_SECRET, POSTGRES_PASSWORD e OASIS_ADMIN_PASSWORD
docker compose up --build          # API :8000 · edge :8081 · Postgres 127.0.0.1:5432
```

### Servidor próprio com HTTPS

```bash
cp .env.example .env    # OASIS_DOMAIN, JWT_SECRET, POSTGRES_PASSWORD, OASIS_ADMIN_PASSWORD e CORS_ORIGINS
docker compose -f docker-compose.prod.yml up -d --build   # Caddy :80/:443 → API → PostgreSQL
deploy/backup.sh                                          # banco + fotos (agende no cron)
```

Só o Caddy publica portas; ele emite e renova o certificado e aplica HSTS. Passo a passo em [`docs/producao.md`](docs/producao.md).

### Enviando uma foto pelo terminal

```bash
# código e token exibidos ao cadastrar o sensor no painel
curl -X POST http://localhost:8000/api/v1/ingest \
  -H "X-Device-Token: $TOKEN_DO_SENSOR" \
  -F sensor_id=S-001 -F image=@uva.jpg
```

### Comandos administrativos

```bash
python -m app.cli create-user --name "Maria Lima" --email maria@empresa.com --role gestor
python -m app.cli reset-password --email maria@empresa.com
python -m app.cli check-config        # valida as configurações de produção
python -m app.cli check-integrations  # consulta ThingSpeak e Embrapa de verdade
python -m app.cli seed-demo --days 30 # dados SINTÉTICOS (sensores DEMO-01..03, origem "demonstracao")
python -m app.cli clear-demo          # remove os dados de demonstração
python -m app.cli export-dataset      # fotos de campo + pré-anotações para Label Studio/CVAT
python -m app.cli baixar-fotos        # cópia local das fotos (disco ou bucket S3)
```

Os dados de demonstração existem apenas para apresentar a interface sem hardware: não têm coordenadas nem imagens, aparecem como “Demonstração” no painel e não entram nos números da página pública.

## Configuração

Todas as configurações vêm de variáveis de ambiente (ou do `.env`). O modelo sem valores reais está em [`.env.example`](.env.example). Em `ENVIRONMENT=production` a API se recusa a iniciar com configuração insegura.

<details>
<summary><b>Variáveis de ambiente</b></summary>

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Em `production`, a API não sobe com configuração insegura e desativa `/docs` |
| `DATABASE_URL` | `sqlite:///./oasis.db` | Banco (SQLite, PostgreSQL ou MySQL) |
| `JWT_SECRET` | valor de desenvolvimento | Segredo dos tokens (≥ 32 caracteres em produção) |
| `JWT_EXPIRES_MINUTES` | `480` | Validade da sessão |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_LOCK_MINUTES` | `5` / `15` | Bloqueio após tentativas de login falhas |
| `OASIS_ADMIN_EMAIL` / `_NAME` / `_PASSWORD` | `admin@oasis.agr.br` / … / vazio | Administrador inicial (só usado se não houver nenhum administrador) |
| `OASIS_DETECTOR` | `auto` | `auto` (YOLO se o modelo existir, senão cor), `color` ou `yolo` |
| `OASIS_MODEL_PATH` | `models/oasis-cachos.onnx` | Modelo ONNX + ficha `.json` (ou pesos Ultralytics `.pt`) |
| `OASIS_MODEL_CONFIDENCE` | vazio | Confiança mínima; vazio = limiar da ficha (escolhido na validação) |
| `OASIS_VARIETY_MODEL_PATH` | `models/oasis-variedades.onnx` | Classificador de variedades; vazio = sem previsão de variedade |
| `OASIS_ANALYSIS_TIMEOUT_SECONDS` | `30` | Tempo máximo da análise de uma imagem |
| `OASIS_MAX_CONCURRENT_ANALYSES` | `2` | Análises simultâneas; as demais esperam (`1` em instâncias de 512 MB) |
| `OASIS_TIMEZONE` | `America/Recife` | Fuso dos filtros e gráficos por dia/hora |
| `OASIS_FARM_NAME` | vazio | Nome da propriedade exibido no painel |
| `STORAGE_BACKEND` | `local` | `local` (`STORAGE_DIR`) ou `s3` (Supabase Storage, R2, B2, MinIO, AWS) |
| `STORAGE_DIR` | `storage` | Pasta das imagens e miniaturas (backend `local`) |
| `S3_ENDPOINT_URL` / `S3_REGION` / `S3_BUCKET` / `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` | vazios | Bucket das fotos (backend `s3`) |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `20` | Conexões com o banco (`3` / `2` no pooler gratuito do Supabase) |
| `CORS_ORIGINS` | `http://localhost:5173,…` | Origens do frontend |
| `CLIENT_IP_HEADER` | vazio | Cabeçalho com o IP real do visitante (Render: `true-client-ip,cf-connecting-ip`) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies confiáveis para `X-Forwarded-For`/`-Proto` |
| `OASIS_DOMAIN` | vazio | Domínio usado pelo Caddy no `docker-compose.prod.yml` |
| `MAX_UPLOAD_MB` / `MAX_IMPORT_MB` / `MAX_IMPORT_ROWS` | `8` / `10` / `20000` | Limites de envio |
| `SENSOR_OFFLINE_FACTOR` | `3` | Offline após N × intervalo de captura sem comunicação |
| `PUBLIC_READ` | `false` | Leitura sem login (proibido em produção) |
| `THINGSPEAK_CHANNEL_ID` / `THINGSPEAK_READ_API_KEY` | vazios | Canal do ThingSpeak (a chave só para canal privado) |
| `THINGSPEAK_CACHE_SECONDS` / `THINGSPEAK_REFRESH_SECONDS` | `15` / `60` | Cache no servidor e atualização do painel |
| `THINGSPEAK_FIELD_UNITS` | vazio | Unidades dos campos (`field1=°C,field2=%`) |
| `THINGSPEAK_API_URL` / `THINGSPEAK_TIMEOUT_SECONDS` | `https://api.thingspeak.com` / `10` | Endereço e tempo limite |
| `EMBRAPA_CONSUMER_KEY` / `EMBRAPA_CONSUMER_SECRET` | vazios | Credenciais da aplicação na AgroAPI |
| `EMBRAPA_CACHE_HOURS` / `EMBRAPA_AGRITEC_CACHE_HOURS` | `24` / `168` | Cache do RespondeAgro e do Agritec |
| `EMBRAPA_BOOK_ID` | `uva` | Livro da Coleção 500 Perguntas 500 Respostas |
| `EMBRAPA_RATE_LIMIT_PER_MINUTE` | `30` | Consultas públicas à Embrapa por IP e por minuto |
| `EMBRAPA_API_URL` / `EMBRAPA_TIMEOUT_SECONDS` | `https://api.cnptia.embrapa.br` / `15` | Endereço e tempo limite |

</details>

## API

Base: `/api/v1`. O JSON é em **camelCase**, erros sempre trazem `detail` em português e as caixas de detecção seguem o padrão YOLO normalizado (`x, y, largura, altura`, entre 0 e 1).

<details>
<summary><b>Endpoints</b></summary>

| Método | Rota | Acesso | Descrição |
| --- | --- | --- | --- |
| POST | `/auth/login` | público | Login (bloqueio após tentativas falhas) → `accessToken`, `expiresIn`, `user` |
| GET | `/auth/me` | autenticado | Usuário atual e permissões |
| POST | `/auth/password` | autenticado | Troca da própria senha |
| GET · POST · PATCH | `/users` · `/users/{id}` | admin | Usuários: criar, alterar perfil, desativar, redefinir senha |
| GET | `/sensors` · `/sensors/{id}` | autenticado | Sensores com status calculado, nº de análises e última leitura |
| POST · PATCH | `/sensors` · `/sensors/{id}` | admin, gestor | Cadastro e edição (o token do dispositivo é exibido uma vez) |
| DELETE | `/sensors/{id}` | admin, gestor | Exclui sensor **sem análises**; com análises responde 409 e orienta desativar |
| POST | `/sensors/{id}/token` | admin, gestor | Gera novo token e invalida o anterior |
| POST | `/sensors/{id}/heartbeat` | dispositivo | Bateria, sinal, firmware, temperatura e umidade |
| POST · GET | `/sensors/{id}/environment` | dispositivo/usuário · autenticado | Medições ambientais |
| GET | `/sensors/{id}/telemetry` | autenticado | Histórico de bateria e sinal |
| POST | `/ingest` | dispositivo (`X-Device-Token`) ou usuário | Recebe a imagem, analisa, classifica e grava |
| GET | `/readings` | autenticado | Histórico paginado com filtros (`days`, `dateFrom`, `dateTo`, `sensorId`, `varietyId`, `quality`, `classification`, `maturation`, `block`, `source`, `q`) |
| GET | `/readings/export` | autenticado | CSV com os mesmos filtros |
| GET · DELETE | `/readings/{codigo}` | autenticado · admin, gestor | Detalhe / exclusão |
| GET | `/readings/{codigo}/image[?size=thumb]` | autenticado | Imagem processada ou miniatura |
| GET | `/readings/{codigo}/embrapa` | leitura (limitado por IP) | Anomalias da leitura cruzadas com o livro de uva do RespondeAgro |
| GET | `/stats/summary` · `/stats/by-day` · `/stats/by-hour` | autenticado | Indicadores e séries (período atual × anterior) |
| GET | `/stats/breakdown?by=` · `/stats/environment` | autenticado | Totais por dimensão · médias ambientais diárias |
| POST | `/imports/preview` · `/imports` | admin, gestor | Valida o arquivo sem gravar · grava em uma transação |
| GET | `/imports` · `/imports/{id}` · `/imports/templates/{tipo}` | admin, gestor | Histórico e modelos CSV |
| GET | `/varieties` · `/public/overview` · `/public/integrations` | público | Catálogo, números agregados e situação das integrações |
| GET | `/system/status` · `/audit` | admin | Estado do sistema e trilha de auditoria |
| GET | `/analysis/model` | autenticado | Modelo em uso, ficha, classes, limites e limitações |
| GET | `/iot/thingspeak?period=recent\|24h\|7d\|30d` | autenticado | Canal do ThingSpeak: campos, últimos valores e série |
| GET | `/embrapa/questions` · `/embrapa/questions/{id}` · `/embrapa/books` | público (limitado por IP) | RespondeAgro |
| GET | `/embrapa/zarc/cultures` · `/embrapa/zarc` · `/embrapa/municipalities` | público (limitado por IP) | Zarc (Agritec v2) para o Submédio São Francisco |
| GET | `/health` | público | Estado da API, do banco e commit no ar (503 se o banco cair) |

</details>

## Importação de dados

Formatos **CSV** (`;`, `,` ou tabulação; UTF-8 ou Latin-1), **Excel .xlsx** e **JSON**, para três tipos: `readings` (leituras históricas), `sensors` (cadastro) e `environment` (medições). Cabeçalhos em português são reconhecidos (`data_hora`, `qualidade`, `variedade`, `temperatura`…), assim como datas em `dd/mm/aaaa hh:mm` ou ISO e números com vírgula decimal.

Cada linha é validada (sensor e variedade cadastrados, datas não futuras, faixas numéricas, coerência qualidade × classificação); duplicados no arquivo e no banco são identificados e podem ser ignorados ou atualizados. A gravação ocorre em uma transação e fica registrada em `import_jobs` (com os erros por linha) e na auditoria. Campos opcionais ausentes recebem valores explícitos, nunca estimados.

## Integrações externas

Todas passam pela API: o navegador nunca recebe chaves. Sem credenciais, o painel informa o que falta — nada é simulado.

<details>
<summary><b>ThingSpeak (monitoramento IoT)</b></summary>

- `GET /api/v1/iot/thingspeak` consulta `channels/{THINGSPEAK_CHANNEL_ID}/feeds.json` ([documentação](https://www.mathworks.com/help/thingspeak/readdata.html)). Canal público precisa só do ID; canal privado, também da Read API Key.
- Períodos: `recent` (últimos N registros) e `24h`/`7d`/`30d` com `timescale`. Localização por `lat`/`long`, campos `Latitude`/`Longitude` ou posição fixa do canal.
- Campos `field1`…`field8` com os nomes do canal; unidades via `THINGSPEAK_FIELD_UNITS`. Cache mínimo de 15 s; os valores não são gravados no banco.
- Falhas tratadas (acesso negado, canal inexistente, limite, tempo esgotado, JSON inválido); se houver resposta válida de até 1 h, ela é devolvida com `stale: true`.

</details>

<details>
<summary><b>Embrapa AgroAPI (RespondeAgro e Agritec)</b></summary>

- **Autenticação:** OAuth2 *client credentials* em `https://api.cnptia.embrapa.br/token`; token de 3.600 s guardado em memória e renovado sozinho.
- **RespondeAgro v1:** busca na Coleção 500 Perguntas 500 Respostas (livro `uva` ou toda a coleção) e detalhe por ID. HTML sanitizado por lista de permissões.
- **Agritec v2:** culturas de uva e janelas de plantio do Zarc para municípios do Submédio São Francisco.
- **Detecção → recomendação:** cada anomalia apontada numa leitura vira uma busca no livro de uva; as respostas aparecem como recomendações na página da leitura.
- **Limites:** cache de 24 h (RespondeAgro) e 7 dias (Agritec), 30 consultas públicas por minuto por IP e reaproveitamento da última resposta se a AgroAPI falhar.

</details>

## Nuvem e implantação

Sistema publicado em nuvem pública, com vários provedores (multicloud), todos em planos gratuitos. Detalhamento completo em [`docs/nuvem.md`](docs/nuvem.md).

**1. Sistema publicado**

| O quê | Endereço |
| --- | --- |
| Sistema (painel) | https://oasis-br.vercel.app |
| API | https://oasis-api-apw0.onrender.com |
| Saúde | https://oasis-api-apw0.onrender.com/health |

**2. Provedores, serviços e modelo de serviço**

| Componente | Serviço | Modelo |
| --- | --- | --- |
| Frontend React | Vercel (Hobby) | PaaS |
| API FastAPI + YOLO (Docker) | Render Web Service (Free) | PaaS |
| Banco PostgreSQL | Supabase Database (Free) | PaaS (banco gerenciado) |
| Fotos | Supabase Storage, API S3 (bucket privado) | PaaS (armazenamento de objetos) |
| CI/CD e backups | GitHub Actions | SaaS |

**3. Diagrama da implantação**

```mermaid
flowchart LR
  CAM["ESP32-CAM"] -- "HTTP (rede da fazenda)" --> GW["Gateway de edge"]
  NAV["Navegador"] -- HTTPS --> FE["Vercel<br/>frontend"]
  NAV -- "HTTPS · JWT" --> API["Render<br/>API + YOLO"]
  GW -- "HTTPS · token" --> API
  API -- "TLS · oasis_api" --> DB[("Supabase<br/>PostgreSQL")]
  API -- "S3 assinado" --> ST[("Supabase Storage<br/>oasis-fotos")]
  GHA["GitHub Actions"] -- "deploy hook" --> API
  GHA -- "vercel deploy" --> FE
  GHA -- "backup criptografado" --> DB
```

**4. Pipeline:** [`ci-cd.yml`](.github/workflows/ci-cd.yml) roda, a cada push e pull request, instalação e testes (Pytest), build da imagem Docker com teste do `/health` e varredura de segredos (gitleaks em todo o histórico). Na `main`, se tudo passar, dispara o deploy no Render e espera o `/health` mostrar o commit novo. O backup diário (banco todo dia; fotos aos domingos), criptografado com AES-256, está em [`backup.yml`](.github/workflows/backup.yml). Infraestrutura em código: [`render.yaml`](render.yaml), [`Dockerfile`](Dockerfile) e [`deploy/supabase/papeis.sql`](deploy/supabase/papeis.sql).

**5. Deploy do zero:** Supabase → Render → ambientes e segredos do GitHub → Vercel. Passo a passo em [`docs/nuvem.md`, seção 5](docs/nuvem.md#5-deploy-do-zero).

**6. Variáveis e segredos:** os segredos de produção ficam só no Render (`DATABASE_URL`, `S3_*`, `OASIS_ADMIN_*`, `CORS_ORIGINS`) e nos ambientes `producao` e `backup` do GitHub (`RENDER_DEPLOY_HOOK_URL`, `OASIS_BACKUP_*`). Diferenças entre desenvolvimento e produção: [`docs/nuvem.md`, seção 6](docs/nuvem.md#6-variáveis-de-ambiente).

**7. Logs e saúde:** `GET /health` informa API, banco e commit no ar (503 se o banco cair); o Render usa esse endpoint como health check (só troca a versão no ar quando ele responde) e o job de deploy confere nele o commit publicado. Logs: Render (API), Vercel (site), Supabase (banco e bucket) e GitHub Actions (pipeline e backups).

**8. Custos:** **US$ 0/mês** no uso atual. Com 10× mais usuários, cerca de **US$ 52/mês** (Render Standard e Supabase Pro). Premissas em [`docs/nuvem.md`, seção 11](docs/nuvem.md#11-custos).

## Segurança

- **Autenticação:** senhas com PBKDF2-SHA256 (240 mil iterações) e política mínima, JWT com expiração, bloqueio de login por e-mail e IP.
- **Autorização:** perfis `admin`, `gestor` (exportadora) e `operador` verificados no servidor por uma matriz única (`app/rbac.py`), com **isolamento entre exportadoras** e acessos negados registrados na auditoria.
- **Dispositivos:** token individual por sensor, exibido uma única vez e guardado como hash.
- **Aplicação:** CORS restrito, CSP, HSTS, `nosniff`, `X-Frame-Options`, `Cache-Control: no-store`, consultas parametrizadas, CSV protegido contra injeção de fórmulas, imagens reprocessadas e sem metadados.
- **Infraestrutura:** usuário de banco com privilégio mínimo (`oasis_api`) e outro só leitura para backup (`oasis_backup`), bucket privado acessado só pela API, com requisições S3 assinadas, segredos fora do repositório e varredura de segredos no CI.

Matriz de permissões, testes e roteiro de demonstração: [`docs/seguranca.md`](docs/seguranca.md).

## Testes e qualidade

```bash
python -m pytest -q        # 185 testes
```

A suíte cobre API, segurança (RBAC, isolamento, senhas, criptografia e segredos), importação, análise de imagem, modelo ONNX publicado, pipeline de dados, fluxo de anotação, edge e integrações. Nenhum serviço externo é chamado: ThingSpeak e Embrapa são simulados com `httpx.MockTransport`, com respostas no formato da documentação oficial.

## Documentação

| Documento | Conteúdo |
| --- | --- |
| [`docs/yolo-embrapa.md`](docs/yolo-embrapa.md) | Fontes da Embrapa, dataset, treinamento, métricas, integração e limitações dos modelos |
| [`ml/README.md`](ml/README.md) | Como coletar, preparar, treinar, avaliar e publicar os modelos |
| [`docs/nuvem.md`](docs/nuvem.md) | Arquitetura em nuvem, deploy do zero, variáveis, backups e custos |
| [`docs/producao.md`](docs/producao.md) | Implantação em servidor próprio com Docker e HTTPS |
| [`docs/seguranca.md`](docs/seguranca.md) | Controles de segurança, matriz RBAC e testes |
| [`iot/esp32-cam/README.md`](iot/esp32-cam/README.md) · [`edge/README.md`](edge/README.md) | Firmware da câmera e gateway de borda |

## Limitações conhecidas

- **Modelos:** treinados só com o WGISD (um vinhedo em Espírito Santo do Pinhal-SP, duas datas, duas câmeras). Ainda não foram avaliados com fotos do Vale do São Francisco nem das câmeras ESP32-CAM. O classificador conhece 5 variedades, das quais só Cabernet Sauvignon e Syrah estão no catálogo.
- **Qualidade e doenças:** não há modelo treinado — as anomalias vêm de uma regra de cor calibrada. Um dataset próprio, anotado por um responsável técnico, já pode ser gerado com `python -m app.cli export-dataset` (ver [`ml/README.md`](ml/README.md)).
- **Licença dos pesos:** uso não comercial (derivados do WGISD, CC BY-NC-SA 4.0).
- **Escala:** cache e limite de requisições são por processo; com várias instâncias, usar Redis. No plano gratuito do Render, a análise de uma foto leva alguns segundos.

## Equipe

| Integrante |
| --- |
| Antonio Vinícius |
| Renan Souza |
| Lucas Vinícius |
| Vitória Barboza |

---

<div align="center">

Dados de treino: **Embrapa WGISD** — Santos, T. T. *et al.*, Embrapa Informática Agropecuária (CC BY-NC-SA 4.0).<br>
A classificação é baseada na análise computacional da imagem e **não substitui a avaliação agronômica profissional**.

</div>
