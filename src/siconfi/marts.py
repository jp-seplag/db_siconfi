"""Datamart analítico (camada `mart_*`) construído sobre `stg_rreo` / `stg_rgf`.

Princípios
- Os nomes de coluna do SICONFI mudam entre anos ("% sobre a RCL" -> "% sobre a
  RCL Ajustada", letras (a)/(b)/(c) etc.). `dim_medida` traduz o texto cru para
  uma medida canônica; os marts só usam medidas, nunca o texto da coluna.
- Chave de negócio dos marts: ente (cod_ibge) x exercicio x periodo
  (+ poder / rotulo quando o demonstrativo os distingue). Nada é somado entre
  `rotulo`s: na União o rótulo identifica quem recebe (Amapá, Roraima, DF).
- Valores em R$ (unidade da API). Percentuais são calculados aqui
  (`pct_* = 100 * a / b`), não lidos da coluna "%" da API.
- Cada mart é fiel ao que o ente declarou. As diferenças para o Boletim da STN
  (que usa o PAF, com ajustes) ficam documentadas em `val_boletim`.
"""

# --------------------------------------------------------------------------
# Dimensões
# --------------------------------------------------------------------------
DIM_MEDIDA = r"""
CREATE OR REPLACE TABLE dim_medida AS
WITH c AS (
  SELECT DISTINCT 'rreo' AS relatorio, coluna FROM stg_rreo
  UNION SELECT DISTINCT 'rgf', coluna FROM stg_rgf
)
SELECT relatorio, coluna,
  CASE
    WHEN regexp_matches(coluna, '^<MR(-\d+)?>$')                              THEN 'mensal_movel'
    WHEN regexp_matches(upper(coluna), '^TOTAL \(ÚLTIMOS 12 MESES\)')         THEN 'total_12m'
    WHEN regexp_matches(upper(coluna), '^PREVISÃO INICIAL')                   THEN 'previsao_inicial'
    WHEN regexp_matches(upper(coluna), '^PREVISÃO ATUALIZADA')                THEN 'previsao_atualizada'
    WHEN regexp_matches(upper(coluna), '^NO BIMESTRE')                        THEN 'no_periodo'
    WHEN regexp_matches(upper(coluna), '^ATÉ O BIMESTRE')                     THEN 'ate_periodo'
    WHEN regexp_matches(upper(coluna), '^RECEITAS REALIZADAS')                THEN 'receita_realizada'
    WHEN regexp_matches(upper(coluna), '^DOTAÇÃO INICIAL')                    THEN 'dotacao_inicial'
    WHEN regexp_matches(upper(coluna), '^DOTAÇÃO ATUALIZADA')                 THEN 'dotacao_atualizada'
    WHEN regexp_matches(upper(coluna), '^DESPESAS EMPENHADAS ATÉ')            THEN 'empenhada_ate'
    WHEN regexp_matches(upper(coluna), '^DESPESAS EMPENHADAS NO')             THEN 'empenhada_no_periodo'
    WHEN regexp_matches(upper(coluna), '^DESPESAS EMPENHADAS')                THEN 'empenhada'
    WHEN regexp_matches(upper(coluna), '^DESPESAS LIQUIDADAS ATÉ')            THEN 'liquidada_ate'
    WHEN regexp_matches(upper(coluna), '^DESPESAS LIQUIDADAS NO')             THEN 'liquidada_no_periodo'
    WHEN regexp_matches(upper(coluna), '^DESPESAS LIQUIDADAS')                THEN 'liquidada'
    WHEN regexp_matches(upper(coluna), '^DESPESAS PAGAS ATÉ')                 THEN 'paga_ate'
    WHEN regexp_matches(upper(coluna), '^DESPESAS PAGAS')                     THEN 'paga'
    WHEN regexp_matches(upper(coluna), '^RESTOS A PAGAR PROCESSADOS PAGOS')   THEN 'rp_processados_pagos'
    WHEN regexp_matches(upper(coluna), '^INSCRITAS EM RESTOS A PAGAR NÃO PROCESSADOS') THEN 'inscrita_rp_nao_proc'
    WHEN regexp_matches(upper(coluna), '^VALOR( CORRENTE)?$')                 THEN 'valor'
    WHEN regexp_matches(upper(coluna), '^% SOBRE A RCL')                      THEN 'pct_rcl'
    WHEN regexp_matches(upper(coluna), '^SALDO DO EXERCÍCIO ANTERIOR')        THEN 'saldo_exercicio_anterior'
    WHEN regexp_matches(upper(coluna), '^ATÉ O \d.? QUADRIMESTRE')            THEN 'saldo_ate_quadrimestre'
    WHEN regexp_matches(upper(coluna), '^DISPONIBILIDADE DE CAIXA BRUTA')     THEN 'caixa_bruta'
    WHEN regexp_matches(upper(coluna), '^DISPONIBILIDADE DE CAIXA LÍQUIDA \(ANTES') THEN 'caixa_liquida_antes_rp'
    WHEN regexp_matches(upper(coluna), '^DISPONIBILIDADE DE CAIXA LÍQUIDA \(APÓS')  THEN 'caixa_liquida_apos_rp'
    ELSE NULL
  END AS medida,
  -- no RGF Anexo 02 o saldo do período está na coluna "Até o Nº Quadrimestre"
  TRY_CAST(regexp_extract(coluna, '^Até o (\d)', 1) AS INTEGER) AS quadrimestre_coluna
FROM c
"""

