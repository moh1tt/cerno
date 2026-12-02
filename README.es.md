<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/cerno-logo-dark.png">
  <img alt="Cerno" src="assets/logo/cerno-logo-light.png" width="320">
</picture>

# Cerno

[English](README.md) · **Español**

**La terminal de investigación de código abierto para inversionistas.**

Datos en vivo · Fundamentales a fondo · Noticias y sentimiento · Grafo de la cadena de suministro · Backtester de factores · Copilot con IA

[![CI](https://github.com/moh1tt/cerno/actions/workflows/ci.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/ci.yml)
[![Install matrix](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![License: Apache-2.0 (SDK)](https://img.shields.io/badge/SDK-Apache--2.0-blue)](LICENSES/Apache-2.0.txt)

</div>

> Esta es una traducción del [README en inglés](README.md), que es el que manda si algo no coincide.

---

## Inicio rápido

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up          # → http://localhost:3000  (demo data, no keys needed)
```

```bash
# No Docker? With uv + Node 22:
./cerno up                 # Mac / Linux
.\cerno.ps1 up             # Windows (PowerShell)
```

```bash
# Local AI Copilot (Ollama):
docker compose --profile llm up
```

Tus datos viven en `./data/local` (Docker) o en `~/.cerno`. Para hacer una copia de seguridad, copia esa carpeta.

---

## Funciones

<table>
<tr>
<td>

**Mercados en vivo**

Cotizaciones en tiempo real, compra/venta (bid/ask), volumen, preapertura y poscierre. Transmisión con Finnhub, Alpaca, Polygon o una repetición de demostración.

</td>
<td>

**Fundamentales a fondo**

Datos XBRL de la SEC con su fecha de corte (point-in-time): estado de resultados, balance general y flujo de caja, con variación interanual, ratios porcentuales (common-size) y un modelo DCF.

</td>
<td>

**Noticias y sentimiento**

Titulares de varios proveedores, calificados en tu propio equipo. Ningún dato sale de tu máquina.

</td>
</tr>
<tr>
<td>

**Rotación sectorial**

Gráficos de rotación relativa, mapas de calor, indicadores de amplitud del mercado y capas macroeconómicas.

</td>
<td>

**Grafo de la cadena de suministro (niveles 1/2/3)**

Relaciones con clientes, proveedores y competidores extraídas de los informes 10-K de la SEC. El simulador de choques propaga una caída de ingresos por todo el grafo.

</td>
<td>

**Screener y backtester de factores**

Filtra más de 8.000 acciones por cualquier métrica. Mide el IC y el IC IR de un factor, y el CAGR y el Sharpe de portafolios por cuantiles, con un clic. `cerno notebook` abre Jupyter con un cliente ya conectado.

</td>
</tr>
<tr>
<td>

**Copilot con IA** *(opcional)*

Asistente de investigación que usa herramientas y se apoya en los datos del propio Cerno: cada cifra lleva su cita. Corre en local con Ollama (privado) o con claves en la nube de Anthropic o compatibles con OpenAI.

</td>
<td>

**Análisis de portafolio**

Importa un CSV de operaciones y sigue la ganancia o pérdida (P&L), la asignación, la exposición a factores y las dependencias ocultas en la cadena de suministro.

</td>
<td>

**Alertas**

Alertas por reglas (cruce de precio, umbral de un factor, palabra clave en noticias) que llegan por correo, Slack, Telegram o webhook.

</td>
</tr>
</table>

---

## Trae tus propias claves (gratis)

Cerno funciona **sin ninguna clave**: los datos de demostración más SEC EDGAR te dan fundamentales, informes y el grafo de la cadena de suministro. Las claves gratis de los proveedores de abajo habilitan precios en vivo, noticias y datos macroeconómicos. Todas son opcionales; agrégalas en Settings › Providers o en `.env`.

| Proveedor | Qué habilita | Plan gratis | Registro |
|----------|----------------|-----------|--------|
| Finnhub | Cotizaciones en vivo, barras, noticias | 60 solicitudes/min | [finnhub.io](https://finnhub.io) |
| Alpaca | Barras en vivo e históricas, transmisión | Gratis sin límite | [alpaca.markets](https://alpaca.markets) |
| Financial Modeling Prep | Fundamentales, barras | 250 solicitudes/día | [financialmodelingprep.com](https://site.financialmodelingprep.com) |
| Tiingo | Barras, noticias | 50 solicitudes/hora | [tiingo.com](https://tiingo.com) |
| Polygon.io | Datos tick a tick | 5 solicitudes/min | [polygon.io](https://polygon.io) |
| FRED | 800 mil series macroeconómicas | Gratis sin límite | [fred.stlouisfed.org](https://fred.stlouisfed.org) |
| Alpha Vantage | Barras, fundamentales | 25 solicitudes/día | [alphavantage.co](https://www.alphavantage.co) |
| Marketaux | Noticias | 100 solicitudes/día | [marketaux.com](https://www.marketaux.com) |
| **Ollama** | Copilot con IA local | Gratis (corre en tu GPU/CPU) | [ollama.com](https://ollama.com) |
| Anthropic | Copilot con IA en la nube (Claude) | Pago por uso | [anthropic.com](https://www.anthropic.com) |
| Compatible con OpenAI | Copilot con IA en la nube | Depende | [openai.com](https://openai.com) o cualquier endpoint compatible |

Copia `.env.example` a `.env` y llena las claves que quieras:

```bash
cp .env.example .env
# edit .env, then restart
docker compose up
```

---

## Cómo funciona

Un solo proceso de Python (FastAPI + uvicorn) sirve una aplicación React, guarda todo en una sola carpeta local (SQLite + DuckDB) y se comunica con los proveedores de datos por medio de plugins. El SDK de plugins es Apache-2.0, así que cualquiera puede publicar un proveedor sin tocar el núcleo.

```
Browser (React 19, TanStack, Tailwind v4)
    ↕ REST + WebSocket (/ws)
FastAPI  →  Capability Router  →  Provider plugins
                 ↕                      ↕
            DuckDB (analytics)      Vendor APIs
            SQLite (settings, jobs)
```

Arquitectura completa: [`docs/03-architecture.md`](docs/03-architecture.md) · [Sitio de documentación](https://moh1tt.github.io/cerno)

---

## Capturas

*Pronto habrá capturas; mientras tanto, mira la demostración en vivo en el [sitio de documentación](https://moh1tt.github.io/cerno).*

---

## Cómo contribuir

Cerno está hecho para que se pueda extender. Las contribuciones más comunes:

| Tipo | Esfuerzo | Por dónde empezar |
|------|--------|----------------|
| Proveedor de datos nuevo | ~30 líneas | [`CONTRIBUTING.md`](CONTRIBUTING.md), sección "Writing a provider" |
| Factor o fórmula nueva | ~20 líneas | `docs/05-quant-methodology.md` |
| Relaciones del grafo (sin código) | 5 min | Usa el [formulario graph_edge](.github/ISSUE_TEMPLATE/graph_edge.yml) |
| Pulir la interfaz o un gráfico | Depende | La lista de good first issues |

Consulta [CONTRIBUTING.md](CONTRIBUTING.md) para la guía completa, que explica cómo correr las pruebas y montar un entorno de desarrollo con tres comandos.

---

## Comunidad

- **[GitHub Discussions](https://github.com/moh1tt/cerno/discussions)**: preguntas, ideas y para mostrar lo que hiciste
- **[Discord](https://discord.gg/cerno)**: `#help`, `#dev`, `#data`, `#showcase`
- **[Good first issues](https://github.com/moh1tt/cerno/labels/good%20first%20issue)**: más de 30 tareas acotadas listas para tomar

---

## Hoja de ruta

La fase 3 (la actual) está terminada. La fase 4 agrega plugins, mercados internacionales, opciones y funciones que pida la comunidad. Sigue el avance en el [tablero del proyecto en GitHub](https://github.com/moh1tt/cerno/projects) o en [`docs/06-roadmap.md`](docs/06-roadmap.md).

---

## Licencia y aviso

| Componente | Licencia |
|-----------|---------|
| Aplicación (`web/`, `src/cerno/`) | [AGPL-3.0-or-later](LICENSE) |
| SDK de plugins (`src/cerno/plugin_sdk/`) | [Apache-2.0](LICENSES/Apache-2.0.txt) |
| Datos del grafo (`data/graph/`) | [CC BY 4.0](data/graph/LICENSE) |

**Cerno es software de investigación. Nada de lo que muestra es una recomendación de inversión.**
