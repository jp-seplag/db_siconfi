# db_siconfi

Pipeline para extrair, organizar e analisar **RREO** e **RGF** do SICONFI (Tesouro Nacional) para a **União e os 26 estados + DF**. Municípios estão fora do escopo.

## Pipeline

```
API SICONFI ──► [1] extrator ──► data/raw/{rreo,rgf}/*.ndjson.gz  (+ _manifesto.csv)
                [2] build_db ──► data/siconfi.duckdb
                                   raw_*  →  stg_*  →  dim_ente / mart_* / val_*
```

```bash
uv pip install -e .            # ou: pip install -e .
python -m siconfi.extrator     # baixa tudo (2015 → ano atual); retomável
python -m siconfi.build_db     # reconstrói o DuckDB a partir do bruto
```

Opções úteis do extrator: `--relatorio rreo`, `--anos 2023 2025`, `--ufs PE CE`, `--sem-uniao`, `--refazer-vazios`.
A carga completa tem ~7.000 requisições (cerca de 2–3 h). Se interromper, rode de novo: o `data/raw/_manifesto.csv` registra o que já foi baixado.

## Cobertura
- **Entes:** União (`id_ente=1`, `co_esfera=U`) e 27 UFs (`co_esfera=E`).
- **RREO:** bimestres 1–6. **RGF:** quadrimestres 1–3, todos os poderes (E, L, J, M, D).

## Camadas do DuckDB
| Tabela | Conteúdo |
| --- | --- |
| `raw_rreo`, `raw_rgf` | Dado como veio da API + arquivo de origem |
| `stg_rreo`, `stg_rgf` | Tipado; `seq` (posição na resposta) e `dup_exata` |
| `dim_ente` | União + UFs |
| `mart_icms_mensal` | ICMS líquido mensal (RREO Anexo 03) com `ano_ref`/`mes_ref` corretos |
| `mart_rgf_pessoal`, `mart_rgf_divida` | Pessoal (limites LRF) e dívida consolidada |
| `val_cobertura`, `val_resumo` | Entes por período versus esperado; nulos e duplicatas |

## Decisões e armadilhas
- **A API pagina de 5.000 em 5.000 linhas** (`hasMore`). Sem paginação, União e bimestres 5–6 saem truncados em silêncio. O extrator pagina.
- **Não se deduplica por chave de negócio.** Muitas linhas só diferem pela posição na tabela; a chave precisa incluir `instituicao` (a União tem vários tribunais). Só linhas 100% idênticas são sinalizadas (`dup_exata`).
- **Colunas `<MR>`, `<MR-1>`…`<MR-11>`** são os 12 meses móveis. O mês é `2×bimestre − n` no RREO (e `4×quadrimestre − n` no RGF). Validado: a soma dos 12 meses é igual ao "TOTAL (ÚLTIMOS 12 MESES)" da API.
- No RGF da União, `rotulo` identifica o ente atendido (Amapá, Roraima, DF, União).

## Fonte
[API SICONFI](https://apidatalake.tesouro.gov.br/docs/siconfi/) · Licença MIT