DIM_ENTE = """
CREATE OR REPLACE TABLE dim_ente AS
SELECT cod_ibge, any_value(uf) AS uf, any_value(esfera) AS esfera,
       any_value(instituicao) AS instituicao,
       CASE WHEN cod_ibge = 1 THEN 'União'
            WHEN cod_ibge // 10 = 1 THEN 'Norte'  WHEN cod_ibge // 10 = 2 THEN 'Nordeste'
            WHEN cod_ibge // 10 = 3 THEN 'Sudeste' WHEN cod_ibge // 10 = 4 THEN 'Sul'
            ELSE 'Centro-Oeste' END AS regiao
FROM stg_rreo WHERE co_poder = 'E'
GROUP BY cod_ibge
"""

DIM_ENTE_ANO = """
CREATE OR REPLACE TABLE dim_ente_ano AS
SELECT cod_ibge, exercicio, max(populacao) AS populacao
FROM stg_rreo GROUP BY ALL
"""

# --------------------------------------------------------------------------
# Auxiliar: stg + medida
# --------------------------------------------------------------------------
V_RREO = """
CREATE OR REPLACE VIEW v_rreo AS
SELECT s.* REPLACE (CASE WHEN s.rotulo IN ('', 'Padrao') THEN 'Padrão' ELSE s.rotulo END AS rotulo), m.medida
FROM stg_rreo s LEFT JOIN dim_medida m
  ON m.relatorio = 'rreo' AND m.coluna = s.coluna"""
V_RGF = """
CREATE OR REPLACE VIEW v_rgf AS
SELECT s.* REPLACE (CASE WHEN s.rotulo IN ('', 'Padrao') THEN 'Padrão' ELSE s.rotulo END AS rotulo),
       m.medida, m.quadrimestre_coluna
FROM stg_rgf s LEFT JOIN dim_medida m
  ON m.relatorio = 'rgf' AND m.coluna = s.coluna"""

# --------------------------------------------------------------------------
# RREO
# --------------------------------------------------------------------------
# RCL (Anexo 03): acumulado 12 meses. Boletim: base de todos os indicadores %RCL.
MART_RCL = """
CREATE OR REPLACE TABLE mart_rcl AS
SELECT exercicio, periodo, cod_ibge, uf, esfera,
  max(valor) FILTER (WHERE cod_conta IN ('ReceitaCorrenteLiquida','RREO3ReceitaCorrenteLiquida')) AS rcl,
  max(valor) FILTER (WHERE cod_conta = 'DeducoesDaReceitaCorrenteLiquida')                AS deducoes,
  max(valor) FILTER (WHERE cod_conta = 'RREO3ReceitaCorrenteLiquidaAjustadaParaCalculoDosLimitesDaDespesaComPessoal') AS rcl_ajustada_pessoal,
  max(valor) FILTER (WHERE cod_conta = 'RREO3ReceitaCorrenteLiquidaAjustadaParaCalculoDosLimitesDeEndividamento')    AS rcl_ajustada_endividamento
FROM v_rreo
WHERE anexo = 'RREO-Anexo 03' AND medida = 'total_12m'
GROUP BY exercicio, periodo, cod_ibge, uf, esfera
"""

