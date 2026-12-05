"""Configuração central do projeto: entes, períodos e caminhos."""
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
RAW = RAIZ / "data" / "raw"
DB_PATH = RAIZ / "data" / "siconfi.duckdb"

API = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt"
ANO_INICIAL = 2015
ANO_ATUAL = date.today().year

# Código IBGE dos 26 estados + DF. A União usa id_ente=1 e co_esfera=U.
UFS = {
    11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO",
    21: "MA", 22: "PI", 23: "CE", 24: "RN", 25: "PB", 26: "PE", 27: "AL",
    28: "SE", 29: "BA", 31: "MG", 32: "ES", 33: "RJ", 35: "SP", 41: "PR",
    42: "SC", 43: "RS", 50: "MS", 51: "MT", 52: "GO", 53: "DF",
}
UNIAO = 1

# Poderes/órgãos do RGF: E=Executivo, L=Legislativo, J=Judiciário,
# M=Ministério Público, D=Defensoria Pública.
PODERES_RGF = ["E", "L", "J", "M", "D"]
BIMESTRES = range(1, 7)       # RREO
QUADRIMESTRES = range(1, 4)   # RGF (periodicidade Q)


def entes():
    """Lista (id_ente, esfera, sigla): União primeiro, depois as UFs."""
    return [(UNIAO, "U", "BR")] + [(c, "E", s) for c, s in UFS.items()]
