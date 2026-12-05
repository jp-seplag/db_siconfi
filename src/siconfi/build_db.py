"""Constrói data/siconfi.duckdb em camadas a partir de data/raw/*.ndjson.gz.

  raw_*     dado como veio da API (mais o arquivo de origem)
  stg_*     tipado, com `seq` (posição na resposta) e `dup_exata`
  dim_ente  União + UFs
  mart_*    tabelas analíticas
  val_*     validações (cobertura e chaves)

IMPORTANTE: não se deduplica por chave de negócio. Várias linhas legítimas só
diferem pela posição na tabela (ex.: "Demais Subfunções" sob funções distintas).
Linhas 100% idênticas são apenas sinalizadas em `dup_exata`.
"""
from __future__ import annotations

import argparse

import duckdb

from . import config


def _raw(rel):
    return f"""
    CREATE OR REPLACE TABLE raw_{rel} AS
    SELECT * FROM read_json_auto('{config.RAW}/{rel}/*.ndjson.gz',
        format='newline_delimited', union_by_name=true, filename=true,
        sample_size=-1, maximum_object_size=33554432)"""


def _stg(rel):
    extra = "co_poder," if rel == "rgf" else "'E' AS co_poder,"
    chave = "exercicio, periodo, cod_ibge, co_poder, instituicao, anexo, rotulo, coluna, cod_conta, conta, valor"
    return f"""
    CREATE OR REPLACE TABLE stg_{rel} AS
    SELECT
      CAST(exercicio AS SMALLINT) AS exercicio,
      CAST(periodo AS TINYINT)    AS periodo,
      CAST(cod_ibge AS INTEGER)   AS cod_ibge,
      uf, esfera, {extra} instituicao, anexo,
      coalesce(rotulo, '') AS rotulo, coluna, cod_conta, conta,
      CAST(valor AS DOUBLE) AS valor,
      CAST(populacao AS BIGINT) AS populacao,
      row_number() OVER (PARTITION BY filename) AS seq,
      count(*) OVER (PARTITION BY {chave}) > 1 AS dup_exata
    FROM raw_{rel}"""


DIM_ENTE = """
CREATE OR REPLACE TABLE dim_ente AS
SELECT DISTINCT cod_ibge, uf, esfera, instituicao
FROM stg_rreo WHERE co_poder = 'E'
"""

# Mês de referência das colunas móveis <MR>, <MR-1> ... <MR-11>.
# RREO é bimestral (mês final = 2*periodo); RGF, quadrimestral (4*periodo).
def _mart_mensal(rel, meses_por_periodo, anexo, cod_conta, nome):
    return f"""
    CREATE OR REPLACE TABLE {nome} AS
    WITH base AS (
      SELECT *, CASE coluna WHEN '<MR>' THEN 0
                  ELSE CAST(regexp_extract(coluna, '<MR-(\\d+)>', 1) AS INTEGER) END AS k
      FROM stg_{rel}
      WHERE anexo = '{anexo}' AND cod_conta = '{cod_conta}'
        AND regexp_matches(coluna, '^<MR(-\\d+)?>$')
    ), m AS (
      SELECT *, {meses_por_periodo} * periodo - k AS m_abs FROM base
    )
    SELECT exercicio, periodo, cod_ibge, uf, esfera, co_poder, instituicao,
           rotulo, cod_conta,
           exercicio + CAST(floor((m_abs - 1) / 12.0) AS INTEGER) AS ano_ref,
           ((m_abs - 1) % 12 + 12) % 12 + 1 AS mes_ref,
           valor
    FROM m"""


MARTS = [
    _mart_mensal("rreo", 2, "RREO-Anexo 03", "ICMSLiquidoExcetoTransferenciasEFUNDEB", "mart_icms_mensal"),
    """
    CREATE OR REPLACE TABLE mart_rgf_pessoal AS
    SELECT exercicio, periodo, cod_ibge, uf, esfera, co_poder, instituicao,
           rotulo, coluna, cod_conta, conta, valor
    FROM stg_rgf
    WHERE anexo = 'RGF-Anexo 01'
      AND cod_conta IN ('DespesaComPessoalTotal','ReceitaCorrenteLiquidaAjustada',
          'ReceitaCorrenteLiquidaLimiteLegal','LimiteMaximoDespesaComPessoalTotal',
          'LimitePrudencialDespesaComPessoalTotal','LimiteDeAlertaDespesaComPessoalTotal')
      AND NOT regexp_matches(coluna, '^<MR')
    """,
    """
    CREATE OR REPLACE TABLE mart_rgf_divida AS
    SELECT exercicio, periodo, cod_ibge, uf, esfera, instituicao, rotulo,
           coluna, cod_conta, conta, valor
    FROM stg_rgf
    WHERE anexo = 'RGF-Anexo 02' AND co_poder = 'E'
      AND cod_conta IN ('DividaConsolidada','DeducoesDaDividaConsolidada',
          'DividaConsolidadaLiquida','PercentualDaDCLSobreARCL','PercentualDaDCSobreARCL',
          'LimiteDefinidoPorResolucaoDoSenadoFederal','LimiteDeAlerta')
    """,
]

VALIDACOES = [
    # cobertura esperada: RREO 6 bimestres e RGF 3 quadrimestres, por ente
    """
    CREATE OR REPLACE TABLE val_cobertura AS
    SELECT 'rreo' AS relatorio, exercicio, periodo, count(DISTINCT cod_ibge) AS entes,
           28 AS entes_esperados, count(*) AS linhas FROM stg_rreo GROUP BY ALL
    UNION ALL
    SELECT 'rgf', exercicio, periodo, count(DISTINCT cod_ibge), 28, count(*)
    FROM stg_rgf WHERE co_poder = 'E' GROUP BY ALL
    """,
    """
    CREATE OR REPLACE TABLE val_resumo AS
    SELECT 'rreo' AS relatorio, count(*) AS linhas, sum(dup_exata::INT) AS dup_exata,
           count(*) FILTER (WHERE valor IS NULL) AS valor_nulo FROM stg_rreo
    UNION ALL
    SELECT 'rgf', count(*), sum(dup_exata::INT), count(*) FILTER (WHERE valor IS NULL) FROM stg_rgf
    """,
]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DB_PATH))
    for rel in ("rreo", "rgf"):
        con.execute(_raw(rel))
        con.execute(_stg(rel))
    con.execute(DIM_ENTE)
    for s in MARTS + VALIDACOES:
        con.execute(s)
    con.execute("CHECKPOINT")
    print(con.sql("SELECT * FROM val_resumo").fetchall())
    con.close()


if __name__ == "__main__":
    main()