# Execução orçamentária (Anexo 01) - receitas "até o bimestre", despesas empenhadas.
MART_ORC = """
CREATE OR REPLACE TABLE mart_resultado_orcamentario AS
WITH r AS (
  SELECT exercicio, periodo, cod_ibge, uf, esfera,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'ReceitasCorrentes')          AS receita_corrente,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'ReceitasDeCapital')          AS receita_capital,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'ReceitasIntraOrcamentarias') AS receita_intra,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'SubtotalDasReceitas')        AS receita_total,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'ReceitasDeOperacoesDeCredito') AS receita_operacoes_credito,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'Impostos')                   AS receita_impostos,
    sum(valor) FILTER (WHERE medida = 'ate_periodo' AND cod_conta = 'TransferenciasCorrentes')    AS receita_transf_correntes,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'DespesasCorrentes')        AS despesa_corrente,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'DespesasDeCapital')        AS despesa_capital,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'DespesasIntraOrcamentarias') AS despesa_intra,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'SubtotalDasDespesas')      AS despesa_total,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'PessoalEEncargosSociais')  AS despesa_pessoal,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'JurosEEncargosDaDivida')   AS despesa_juros,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'OutrasDespesasCorrentes')  AS despesa_outras_correntes,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'Investimentos')            AS despesa_investimentos,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'InversoesFinanceiras')     AS despesa_inversoes,
    sum(valor) FILTER (WHERE medida = 'empenhada_ate' AND cod_conta = 'AmortizacaoDaDivida')      AS despesa_amortizacao,
    sum(valor) FILTER (WHERE medida = 'liquidada_ate' AND cod_conta = 'SubtotalDasDespesas')      AS despesa_total_liquidada,
    sum(valor) FILTER (WHERE medida = 'paga_ate'      AND cod_conta = 'SubtotalDasDespesas')      AS despesa_total_paga
  FROM v_rreo WHERE anexo = 'RREO-Anexo 01'
  GROUP BY ALL
)
SELECT r.*,
  r.receita_total - r.despesa_total AS resultado_orcamentario,
  rcl.rcl,
  100 * r.despesa_investimentos / NULLIF(rcl.rcl, 0) AS pct_investimento_rcl,
  100 * r.despesa_pessoal       / NULLIF(r.despesa_total, 0) AS pct_pessoal_despesa
FROM r LEFT JOIN mart_rcl rcl USING (exercicio, periodo, cod_ibge)
"""

# Resultado primário/nominal (Anexo 06). "Sem RPPS" existe a partir de 2023.
MART_PRIMARIO = """
CREATE OR REPLACE TABLE mart_resultado_primario AS
SELECT exercicio, periodo, cod_ibge, uf, esfera,
  sum(valor) FILTER (WHERE cod_conta = 'ReceitaPrimariaTotalExcetoFontesRPPS' AND medida = 'receita_realizada') AS receita_primaria_sem_rpps,
  sum(valor) FILTER (WHERE cod_conta = 'DespesaPrimariaTotalExcetoFontesRPPS' AND medida = 'paga')            AS despesa_primaria_sem_rpps_paga,
  sum(valor) FILTER (WHERE cod_conta = 'DespesaPrimariaTotalExcetoFontesRPPS' AND medida = 'rp_processados_pagos') AS despesa_primaria_sem_rpps_rpp_pagos,
  sum(valor) FILTER (WHERE cod_conta = 'DespesaPrimariaTotalExcetoFontesRPPS' AND medida = 'empenhada')       AS despesa_primaria_sem_rpps_empenhada,
  sum(valor) FILTER (WHERE cod_conta = 'ResultadoPrimarioSemRPPSAcimaDaLinha')   AS resultado_primario_sem_rpps_acima,
  sum(valor) FILTER (WHERE cod_conta = 'ResultadoPrimarioComRPPSAcimaDaLinha')   AS resultado_primario_com_rpps_acima,
  sum(valor) FILTER (WHERE cod_conta = 'ResultadoPrimarioAbaixoDaLinhaSemRPPS')  AS resultado_primario_sem_rpps_abaixo,
  sum(valor) FILTER (WHERE cod_conta = 'ResultadoNominalAcimaDaLinhaSemRPPS')    AS resultado_nominal_sem_rpps_acima
FROM v_rreo WHERE anexo = 'RREO-Anexo 06'
GROUP BY ALL
"""

