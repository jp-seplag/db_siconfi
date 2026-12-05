"""Gera reference/boletim_2025.csv com números PUBLICADOS no Boletim de Finanças
dos Entes Subnacionais 2025 (STN, ano-base 2024), para conferir o datamart.

- Tabela 8 (pessoal/RCL por UF, 2018-2024) é extraída do PDF (requer `pymupdf`).
- Os totais agregados das Tabelas 1, 2, 9 e 11 foram transcritos do texto do
  PDF (valores em R$ milhões) e estão em TOTAIS abaixo, com a página de origem.

Uso:  python -m siconfi.ref_boletim reports/"Boletim 2025 STN - versão final.pdf"
"""
import csv
import re
import sys
from pathlib import Path

SAIDA = Path(__file__).resolve().parents[2] / "reference" / "boletim_2025.csv"
CAMPOS = ["tabela", "pagina", "indicador", "uf", "ano", "valor", "unidade", "fonte_boletim"]

UFS = ("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO").split()

# (tabela, pagina, indicador, ano, valor R$ mi)
TOTAIS = [
    # Tabela 1 - Resultado orçamentário (receita líquida de Fundeb/deduções; despesa empenhada)
    *[("Tabela 1", 7, i, a, v) for i, vals in {
        "receita_total": (941285, 1085532, 1137488, 1265695),
        "receita_corrente": (915406, 1056315, 1100288, 1215988),
        "receita_capital": (25879, 29217, 37200, 49707),
        "despesa_total": (895889, 1048812, 1119959, 1242751),
        "despesa_corrente": (773640, 894861, 984276, 1093630),
        "despesa_capital": (122249, 153951, 135683, 149121),
        "resultado_orcamentario": (45396, 36720, 17528, 22944),
    }.items() for a, v in zip((2021, 2022, 2023, 2024), vals)],
    # Tabela 2 - Resultado primário, despesa paga, sem fontes RPPS (2024)
    ("Tabela 2", 11, "icms", 2024, 489445),
    ("Tabela 2", 11, "pessoal_encargos", 2024, 620387),
    ("Tabela 2", 11, "investimentos", 2024, 99284),
    ("Tabela 2", 11, "receita_primaria_total", 2024, 1158786),
    ("Tabela 2", 11, "despesa_primaria_total", 2024, 1134552),
    ("Tabela 2", 11, "resultado_primario", 2024, 24235),
    # Tabela 9 - Estoque da dívida consolidada (2024)
    ("Tabela 9", 45, "divida_consolidada", 2024, 1207385.41),
    ("Tabela 9", 45, "divida_contratual", 2024, 1078515.88),
    ("Tabela 9", 45, "reestruturacao_uniao", 2024, 804985.25),
    ("Tabela 9", 45, "precatorios", 2024, 105718.82),
    ("Tabela 9", 45, "outras_dividas", 2024, 22987.98),
    # Tabela 11 - Disponibilidade de caixa e obrigações financeiras (Executivo, total)
    ("Tabela 11", 47, "caixa_bruta_total", 2023, 263878.59),
    ("Tabela 11", 47, "caixa_bruta_total", 2024, 295220.03),
    ("Tabela 11", 47, "obrigacoes_financeiras_total", 2023, 100732.61),
    ("Tabela 11", 47, "obrigacoes_financeiras_total", 2024, 112243.70),
    ("Tabela 11", 47, "caixa_liquida_total", 2023, 163145.98),
    ("Tabela 11", 47, "caixa_liquida_total", 2024, 182976.33),
]


def tabela8(pdf):
    import pymupdf  # noqa: PLC0415
    txt = pymupdf.open(pdf)[40].get_text()  # página 41
    linhas = [l.strip() for l in txt.splitlines() if l.strip()]
    i = linhas.index("Estado") + 1 + 7  # pula cabeçalho de anos
    out, k = [], i
    while k < len(linhas):
        if linhas[k] in UFS:
            nums = [float(x.replace(",", ".")) for x in linhas[k + 1:k + 8]
                    if re.fullmatch(r"\d+,\d", x)]
            if len(nums) == 7:
                out += [("Tabela 8", 41, "pessoal_pct_rcl_paf", ano, uf, v)
                        for ano, v in zip(range(2018, 2025), nums)
                        for uf in [linhas[k]]]
            k += 8
        else:
            k += 1
    assert len({o[4] for o in out}) == 27, f"esperava 27 UFs, achei {len({o[4] for o in out})}"
    return out


def main(pdf):
    linhas = []
    for t, p, ind, ano, v in TOTAIS:
        linhas.append([t, p, ind, "", ano, v, "R$ milhões", "PAF/Tesouro Nacional"])
    for t, p, ind, ano, uf, v in tabela8(pdf):
        linhas.append([t, p, ind, uf, ano, v, "% da RCL", "PAF/Tesouro Nacional"])
    SAIDA.parent.mkdir(exist_ok=True)
    with open(SAIDA, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CAMPOS)
        w.writerows(linhas)
    print(f"{len(linhas)} linhas em {SAIDA}")


if __name__ == "__main__":
    main(sys.argv[1])
