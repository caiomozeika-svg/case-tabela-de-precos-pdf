"""Gera gabarito.json: a leitura de referência da tabela de exemplo, digitada à mão.

Serve para medir a qualidade da extração (avaliar.py). Não é usado para gerar a planilha de produção.
"""

import json
from pathlib import Path

GRADES = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]
EST = "Estofados"
MESAS = "Mesas, cadeiras e aparadores"
LANC = "Lançamentos 2027"


def matriz(codigo, produto, config, medidas, precos, pagina, categoria=EST):
    itens = []
    for grade, preco in zip(GRADES, precos):
        situacao = "preco"
        if preco == "sob consulta":
            situacao, preco = "sob_consulta", None
        elif preco == "—":
            situacao, preco = "indisponivel", None
        texto = "" if preco is None else f"{preco:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        itens.append(item(codigo, produto, categoria, config, grade, medidas, preco, texto, situacao, pagina))
    return itens


def item(codigo, produto, categoria, config, acabamento, medidas, preco, texto, situacao, pagina,
         regular=None, promo_ate=""):
    return {
        "codigo": codigo, "produto": produto, "categoria": categoria, "configuracao": config,
        "acabamento": acabamento, "medidas": medidas, "preco": preco, "preco_texto": texto,
        "situacao": situacao, "preco_regular": regular, "promocao_ate": promo_ate, "pagina": pagina,
    }


itens = []
itens += matriz("JAT-01", "Sofá Jatobá", "2 lugares", "180 × 95 × 80", [9870, 10540, 11620, 12380, 15900], 2)
itens += matriz("JAT-02", "Sofá Jatobá", "3 lugares", "220 × 95 × 80", [12950, 1389, 15210, 16240, 20850], 2)
itens += matriz("JAT-03", "Sofá Jatobá", "3 lugares com chaise", "280 × 160 × 80", [17480, 18750, 20530, 21920, 28140], 2)
itens += matriz("CAM-01", "Poltrona Cambará", "Única", "78 × 82 × 95", [4290, 4580, 5040, "—", 7490], 2)
itens += matriz("ING-01", "Poltrona Ingá", "Com braços", "75 × 80 × 78", [3690, 3940, 4340, 4630, 5950], 2)
itens += matriz("ING-02", "Poltrona Ingá", "Sem braços", "62 × 80 × 78", [3150, 3360, 3700, 3950, 5080], 2)
itens += matriz("ARO-01", "Chaise Aroeira", "Única", "165 × 70 × 85", [6120, 6540, 7200, 7690, 9880], 2)
itens += matriz("IPE-01", "Sofá Ipê", "Módulo de canto", "100 × 100 × 75", [5980, 6390, 7040, 7510, "sob consulta"], 2)
itens += matriz("IPE-02", "Sofá Ipê", "Módulo central", "90 × 100 × 75", [4870, 5200, 5730, 6110, 7860], 2)
itens += matriz("IPE-03", "Sofá Ipê", "Módulo chaise", "90 × 160 × 75", [6640, 7090, 7810, 8340, 10720], 3)
itens += matriz("IPE-04", "Sofá Ipê", "Pufe do módulo", "90 × 90 × 42", [2380, 2540, 2800, 2990, 3840], 3)
itens += matriz("PER-01", "Sofá Peroba", "2 lugares", "170 × 90 × 82", [8640, 9230, 10170, 10860, 13960], 3)
itens += matriz("PER-02", "Sofá Peroba", "3 lugares", "210 × 90 × 82", [10980, 11730, 12920, 13800, 17730], 3)
itens += matriz("SEI-01", "Pufe Seixo", "Redondo Ø 50", "50 × 50 × 42", [1240, 1320, 1460, 1560, 2010], 3)
itens += matriz("SEI-02", "Pufe Seixo", "Redondo Ø 70", "70 × 70 × 42", [1690, 1800, 1990, 2120, 2730], 3)


def lista(codigo, produto, config, medidas, opcoes, pagina=4, categoria=MESAS):
    out = []
    for acabamento, preco, texto in opcoes:
        situacao = "sob_consulta" if preco is None else "preco"
        out.append(item(codigo, produto, categoria, config, acabamento, medidas, preco, texto, situacao, pagina))
    return out


