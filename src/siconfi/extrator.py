"""Extrator RREO/RGF (União e UFs) da API do SICONFI.

- Paginação (limit 5000) via offset; nada é truncado em silêncio.
- Retry com backoff exponencial.
- Retomável: um manifesto registra cada requisição; o que já foi
  baixado é pulado.
- Saída bruta em NDJSON compactado: data/raw/{rreo,rgf}/<chave>.ndjson.gz

Uso:  python -m siconfi.extrator --relatorio rreo rgf --anos 2015 2026
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import logging
import time
from datetime import datetime
from pathlib import Path

import requests

from . import config

log = logging.getLogger("siconfi.extrator")
LIMITE = 5000
MANIFESTO = config.RAW / "_manifesto.csv"
CAMPOS_MANIFESTO = ["chave", "relatorio", "ano", "periodo", "id_ente", "poder",
                    "status", "linhas", "paginas", "baixado_em", "erro"]


def tarefas(relatorios, anos, entes):
    """Gera um dict de parâmetros por requisição (uma combinação ente/período)."""
    for ano in anos:
        for id_ente, esfera, _sigla in entes:
            if "rreo" in relatorios:
                for p in config.BIMESTRES:
                    yield dict(relatorio="rreo", ano=ano, periodo=p, id_ente=id_ente,
                               poder="", params=dict(
                                   an_exercicio=ano, nr_periodo=p, co_tipo_demonstrativo="RREO",
                                   co_esfera=esfera, id_ente=id_ente))
            if "rgf" in relatorios:
                for p in config.QUADRIMESTRES:
                    for poder in config.PODERES_RGF:
                        yield dict(relatorio="rgf", ano=ano, periodo=p, id_ente=id_ente,
                                   poder=poder, params=dict(
                                       an_exercicio=ano, in_periodicidade="Q", nr_periodo=p,
                                       co_tipo_demonstrativo="RGF", co_esfera=esfera,
                                       co_poder=poder, id_ente=id_ente))


def chave(t):
    return f"{t['relatorio']}_{t['ano']}_p{t['periodo']}_e{t['id_ente']}" + (
        f"_{t['poder']}" if t["poder"] else "")


def baixar(sess, relatorio, params, tentativas=5):
    """Baixa todas as páginas de uma consulta. Retorna (itens, n_paginas)."""
    url = f"{config.API}/{relatorio}"
    itens, offset, paginas = [], 0, 0
    while True:
        for i in range(tentativas):
            try:
                r = sess.get(url, params={**params, "offset": offset}, timeout=90)
                r.raise_for_status()
                corpo = r.json()
                break
            except (requests.RequestException, ValueError) as e:
                if i == tentativas - 1:
                    raise
                espera = 2 ** i
                log.warning("falha (%s); nova tentativa em %ss", e, espera)
                time.sleep(espera)
        itens.extend(corpo.get("items", []))
        paginas += 1
        if not corpo.get("hasMore"):
            return itens, paginas
        offset += corpo.get("limit", LIMITE)


def ler_manifesto():
    if not MANIFESTO.exists():
        return {}
    with open(MANIFESTO, newline="", encoding="utf-8") as f:
        return {l["chave"]: l for l in csv.DictReader(f)}


def gravar_manifesto(m):
    with open(MANIFESTO, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, CAMPOS_MANIFESTO)
        w.writeheader()
        w.writerows(m.values())


def deve_pular(reg, t, refazer_vazios):
    if reg is None or reg["status"] == "erro":
        return False
    if reg["status"] == "ok":
        return True
    # "vazio": só vale a pena refazer em anos recentes (dados ainda podem chegar)
    return not (refazer_vazios or t["ano"] >= config.ANO_ATUAL - 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--relatorio", nargs="+", choices=["rreo", "rgf"], default=["rreo", "rgf"])
    ap.add_argument("--anos", nargs=2, type=int, default=[config.ANO_INICIAL, config.ANO_ATUAL],
                    metavar=("INI", "FIM"))
    ap.add_argument("--ufs", nargs="*", help="siglas (ex: PE CE); padrão: todas")
    ap.add_argument("--sem-uniao", action="store_true")
    ap.add_argument("--refazer-vazios", action="store_true")
    ap.add_argument("--pausa", type=float, default=0.2, help="segundos entre requisições")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    ents = config.entes()
    if a.sem_uniao:
        ents = [e for e in ents if e[1] != "U"]
    if a.ufs:
        ents = [e for e in ents if e[2] in {s.upper() for s in a.ufs} or (e[1] == "U" and not a.sem_uniao)]

    sess = requests.Session()
    sess.headers["User-Agent"] = "db_siconfi/0.1"
    man = ler_manifesto()
    todas = list(tarefas(a.relatorio, range(a.anos[0], a.anos[1] + 1), ents))
    log.info("%d requisições planejadas", len(todas))
    novos = erros = 0
    for n, t in enumerate(todas, 1):
        k = chave(t)
        if deve_pular(man.get(k), t, a.refazer_vazios):
            continue
        destino = config.RAW / t["relatorio"] / f"{k}.ndjson.gz"
        reg = dict(chave=k, relatorio=t["relatorio"], ano=t["ano"], periodo=t["periodo"],
                   id_ente=t["id_ente"], poder=t["poder"], linhas=0, paginas=0, erro="",
                   baixado_em=datetime.now().isoformat(timespec="seconds"))
        try:
            itens, pags = baixar(sess, t["relatorio"], t["params"])
            reg.update(linhas=len(itens), paginas=pags, status="ok" if itens else "vazio")
            if itens:
                destino.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(destino, "wt", encoding="utf-8") as f:
                    f.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in itens)
            novos += 1
        except Exception as e:  # noqa: BLE001 - registrar e seguir
            reg.update(status="erro", erro=str(e)[:200])
            erros += 1
            log.error("%s: %s", k, e)
        man[k] = reg
        if novos % 25 == 0:
            gravar_manifesto(man)
            log.info("progresso %d/%d (erros: %d)", n, len(todas), erros)
        time.sleep(a.pausa)
    gravar_manifesto(man)
    log.info("fim: %d consultadas, %d erros", novos, erros)


if __name__ == "__main__":
    main()