# ICMS anual = acumulado 12 meses no bimestre 6 (Anexo 03).
MART_ICMS_ANO = """
CREATE OR REPLACE TABLE mart_icms_anual AS
-- ICMS "exceto transferências e Fundeb": NÃO desconta repasses a municípios nem Fundeb
SELECT exercicio, cod_ibge, uf, esfera, valor AS icms_sem_deducoes
FROM v_rreo
WHERE anexo = 'RREO-Anexo 03' AND cod_conta = 'ICMSLiquidoExcetoTransferenciasEFUNDEB'
  AND medida = 'total_12m' AND periodo = 6
"""

# --------------------------------------------------------------------------
# RGF
# --------------------------------------------------------------------------
# Pessoal (Anexo 01). Grão: ente x ano x quadrimestre x rótulo x poder, mais
# poder='TODOS' (soma dos poderes), que é a base do Gráfico 30 do Boletim.
# DTP e limites somam entre instituições do mesmo poder (ex.: Assembleia + TCE);
# a RCL é a mesma em todas, por isso usa max().
MART_PESSOAL = """
CREATE OR REPLACE TABLE mart_pessoal AS
WITH inst AS (
  SELECT exercicio, periodo, cod_ibge, uf, esfera, co_poder AS poder, rotulo, instituicao,
    max(valor) FILTER (WHERE cod_conta = 'DespesaComPessoalTotal' AND medida = 'valor') AS dtp,
    max(valor) FILTER (WHERE cod_conta = 'LimiteMaximoDespesaComPessoalTotal'      AND medida = 'valor') AS limite_maximo,
    max(valor) FILTER (WHERE cod_conta = 'LimitePrudencialDespesaComPessoalTotal'  AND medida = 'valor') AS limite_prudencial,
    max(valor) FILTER (WHERE cod_conta = 'LimiteDeAlertaDespesaComPessoalTotal'    AND medida = 'valor') AS limite_alerta,
    -- até 2016 só existe a RCL "limite legal"; depois, a RCL ajustada p/ pessoal
    coalesce(max(valor) FILTER (WHERE cod_conta = 'ReceitaCorrenteLiquidaAjustada' AND medida = 'valor'),
             max(valor) FILTER (WHERE cod_conta = 'ReceitaCorrenteLiquidaLimiteLegal' AND medida = 'valor')) AS rcl
  FROM v_rgf WHERE anexo = 'RGF-Anexo 01'
  GROUP BY ALL
), rcl_ente AS (
  -- RCL é do ente (não do poder): na União só alguns poderes a declaram
  SELECT exercicio, periodo, cod_ibge, max(rcl) AS rcl FROM inst GROUP BY ALL
), por_poder AS (
  SELECT i.exercicio, i.periodo, i.cod_ibge, i.uf, i.esfera, i.poder, i.rotulo,
         sum(i.dtp) AS dtp, sum(i.limite_maximo) AS limite_maximo,
         sum(i.limite_prudencial) AS limite_prudencial, sum(i.limite_alerta) AS limite_alerta,
         any_value(r.rcl) AS rcl, count(*) AS instituicoes
  FROM inst i JOIN rcl_ente r USING (exercicio, periodo, cod_ibge)
  GROUP BY i.exercicio, i.periodo, i.cod_ibge, i.uf, i.esfera, i.poder, i.rotulo
), todos AS (
  SELECT exercicio, periodo, cod_ibge, uf, esfera, 'TODOS' AS poder, rotulo,
         sum(dtp), sum(limite_maximo), sum(limite_prudencial), sum(limite_alerta),
         max(rcl), sum(instituicoes)
  FROM por_poder GROUP BY ALL
)
SELECT *, 100 * dtp / NULLIF(rcl, 0) AS pct_rcl,
          100 * limite_maximo / NULLIF(rcl, 0) AS pct_limite_maximo
FROM (SELECT * FROM por_poder UNION ALL SELECT * FROM todos)
"""