itens += lista("BAS-180", "Mesa de jantar Basalto", "", "180 × 90 × 76",
               [("Freijó", 6850, "R$ 6.850,00"), ("Nogueira", 7320, "R$ 7.320,00"), ("Laca off-white", 6240, "R$ 6.240,00")])
itens += lista("BAS-220", "Mesa de jantar Basalto", "", "220 × 100 × 76",
               [("Freijó", 8190, "R$ 8.190,00"), ("Nogueira", 8760, "R$ 8.760,00"), ("Laca off-white", 7450, "R$ 7.450,00")])
itens += lista("SAL-01", "Cadeira Sálvia", "", "48 × 55 × 82",
               [("Freijó, tecido Grade 1", 1890, "R$ 1.890,00"), ("Freijó, tecido Grade 2", 2040, "R$ 2.040,00"),
                ("Freijó, couro", 2380, "R$ 2.380,00"), ("Nogueira, tecido Grade 1", 1990, "R$ 1.990,00"),
                ("Nogueira, tecido Grade 2", 2140, "R$ 2.140,00"), ("Nogueira, couro", 2480, "R$ 2.480,00")])
itens += lista("QUA-45", "Mesa lateral Quartzo", "", "Ø 45 × 55",
               [("Mármore branco", 2480, "R$ 2.480,00"), ("Mármore Marquina", 2690, "R$ 2.690,00"), ("Travertino", 2350, "R$ 2.350")])
itens.append(item("ALE-65", "Banqueta Alecrim", MESAS, "Assento a 65 cm (balcão)", "Freijó", "", 1390,
                  "R$ 1.650,00 (riscado) R$ 1.390,00", "preco", 4, regular=1650, promo_ate="31/01/2027"))
itens += lista("ALE-65", "Banqueta Alecrim", "Assento a 65 cm (balcão)", "", [("Preto fosco", 1480, "R$ 1.480,00")])
itens += lista("ALE-75", "Banqueta Alecrim", "Assento a 75 cm (bar)", "",
               [("Freijó", 1720, "R$ 1.720,00"), ("Preto fosco", 1560, "R$ 1.560,00")])
itens += lista("ARD-160", "Aparador Ardósia", "", "160 × 45 × 80",
               [("Freijó", 5980, "R$ 5.980,00"), ("Nogueira", 6420, "R$ 6.420,00"), ("Laca colorida", None, "sob consulta")])
itens += matriz("JUC-01", "Poltrona Juçara", "", "80 × 85 × 90", [5290, 5640, 6180, "—", 7350], 5, categoria=LANC)
itens += lista("CAL-01", "Mesa de centro Calcário", "", "100 × 60 × 35",
               [("Freijó", 3780, "3.780,00"), ("Travertino", 4250, "4.250,00")], pagina=5, categoria=LANC)

gabarito = {
    "fornecedor": "Oficina Modelo Móveis",
    "numero_tabela": "27",
    "vigencia": "04/01/2027",
    "condicoes": [
        "Preços em R$ por unidade, sem IPI (IPI de 5% destacado na nota).",
        "Preços para entrega na cidade do Rio de Janeiro; outras cidades, frete à parte.",
        "Tecido do cliente (COM): preço da Grade 1 + 8%.",
        "Desconto de 3% para pagamento à vista.",
    ],
    "itens": itens,
    "correcoes": [
        {"codigo": "CAM-01", "acabamento": "Couro", "novo_preco": 7940,
         "descricao": "Valor impresso na página 2 está errado; vale R$ 7.940,00."},
        {"codigo": "QUA-45", "acabamento": "Travertino", "novo_preco": None,
         "descricao": "Sai de linha em 31/03/2027; pedidos aceitos até essa data."},
        {"codigo": "ALE-65", "acabamento": "Freijó", "novo_preco": None,
         "descricao": "Depois de 31/01/2027, volta a valer R$ 1.650,00."},
    ],
}

if __name__ == "__main__":
    destino = Path(__file__).with_name("gabarito.json")
    destino.write_text(json.dumps(gabarito, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(itens)} itens em {destino.name}")
