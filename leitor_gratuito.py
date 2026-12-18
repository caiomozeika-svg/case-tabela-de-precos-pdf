"""Leitor gratuito e local da tabela de preços: sem API, sem custo.

- Páginas com texto: pdfplumber lê as palavras com posição e fonte, e regras montam os itens.
  Reconhece dois layouts: tabela com colunas de grade (Grade 1 ... Couro) e cartões com pontilhado
  ("Freijó ...... R$ 6.850,00").
- Página escaneada (sem texto): o PDF vira imagem (pypdfium2) e o RapidOCR, um modelo de OCR que roda
  no próprio computador, lê o texto. Os preços são encaixados nas colunas pela posição.

Devolve o mesmo formato JSON do modo com IA, para passar pelas mesmas regras de conferência.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

CODIGO = re.compile(r"^([A-Z]{3}-\d{2,3})\b")
MEDIDAS = re.compile(r"(Ø\s*)?\d+\s*×\s*\d+(?:\s*×\s*\d+)?")
PRECO_TABELA = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}|—|sob consulta")
PRECO_RS = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{2})?)")
DATA = re.compile(r"\d{2}/\d{2}/\d{4}")
COLUNAS_GRADE = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]
MINIMO_TEXTO = 50


def valor(texto: str) -> float:
    return float(texto.replace(".", "").replace(",", "."))


def novo_item(codigo, produto, categoria, configuracao, acabamento, medidas, preco_texto, pagina,
              preco_regular=None, promocao_ate=""):
    texto = preco_texto.strip()
    if texto.lower() == "sob consulta":
        situacao, preco = "sob_consulta", None
    elif texto in ("—", "-", ""):
        situacao, preco = "indisponivel", None
    else:
        numero = re.search(r"\d{1,3}(?:\.\d{3})*(?:,\d{2})?", texto)
        situacao = "preco" if numero else "indisponivel"
        preco = valor(numero.group(0)) if numero else None
    return {"codigo": codigo, "produto": produto, "categoria": categoria, "configuracao": configuracao,
            "acabamento": acabamento, "medidas": medidas, "preco": preco, "preco_texto": texto,
            "situacao": situacao, "preco_regular": preco_regular, "promocao_ate": promocao_ate, "pagina": pagina}


def normalizar_medidas(texto: str) -> str:
    return re.sub(r"\s*×\s*", " × ", texto.replace("x", "×")).replace("Ø", "Ø ").replace("Ø  ", "Ø ").strip()


def titulo_da_secao(pagina) -> str:
    for linha in pagina.extract_text_lines(return_chars=True):
        tamanho = linha["chars"][0]["size"]
        if linha["top"] > 45 and tamanho >= 16:
            return linha["text"].replace("(continuação)", "").strip()
    return ""


def ler_tabela_de_grades(pagina, num, categoria, contexto) -> list[dict]:
    palavras = pagina.extract_words(keep_blank_chars=False)
    cabecalho = {p["text"]: p["x0"] for p in palavras if p["text"] in ("Produto", "Configuração", "Medidas")}
    if not {"Produto", "Configuração", "Medidas"} <= cabecalho.keys():
        return []
    itens = []
    for linha in pagina.extract_text_lines():
        achou = CODIGO.match(linha["text"])
        if not achou:
            continue
        da_linha = [p for p in palavras if abs(p["top"] - linha["top"]) < 3]
        produto = " ".join(p["text"] for p in da_linha if cabecalho["Produto"] - 2 <= p["x0"] < cabecalho["Configuração"] - 2)
        config = " ".join(p["text"] for p in da_linha if cabecalho["Configuração"] - 2 <= p["x0"] < cabecalho["Medidas"] - 2)
        if produto:
            contexto["produto"] = produto
        medidas = MEDIDAS.search(linha["text"])
        resto = linha["text"][medidas.end():] if medidas else linha["text"]
        precos = PRECO_TABELA.findall(resto)
        for grade, preco in zip(COLUNAS_GRADE, precos):
            itens.append(novo_item(achou.group(1), contexto["produto"], categoria, config, grade,
                                   normalizar_medidas(medidas.group(0)) if medidas else "", preco, num))
    return itens


def ler_cartoes(coluna, num, categoria, limite_inferior) -> list[dict]:
    linhas = [l for l in coluna.extract_text_lines(return_chars=True) if 100 < l["top"] < limite_inferior]
    promocao = ""
    for l in linhas:
        if "Promoção válida" in l["text"] and DATA.search(l["text"]):
            promocao = DATA.search(l["text"]).group(0)
    itens, produto, codigo, config, medidas = [], "", "", "", ""
    for l in linhas:
        texto, fonte = l["text"], l["chars"][0]
        if fonte["fontname"].endswith("Bold") and fonte["size"] >= 10.5:
            produto = texto.strip()
            continue
        achou = CODIGO.match(texto)
        if achou and "·" in texto:
            codigo = achou.group(1)
            complemento = texto.split("·", 1)[1].strip()
            if "×" in complemento:
                config, medidas = "", normalizar_medidas(re.sub(r"\s*cm$", "", complemento))
            else:
                config, medidas = complemento, ""
            continue
        if ".." not in texto or not codigo:
            continue
        acabamento = re.split(r"\s*\.{2,}", texto, maxsplit=1)[0].replace("*", "").strip()
        lado_direito = re.split(r"\.{2,}\s*", texto, maxsplit=1)[1].strip()
        precos = PRECO_RS.findall(lado_direito)
        if "sob consulta" in lado_direito:
            itens.append(novo_item(codigo, produto, categoria, config, acabamento, medidas, "sob consulta", num))
        elif len(precos) >= 2 and "*" in texto:
            itens.append(novo_item(codigo, produto, categoria, config, acabamento, medidas,
                                   f"R$ {precos[0]} (riscado) R$ {precos[1]}", num,
                                   preco_regular=valor(precos[0]), promocao_ate=promocao))
            itens[-1]["preco"] = valor(precos[1])
        elif precos:
            itens.append(novo_item(codigo, produto, categoria, config, acabamento, medidas, lado_direito, num))
            itens[-1]["preco"] = valor(precos[0])
    return itens


def ler_correcoes(pagina) -> tuple[list[dict], float]:
    linhas = pagina.extract_text_lines()
    inicio = next((l["top"] for l in linhas if l["text"].startswith("Correções desta edição")), None)
    if inicio is None:
        return [], pagina.height
    correcoes = []
    for l in linhas:
        if l["top"] <= inicio or "(" not in l["text"]:
            continue
        texto = re.sub(r"^\(cid:\d+\)\s*|^•\s*", "", l["text"]).strip()
        codigo = re.search(r"\(([A-Z]{3}-\d{2,3})\)", texto)
        if not codigo:
            continue
        acabamento = ""
        depois = re.search(r"\),\s*([^:]+):", texto)
        antes = re.search(r"\bem\s+([^()]+?)\s*\(", texto)
        if depois:
            acabamento = depois.group(1).strip()
        elif antes:
            acabamento = antes.group(1).strip()
        preco = PRECO_RS.search(texto)
        mudanca_futura = re.search(r"depois de|a partir de|sai de linha", texto, re.IGNORECASE)
        correcoes.append({"codigo": codigo.group(1), "acabamento": acabamento,
                          "novo_preco": valor(preco.group(1)) if preco and not mudanca_futura else None,
                          "descricao": texto})
    return correcoes, inicio


def ocr_da_pagina(pdf: Path, indice: int) -> list[list[dict]]:
    import numpy as np
    import pypdfium2 as pdfium
    from rapidocr_onnxruntime import RapidOCR

    imagem = pdfium.PdfDocument(str(pdf))[indice].render(scale=3).to_pil()
    resultado, _ = RapidOCR()(np.array(imagem))
    caixas = [{"x": box[0][0], "y": (box[0][1] + box[2][1]) / 2, "texto": texto.strip(), "conf": float(conf)}
              for box, texto, conf in (resultado or [])]
    caixas.sort(key=lambda c: c["y"])
    linhas: list[list[dict]] = []
    for caixa in caixas:
        if linhas and abs(linhas[-1][-1]["y"] - caixa["y"]) < 14:
            linhas[-1].append(caixa)
        else:
            linhas.append([caixa])
    return [sorted(l, key=lambda c: c["x"]) for l in linhas]


def sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower().replace(" ", "")


def preco_ocr(texto: str) -> str:
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) < 3:
        return ""
    inteiro, centavos = digitos[:-2], digitos[-2:]
    return f"{int(inteiro):,}".replace(",", ".") + "," + centavos


def ler_pagina_escaneada(pdf: Path, indice: int, num: int) -> list[dict]:
    linhas = ocr_da_pagina(pdf, indice)
    categoria = next((" ".join(c["texto"] for c in l) for l in linhas[1:4] if len(l) == 1 and len(l[0]["texto"]) < 40), "")
    itens, colunas, layout, atual = [], {}, None, None
    for linha in linhas:
        textos = [sem_acento(c["texto"]) for c in linha]
        if any(t.startswith("grade") for t in textos):
            layout = "grades"
            colunas = {c["x"]: nome for c in linha for nome in COLUNAS_GRADE if sem_acento(nome) == sem_acento(c["texto"])}
            colunas.update({c["x"]: "Medidas" for c in linha if "medidas" in sem_acento(c["texto"])})
            continue
        if "acabamento" in textos:
            layout = "lista"
            colunas = {c["x"]: sem_acento(c["texto"]) for c in linha}
            continue
        codigo = next((c["texto"] for c in linha if re.fullmatch(r"[A-Z]{3}-\d{2,3}", c["texto"])), None)
        medidas = next((c["texto"] for c in linha if re.search(r"\d+\s*[×x]\s*\d+", c["texto"])), "")
        precos = [c for c in linha if re.fullmatch(r"[\d.,]+", c["texto"]) and len(re.sub(r"\D", "", c["texto"])) >= 3]
        if layout == "grades" and codigo:
            x_medidas = min((x for x, n in colunas.items() if n == "Medidas"), default=1e9)
            produto = " ".join(c["texto"] for c in linha
                               if c["texto"] not in (codigo, medidas) and c not in precos and c["x"] < x_medidas)
            por_coluna = {}
            for p in precos:
                x_coluna = min((x for x, n in colunas.items() if n in COLUNAS_GRADE), key=lambda x: abs(x - p["x"]))
                por_coluna[colunas[x_coluna]] = p["texto"]
            for grade in COLUNAS_GRADE:
                bruto = por_coluna.get(grade, "")
                itens.append(novo_item(codigo, produto, categoria, "", grade, normalizar_medidas(medidas),
                                       preco_ocr(bruto) if bruto else "—", num))
                itens[-1]["preco_texto"] = bruto or "(vazio no OCR)"
        elif layout == "lista" and precos:
            x_acab = min((x for x, n in colunas.items() if n == "acabamento"), default=0)
            acabamento = " ".join(c["texto"] for c in linha if abs(c["x"] - x_acab) < 120 and c not in precos)
            if codigo:
                atual = {"codigo": codigo, "medidas": normalizar_medidas(medidas),
                         "produto": " ".join(c["texto"] for c in linha
                                             if c["texto"] not in (codigo, medidas, acabamento) and c not in precos
                                             and c["x"] < x_acab - 150)}
            if atual:
                itens.append(novo_item(atual["codigo"], atual["produto"], categoria, "", acabamento,
                                       atual["medidas"], preco_ocr(precos[-1]["texto"]), num))
                itens[-1]["preco_texto"] = precos[-1]["texto"]
    return itens


def ler_pdf_gratis(pdf: Path) -> dict:
    import pdfplumber

    extracao = {"fornecedor": "", "numero_tabela": "", "vigencia": "", "condicoes": [], "itens": [], "correcoes": []}
    with pdfplumber.open(str(pdf)) as documento:
        primeira = documento.pages[0].extract_text() or ""
        extracao["fornecedor"] = re.split(r"\s+TABELA", primeira.splitlines()[0], flags=re.IGNORECASE)[0].strip() if primeira else ""
        numero = re.search(r"TABELA DE PREÇOS N[º°o]\s*(\d+)", primeira, re.IGNORECASE)
        vigencia = re.search(r"Vigência a partir de (\d{2}/\d{2}/\d{4})", primeira, re.IGNORECASE)
        extracao["numero_tabela"] = numero.group(1) if numero else ""
        extracao["vigencia"] = vigencia.group(1) if vigencia else ""
        extracao["condicoes"] = [re.sub(r"^\d\.\s*", "", l).strip() for l in primeira.splitlines() if re.match(r"^\d\.\s", l)]

        contexto = {"produto": ""}
        for indice, pagina in enumerate(documento.pages):
            num = indice + 1
            texto = pagina.extract_text() or ""
            if len(texto.strip()) < MINIMO_TEXTO:
                extracao["itens"] += ler_pagina_escaneada(pdf, indice, num)
                continue
            categoria = titulo_da_secao(pagina)
            if "Grade 1" in texto and "Configuração" in texto:
                extracao["itens"] += ler_tabela_de_grades(pagina, num, categoria, contexto)
                continue
            correcoes, limite = ler_correcoes(pagina)
            extracao["correcoes"] += correcoes
            meio = pagina.width / 2
            for coluna in (pagina.crop((0, 0, meio, pagina.height)), pagina.crop((meio, 0, pagina.width, pagina.height))):
                extracao["itens"] += ler_cartoes(coluna, num, categoria, limite)
    return extracao