# Dívida (Anexo 02, Poder Executivo; o saldo do período é a coluna "Até o Nº quadrimestre").
MART_DIVIDA_LONG = """
CREATE OR REPLACE TABLE mart_divida_composicao AS
SELECT exercicio, periodo, cod_ibge, uf, esfera, rotulo, cod_conta, any_value(conta) AS conta, sum(valor) AS saldo
FROM v_rgf
WHERE anexo = 'RGF-Anexo 02' AND co_poder = 'E'
  AND medida = 'saldo_ate_quadrimestre' AND quadrimestre_coluna = periodo
GROUP BY exercicio, periodo, cod_ibge, uf, esfera, rotulo, cod_conta
"""
MART_DIVIDA = """
CREATE OR REPLACE TABLE mart_divida AS
SELECT exercicio, periodo, cod_ibge, uf, esfera, rotulo,
  max(saldo) FILTER (WHERE cod_conta = 'DividaConsolidada')            AS divida_consolidada,
  max(saldo) FILTER (WHERE cod_conta = 'DeducoesDaDividaConsolidada')  AS deducoes,
  max(saldo) FILTER (WHERE cod_conta = 'DividaConsolidadaLiquida')     AS divida_consolidada_liquida,
  max(saldo) FILTER (WHERE cod_conta = 'DividaContratual')             AS divida_contratual,
  max(saldo) FILTER (WHERE cod_conta = 'RGF2ReestruturacaoDaDividaDeEstadosEMunicipios') AS reestruturacao_uniao,
  max(saldo) FILTER (WHERE cod_conta = 'RGF2Emprestimos')              AS emprestimos,
  max(saldo) FILTER (WHERE cod_conta = 'RGF2ParcelamentoERenegociacaoDeDividas') AS parcelamentos,
  max(saldo) FILTER (WHERE cod_conta = 'PrecatoriosPosterioresA05052000VencidosENaoPagos') AS precatorios,
  max(saldo) FILTER (WHERE cod_conta = 'OutrasDividas')                AS outras_dividas,
  max(saldo) FILTER (WHERE cod_conta = 'ReceitaCorrenteLiquidaAjustadaParaCalculoDosLimitesDeEndividamento') AS rcl_ajustada,
  max(saldo) FILTER (WHERE cod_conta = 'RGF2ReceitaCorrenteLiquida')   AS rcl_anexo02,
  max(saldo) FILTER (WHERE cod_conta = 'LimiteDefinidoPorResolucaoDoSenadoFederal') AS limite_senado
FROM mart_divida_composicao GROUP BY ALL
"""
MART_DIVIDA_PCT = """
CREATE OR REPLACE TABLE mart_divida AS
-- rcl_base: RCL ajustada p/ endividamento (existe desde 2020); antes, a RCL do Anexo 02.
SELECT *, coalesce(rcl_ajustada, rcl_anexo02) AS rcl_base,
          CASE WHEN rcl_ajustada IS NOT NULL THEN 'ajustada' ELSE 'rcl' END AS rcl_base_tipo,
          100 * divida_consolidada / NULLIF(coalesce(rcl_ajustada, rcl_anexo02), 0)         AS pct_dc_rcl,
          100 * divida_consolidada_liquida / NULLIF(coalesce(rcl_ajustada, rcl_anexo02), 0) AS pct_dcl_rcl
FROM mart_divida
"""

