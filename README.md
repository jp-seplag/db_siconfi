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
python -m siconfi.build_db     # reconstrói o DuckDB a partir do bruto (use --so-marts p/ só dim/mart/val)
```

Opções úteis do extrator: `--relatorio rreo`, `--anos 2023 2025`, `--ufs PE CE`, `--sem-uniao`, `--refazer-vazios`.
A carga completa tem ~7.000 requisições (cerca de 2–3 h). Se interromper, rode de novo: o `data/raw/_manifesto.csv` registra o que já foi baixado.

## Cobertura
- **Entes:** União (`id_ente=1`, `co_esfera=U`) e 27 UFs (`co_esfera=E`).
- **RREO:** bimestres 1–6. **RGF:** quadrimestres 1–3, todos os poderes (E, L, J, M, D).

## Camadas do DuckDB
`raw_*` (como veio da API) → `stg_*` (tipado, `seq`, `dup_exata`) → `dim_*` / `mart_*` / `val_*`.
Os marts ficam em [src/siconfi/marts.py](src/siconfi/marts.py); `python -m siconfi.build_db --so-marts` os reconstrói em segundos.

| Mart | Fonte | Grão | Conteúdo |
| --- | --- | --- | --- |
| `dim_medida` | RREO/RGF | coluna crua → medida | Normaliza os nomes de coluna, que mudam entre anos |
| `dim_ente`, `dim_ente_ano` | RREO | ente / ente×ano | UF, esfera, região, população |
| `mart_rcl` | RREO Anexo 03 | ente×ano×bimestre | RCL, deduções, RCL ajustada (pessoal/endividamento, 2020+) |
| `mart_resultado_orcamentario` | RREO Anexo 01 | ente×ano×bimestre | Receita/despesa por categoria, resultado, investimento/RCL |
| `mart_resultado_primario` | RREO Anexo 06 | ente×ano×bimestre | Primário e nominal "sem RPPS" (a partir de 2023) |
| `mart_icms_mensal`, `mart_icms_anual` | RREO Anexo 03 | ente×mês / ente×ano | ICMS sem dedução de repasses e Fundeb |
| `mart_pessoal` | RGF Anexo 01 | ente×ano×quad×poder×rótulo | DTP, limites LRF, % da RCL; `poder='TODOS'` soma os poderes |
| `mart_divida`, `mart_divida_composicao` | RGF Anexo 02 | ente×ano×quad | DC, DCL, composição, DC/RCL |
| `mart_caixa` | RGF Anexo 05 | ente×ano×quad×bloco | Caixa bruta/líquida e obrigações (`bloco`: não vinculado, vinculado, RPPS, total) |
| `val_cobertura`, `val_resumo` | — | — | Entes por período; nulos e duplicatas |
| `ref_boletim`, `val_boletim` | PDF STN | — | Números publicados × reproduzidos |

Para UFs filtre `rotulo = 'Padrão'` nos marts do RGF (outros rótulos são consórcios; na União o rótulo identifica Amapá, Roraima, DF e a própria União).

## Reprodução do Boletim de Finanças dos Entes Subnacionais 2025
Os números do Boletim vêm do **PAF** (dados ajustados pela STN), não do RREO/RGF "como declarado". Por isso `val_boletim` guarda a diferença em vez de forçar igualdade. Resultado para 2024:

| Item | Boletim | Datamart | Leitura |
| --- | ---: | ---: | --- |
| Dívida consolidada (R$ mi) | 1.207.385 | 1.190.923 (−1,4%) | alta comparabilidade |
| Dívida contratual | 1.078.516 | 1.077.347 (−0,1%) | alta |
| Caixa bruta | 295.220 | 299.180 (+1,3%) | alta |
| Pessoal/RCL (27 UFs) | PAF | RGF: erro médio 2,8 p.p. | RGF declara menos; só o RN passa de 60%, como no Boletim |
| Reestruturação com a União | 804.985 | 704.919 (−12%) | o RS declara a dívida como "empréstimo" |
| Receita e despesa total | 1.265.695 / 1.242.751 | +13,6% / +13,8% | RREO é bruto de Fundeb e repasses |
| ICMS | 489.445 | 808.157 | bruto × líquido de repasses |
| Resultado primário | 24.235 | 55.741 | metodologia/receita líquida do PAF |

Não reproduzíveis só com RREO/RGF (exigem dados externos): Capag, renúncia fiscal, transferências da União, espaço fiscal, teto de gastos, projeções do PAF, PIB e IPCA (variações reais e per capita).

## Decisões e armadilhas
- **A API pagina de 5.000 em 5.000 linhas** (`hasMore`). Sem paginação, União e bimestres 5–6 saem truncados em silêncio. O extrator pagina.
- **Não se deduplica por chave de negócio.** Muitas linhas só diferem pela posição na tabela; a chave precisa incluir `instituicao` (a União tem vários tribunais). Só linhas 100% idênticas são sinalizadas (`dup_exata`).
- **Colunas `<MR>`, `<MR-1>`…`<MR-11>`** são os 12 meses móveis. O mês é `2×bimestre − n` no RREO (e `4×quadrimestre − n` no RGF). Validado: a soma dos 12 meses é igual ao "TOTAL (ÚLTIMOS 12 MESES)" da API.
- No RGF da União, `rotulo` identifica o ente atendido (Amapá, Roraima, DF, União).

## Fonte
[API SICONFI](https://apidatalake.tesouro.gov.br/docs/siconfi/) · Licença MIT
