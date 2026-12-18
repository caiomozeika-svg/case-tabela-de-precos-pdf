"""Mede a qualidade da extração da IA contra o gabarito (leitura de referência feita à mão).

Uso:
    python avaliar.py Case_IA_Tabela_de_Precos_Exemplo.extracao.json gabarito.json

Rode de novo sempre que mudar o prompt, o modelo ou o tipo de PDF: é o teste de regressão da IA.
"""

import json
import re
import sys
import unicodedata
from pathlib import Path


def simples(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.lower())


def chave(item: dict) -> tuple[str, str]:
    return item["codigo"].strip().upper(), simples(item["configuracao"] + item["acabamento"])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    extracao = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    gabarito = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    lidos = {chave(i): i for i in extracao["itens"]}
    certos = {chave(i): i for i in gabarito["itens"]}

    faltando = [k for k in certos if k not in lidos]
    sobrando = [k for k in lidos if k not in certos]
    precos_errados = [k for k in certos if k in lidos and lidos[k]["preco"] != certos[k]["preco"]]
    situacao_errada = [k for k in certos if k in lidos and lidos[k]["situacao"] != certos[k]["situacao"]]
    nomes_diferentes = [k for k in certos if k in lidos and lidos[k]["produto"] != certos[k]["produto"]]
    correcoes_ok ={(c["codigo"], c["novo_preco"]) for c in gabarito["correcoes"]} <= \
                   {(c["codigo"], c["novo_preco"]) for c in extracao["correcoes"]}

    total = len(certos)
    encontrados = total - len(faltando)
    print(f"Itens encontrados: {encontrados}/{total} ({encontrados / total:.0%})")
    print(f"Preços exatamente iguais: {encontrados - len(precos_errados)}/{encontrados}")
    print(f"Situação correta (preço / sob consulta / indisponível): {encontrados - len(situacao_errada)}/{encontrados}")
    print(f"Itens a mais (não existem no PDF): {len(sobrando)}")
    print(f"Nome do produto escrito diferente: {len(nomes_diferentes)}"
          + (f" (ex.: '{lidos[nomes_diferentes[0]]['produto']}')" if nomes_diferentes else ""))
    print(f"Errata capturada: {'sim' if correcoes_ok else 'NÃO'}")
    for titulo, lista in (("Faltando", faltando), ("A mais", sobrando), ("Preço diferente", precos_errados)):
        for k in lista:
            detalhe = ""
            if titulo == "Preço diferente":
                detalhe = f" lido {lidos[k]['preco']} / certo {certos[k]['preco']}"
            print(f"  - {titulo}: {k[0]} {k[1]}{detalhe}")
    return 0 if not (faltando or sobrando or precos_errados) else 1


if __name__ == "__main__":
    sys.exit(main())