# Liquidez (Anexo 05, Poder Executivo). `bloco` vem do rótulo da linha de total.
MART_CAIXA = r"""
CREATE OR REPLACE TABLE mart_caixa AS
WITH b AS (
  SELECT *, CASE
      WHEN conta ILIKE 'TOTAL DOS RECURSOS NÃO VINCULADOS%' THEN 'nao_vinculado'
      WHEN conta ILIKE 'TOTAL DOS RECURSOS VINCULADOS AO RPPS%' THEN 'rpps'
      WHEN conta ILIKE 'TOTAL DOS RECURSOS VINCULADOS%' THEN 'vinculado'
      -- "TOTAL (III) = (I + II)" até 2022; "TOTAL (IV) = (I + II + III)" depois
      WHEN regexp_matches(conta, '^TOTAL \([IVX]+\) = \(', 'i') THEN 'total' END AS bloco
  FROM v_rgf WHERE anexo = 'RGF-Anexo 05' AND co_poder = 'E'
)
SELECT exercicio, periodo, cod_ibge, uf, esfera, rotulo, bloco,
  max(valor) FILTER (WHERE medida = 'caixa_bruta')                AS caixa_bruta,
  max(valor) FILTER (WHERE medida = 'caixa_liquida_antes_rp')     AS caixa_liquida_antes_rp,
  max(valor) FILTER (WHERE medida = 'caixa_liquida_apos_rp')      AS caixa_liquida_apos_rp,
  max(valor) FILTER (WHERE cod_conta = 'RestosAPagarLiquidadosENaoPagosDoExercicio')     AS rp_processados_exercicio,
  max(valor) FILTER (WHERE cod_conta = 'RestosAPagarEmpenhadosENaoLiquidadosDoExercicio') AS rp_nao_processados_exercicio
FROM b WHERE bloco IS NOT NULL
GROUP BY ALL
"""
MART_CAIXA_OBRIG = """
CREATE OR REPLACE TABLE mart_caixa AS
SELECT *, caixa_bruta - caixa_liquida_antes_rp AS obrigacoes_financeiras FROM mart_caixa
"""

MARTS = [
    DIM_MEDIDA, DIM_ENTE, DIM_ENTE_ANO, V_RREO, V_RGF,
    MART_RCL, MART_ORC, MART_PRIMARIO, MART_ICMS_ANO,
    MART_PESSOAL, MART_DIVIDA_LONG, MART_DIVIDA, MART_DIVIDA_PCT,
    MART_CAIXA, MART_CAIXA_OBRIG,
]


