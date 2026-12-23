<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/cerno-logo-dark.png">
  <img alt="Cerno" src="assets/logo/cerno-logo-light.png" width="280">
</picture>

<h3>Terminal de investigación de inversiones, de código abierto y en tu propio equipo</h3>

<p>Cotizaciones en vivo · Fundamentales a fondo · Noticias y sentimiento · Grafo de cadena de suministro · Backtester de factores · Copiloto de IA</p>

[![CI](https://github.com/moh1tt/cerno/actions/workflows/ci.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/ci.yml)
[![Install matrix](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/moh1tt/cerno/badge)](https://scorecard.dev/viewer/?uri=github.com/moh1tt/cerno)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![License: Apache-2.0 (SDK)](https://img.shields.io/badge/SDK-Apache--2.0-blue)](LICENSES/Apache-2.0.txt)

**[Demo en vivo](https://cerno.fly.dev)** · **[Documentación](https://moh1tt.github.io/cerno)** · **[Discord](https://discord.gg/8SVtaD3Ff)**

[English](README.md) · [Español](README.es.md)

</div>

---

<img src="docs/assets/cerno-hero.png" alt="Cerno, la terminal de investigación que de verdad es tuya" width="900">

---

## ¿Qué es Cerno?

Cerno es una **alternativa a Bloomberg que corre en tu propio equipo** y se levanta con un solo comando. Trae precios en vivo, reportes de la SEC, noticias y datos macro desde API con plan gratuito, hace todo el análisis localmente y lo muestra en una terminal rápida de una sola página, con tema claro y oscuro. Tus datos nunca salen de tu máquina.

**[→ Prueba la demo en cerno.fly.dev](https://cerno.fly.dev)** _(solo lectura, con datos sintéticos; no pide claves de API)_

---

## Inicio rápido

**Instalación nativa (recomendada):**

Requisitos previos: [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python) y Node 22 o superior con pnpm (`brew install node@22 && corepack enable` en macOS).

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
cp .env.example .env   # agrega claves de API (todas son opcionales)
./cerno up             # Mac / Linux
.\cerno.ps1 up         # Windows (PowerShell)
```

Abre **http://localhost:3000**. Los datos de demostración cargan de inmediato, sin claves de API.

**Docker (sin dependencias):**

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up
```

**Con el copiloto de IA local (Ollama):**

```bash
docker compose --profile llm up
```

> Tus datos viven en `./data/local` (Docker) o en `~/.cerno`. Para respaldarlos, copia esa carpeta.

---

## Funciones

<table>
<tr>
<td width="33%">

### Mercados en vivo

Cotizaciones en tiempo real, compra/venta, volumen, premercado y posmercado. Transmisión por Finnhub, Alpaca, Polygon o la repetición de demostración.

</td>
<td width="33%">

### Fundamentales a fondo

Estados financieros XBRL de la SEC tal como se conocían en cada fecha (resultados, balance y flujo de caja), con variación interanual, análisis vertical y un modelo DCF completo.

</td>
<td width="33%">

### Noticias y sentimiento

Titulares de varios proveedores, calificados en tu equipo con un modelo local de lenguaje. Ningún texto sale de tu máquina.

</td>
</tr>
<tr>
<td>

### Grafo de cadena de suministro

Relaciones de cliente, proveedor y competidor extraídas de los reportes 10-K. Muestra la exposición de primer, segundo y tercer nivel en un grafo en vivo. El simulador de choques propaga una caída de ingresos por la red.

</td>
<td>

### Filtro de acciones y backtester de factores

Filtra más de 8 000 acciones por cualquier métrica con una consulta en texto simple. Mide el IC de un factor, su IC IR y el CAGR y Sharpe de portafolios por cuantiles con un clic. `cerno notebook` abre Jupyter ya conectado a la API local.

</td>
<td>

### Copiloto de IA _(opcional)_

Asistente de investigación que usa herramientas y se apoya en los datos de Cerno: cada cifra lleva su cita. Corre en privado con Ollama, o en la nube con claves de Anthropic o compatibles con OpenAI.

</td>
</tr>
<tr>
<td>

### Análisis por sector

Gráficos de rotación relativa, mapas de calor, indicadores de amplitud y datos macro superpuestos.

</td>
<td>

### Análisis de portafolio

Importa un CSV de operaciones y sigue ganancias y pérdidas, asignación, exposición a factores y dependencias ocultas en la cadena de suministro.

</td>
<td>

### Alertas

Alertas por reglas (cruce de precio, umbral de un factor, palabra clave en noticias) por correo, Slack, Telegram, Discord o webhook.

</td>
</tr>
</table>

---

## Usa tus propias claves (gratuitas)

Cerno funciona **sin ninguna clave**: los datos de demostración y SEC EDGAR ya dan fundamentales, reportes y el grafo completo de cadena de suministro. Las claves gratuitas de estos proveedores habilitan precios en vivo, noticias y datos macro. Todas son opcionales; se agregan en **Settings › Providers** o en `.env`.

| Proveedor               | Qué habilita                             | Plan gratuito       | Registro                                                            |
| ----------------------- | ---------------------------------------- | ------------------- | ------------------------------------------------------------------- |
| Finnhub                 | Cotizaciones en vivo, barras, noticias   | 60 req/min          | [finnhub.io](https://finnhub.io)                                    |
| Alpaca                  | Barras en vivo e históricas, transmisión | Sin límite          | [alpaca.markets](https://alpaca.markets)                            |
| Financial Modeling Prep | Fundamentales, barras                    | 250 req/día         | [financialmodelingprep.com](https://site.financialmodelingprep.com) |
| Tiingo                  | Barras, noticias                         | 50 req/hora         | [tiingo.com](https://tiingo.com)                                    |
| Polygon.io              | Datos tick a tick                        | 5 req/min           | [polygon.io](https://polygon.io)                                    |
| FRED                    | 800 mil series macro                     | Sin límite          | [fred.stlouisfed.org](https://fred.stlouisfed.org)                  |
| Alpha Vantage           | Barras, fundamentales                    | 25 req/día          | [alphavantage.co](https://www.alphavantage.co)                      |
| Marketaux               | Noticias                                 | 100 req/día         | [marketaux.com](https://www.marketaux.com)                          |
| **Ollama**              | Copiloto de IA local                     | Gratis (tu GPU/CPU) | [ollama.com](https://ollama.com)                                    |
| Anthropic               | Copiloto de IA en la nube (Claude)       | Pago por uso        | [anthropic.com](https://www.anthropic.com)                          |
| Compatible con OpenAI   | Copiloto de IA en la nube                | Varía               | cualquier endpoint compatible                                       |

```bash
cp .env.example .env
# Completa las claves que quieras y luego:
docker compose up
```

Ejecuta `uv run cerno doctor` cuando quieras para ver qué proveedores responden y qué habilita cada clave.

---

## Cómo funciona

Un solo proceso de Python (FastAPI + uvicorn) sirve la SPA de React, guarda todos los datos en una carpeta local (SQLite + DuckDB) y pasa cada solicitud de datos por una capa de capacidades para plugins. El SDK de plugins es **Apache-2.0**, así que cualquiera puede publicar un proveedor de datos sin tocar el núcleo.

```
Browser  (React 19, TanStack, Tailwind v4, Lightweight Charts)
    ↕  REST + WebSocket  /ws
FastAPI  ──→  Capability Router  ──→  Provider plugins  ──→  Vendor APIs
                     ↕                                             ↕
              DuckDB  (analytics, bars, factor scores)      SEC EDGAR (free)
              SQLite  (settings, jobs, portfolio, alerts)
```

- **Privado por defecto:** escucha en `127.0.0.1`; las claves nunca se envían al navegador ni quedan en los registros
- **Liviano:** el modo ligero usa menos de 1,5 GB de RAM; la imagen de Docker pesa menos de 600 MB (sin modelos)
- **Extensible:** plugins de proveedores, registro de fórmulas y una API cliente para Jupyter

Arquitectura completa: [`docs/03-architecture.md`](docs/03-architecture.md)

---

## Requisitos

| Vía     | Requisitos                                                        |
| ------- | ----------------------------------------------------------------- |
| Docker  | Docker 24+ con Compose v2                                         |
| Nativa  | Python 3.12, Node 22, [uv](https://github.com/astral-sh/uv), pnpm |
| Windows | PowerShell 5.1 o 7, WSL2 opcional                                 |

Probado en Ubuntu 22/24, macOS 14 o superior (Apple Silicon e Intel) y Windows 11.

---

## Cómo contribuir

Cerno está hecho para extenderse. Las primeras contribuciones más comunes toman menos de una hora:

| Tipo                           | Esfuerzo    | Por dónde empezar                                                                  |
| ------------------------------ | ----------- | ---------------------------------------------------------------------------------- |
| Proveedor de datos nuevo       | ~30 líneas  | [CONTRIBUTING.md](CONTRIBUTING.md) → "Writing a provider"                          |
| Factor o fórmula nueva         | ~20 líneas  | [`docs/05-quant-methodology.md`](docs/05-quant-methodology.md)                     |
| Aristas del grafo (sin código) | 5 min       | [formulario graph_edge](.github/ISSUE_TEMPLATE/graph_edge.yml)                     |
| Detalles de interfaz o gráfico | Varía       | [Issues para empezar](https://github.com/moh1tt/cerno/labels/good%20first%20issue) |
| Traducción                     | 1 a 2 horas | Copia `README.md` a `README.<idioma>.md` y abre un PR                              |

En [CONTRIBUTING.md](CONTRIBUTING.md) está la guía completa: cómo levantar un entorno de desarrollo en tres comandos y qué se espera de cada tipo de cambio para darlo por terminado.

```bash
./cerno dev      # Vite HMR en :5173 + uvicorn --reload en :8000
uv run pytest    # pruebas de Python
pnpm test        # Vitest
pnpm e2e         # Playwright con datos de demostración
```

---

## Comunidad

- **[GitHub Discussions](https://github.com/moh1tt/cerno/discussions)**: preguntas, ideas y proyectos de la comunidad
- **[Discord](https://discord.gg/8SVtaD3Ff)**: `#help` · `#dev` · `#data` · `#showcase`
- **[Issues para empezar](https://github.com/moh1tt/cerno/labels/good%20first%20issue)**: más de 30 tareas delimitadas, listas para tomar

---

## Hoja de ruta

La fase 3 (análisis por sector, backtester y portafolio) está completa. La fase 4 agrega plugins, mercados internacionales, cadenas de opciones y proveedores de datos hechos por la comunidad. El avance está en el [tablero de GitHub](https://github.com/moh1tt/cerno/projects) o en [`docs/06-roadmap.md`](docs/06-roadmap.md).

---

## Licencia

| Componente                               | Licencia                              |
| ---------------------------------------- | ------------------------------------- |
| Aplicación (`web/`, `src/cerno/`)        | [AGPL-3.0-or-later](LICENSE)          |
| SDK de plugins (`src/cerno/plugin_sdk/`) | [Apache-2.0](LICENSES/Apache-2.0.txt) |
| Datos del grafo (`data/graph/`)          | [CC BY 4.0](data/graph/LICENSE)       |

**Cerno es software de investigación. Nada de lo que muestra es asesoría de inversión.**