# --------------------------------------------------------------------------
# Conferência com o Boletim STN 2025 (ver src/siconfi/ref_boletim.py)
# --------------------------------------------------------------------------
def val_boletim(csv_path):
    """SQL de `ref_boletim` e `val_boletim` (publicado x reproduzido)."""
    return [
        f"CREATE OR REPLACE TABLE ref_boletim AS SELECT * FROM read_csv('{csv_path}', header=true)",
        r"""
CREATE OR REPLACE TABLE val_boletim AS
WITH uf AS (SELECT * FROM mart_resultado_orcamentario WHERE esfera = 'E' AND periodo = 6),
rep AS (
  -- R$ milhões, somando as 27 UFs
  SELECT 'Tabela 1' AS tabela, 'receita_total' AS indicador, exercicio AS ano, NULL AS uf, sum(receita_total)/1e6 AS valor FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','receita_corrente',  exercicio, NULL, sum(receita_corrente)/1e6  FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','receita_capital',   exercicio, NULL, sum(receita_capital)/1e6   FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','despesa_total',     exercicio, NULL, sum(despesa_total)/1e6     FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','despesa_corrente',  exercicio, NULL, sum(despesa_corrente)/1e6  FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','despesa_capital',   exercicio, NULL, sum(despesa_capital)/1e6   FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 1','resultado_orcamentario', exercicio, NULL, sum(resultado_orcamentario)/1e6 FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','pessoal_encargos',  exercicio, NULL, sum(despesa_pessoal)/1e6        FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','investimentos',     exercicio, NULL, sum(despesa_investimentos)/1e6  FROM uf GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','icms', exercicio, NULL, sum(icms_sem_deducoes)/1e6
    FROM mart_icms_anual WHERE esfera = 'E' GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','receita_primaria_total', exercicio, NULL, sum(receita_primaria_sem_rpps)/1e6
    FROM mart_resultado_primario WHERE esfera = 'E' AND periodo = 6 GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','despesa_primaria_total', exercicio, NULL,
      sum(despesa_primaria_sem_rpps_paga + coalesce(despesa_primaria_sem_rpps_rpp_pagos, 0))/1e6
    FROM mart_resultado_primario WHERE esfera = 'E' AND periodo = 6 GROUP BY ALL
  UNION ALL SELECT 'Tabela 2','resultado_primario', exercicio, NULL, sum(resultado_primario_sem_rpps_acima)/1e6
    FROM mart_resultado_primario WHERE esfera = 'E' AND periodo = 6 GROUP BY ALL
  UNION ALL SELECT 'Tabela 9', ind, exercicio, NULL, sum(v)/1e6 FROM (
      SELECT exercicio, 'divida_consolidada' ind, divida_consolidada v FROM mart_divida WHERE esfera='E' AND periodo=3
      UNION ALL SELECT exercicio, 'divida_contratual', divida_contratual FROM mart_divida WHERE esfera='E' AND periodo=3
      UNION ALL SELECT exercicio, 'reestruturacao_uniao', reestruturacao_uniao FROM mart_divida WHERE esfera='E' AND periodo=3
      UNION ALL SELECT exercicio, 'precatorios', precatorios FROM mart_divida WHERE esfera='E' AND periodo=3
      UNION ALL SELECT exercicio, 'outras_dividas', outras_dividas FROM mart_divida WHERE esfera='E' AND periodo=3
    ) GROUP BY ALL
  UNION ALL SELECT 'Tabela 11', ind, exercicio, NULL, sum(v)/1e6 FROM (
      SELECT exercicio, 'caixa_bruta_total' ind, caixa_bruta v FROM mart_caixa WHERE esfera='E' AND periodo=3 AND bloco='total'
      UNION ALL SELECT exercicio, 'obrigacoes_financeiras_total', obrigacoes_financeiras FROM mart_caixa WHERE esfera='E' AND periodo=3 AND bloco='total'
      UNION ALL SELECT exercicio, 'caixa_liquida_total', caixa_liquida_antes_rp FROM mart_caixa WHERE esfera='E' AND periodo=3 AND bloco='total'
    ) GROUP BY ALL
  UNION ALL SELECT 'Tabela 8', 'pessoal_pct_rcl_paf', exercicio, uf, pct_rcl
    FROM mart_pessoal WHERE esfera='E' AND poder='TODOS' AND rotulo='Padrão' AND periodo=3
)
SELECT r.tabela, r.indicador, r.ano, r.uf, r.unidade,
       r.valor AS boletim, p.valor AS reproduzido,
       p.valor - r.valor AS diferenca,
       100 * (p.valor - r.valor) / NULLIF(abs(r.valor), 0) AS diferenca_pct,
       CASE
         WHEN r.indicador IN ('icms','receita_primaria_total','resultado_primario')
           THEN 'baixa (RREO bruto x PAF líquido de Fundeb e repasses aos municípios)'
         WHEN r.indicador IN ('reestruturacao_uniao','outras_dividas')
           THEN 'parcial (classificação: ex. RS declara a dívida com a União como empréstimo)'
         WHEN r.tabela IN ('Tabela 9','Tabela 11') THEN 'alta (RGF; Boletim usa PAF ajustado)'
         WHEN r.tabela = 'Tabela 8' THEN 'parcial (RGF declarado x PAF; ver Gráfico 30 do Boletim)'
         ELSE 'parcial (RREO bruto x PAF líquido de Fundeb/transferências)' END AS comparabilidade
FROM ref_boletim r
LEFT JOIN rep p ON p.tabela = r.tabela AND p.indicador = r.indicador AND p.ano = r.ano
                AND p.uf IS NOT DISTINCT FROM nullif(r.uf, '')
""",
    ]
