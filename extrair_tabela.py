"""Lê uma tabela de preços de fornecedor em PDF e gera uma planilha pronta para conferência.

Dois leitores, a mesma conferência:
- modo "gratis" (padrão): pdfplumber nas páginas com texto e OCR local (RapidOCR) na página escaneada. Sem custo.
- modo "ia": o Claude lê o PDF inteiro via API e devolve JSON estruturado. Serve para layouts novos.
Depois, regras simples em Python conferem a leitura e separam só o que precisa de olho humano.
A pessoa deixa de digitar 104 preços e passa a revisar poucas linhas marcadas.

Uso:
    python extrair_tabela.py tabela.pdf
    python extrair_tabela.py tabela.pdf --modo ia
    python extrair_tabela.py tabela.pdf --anterior planilha_do_mes_passado.xlsx
    python extrair_tabela.py tabela.pdf --json extracao.json     # usa uma extração salva

Credencial do modo ia: `ant auth login` ou a variável ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

MODELO = "claude-opus-5-5"
ORDEM_GRADES = ["grade 1", "grade 2", "grade 3", "grade 4", "couro"]
LIMITE_VARIACAO = 0.10

OK, CONFERIR, CORRIGIDO, SEM_PRECO = "OK", "CONFERIR", "CORRIGIDO", "SEM PREÇO"

NUMERO_OU_NULO = {"anyOf": [{"type": "number"}, {"type": "null"}]}
SCHEMA = {
    "type": "object",
    "properties": {
        "fornecedor": {"type": "string"},
        "numero_tabela": {"type": "string"},
        "vigencia": {"type": "string"},
        "condicoes": {"type": "array", "items": {"type": "string"}},
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "codigo": {"type": "string"},
                    "produto": {"type": "string"},
                    "categoria": {"type": "string"},
                    "configuracao": {"type": "string"},
                    "acabamento": {"type": "string"},
                    "medidas": {"type": "string"},
                    "preco": NUMERO_OU_NULO,
                    "preco_texto": {"type": "string"},
                    "situacao": {"type": "string", "enum": ["preco", "sob_consulta", "indisponivel"]},
                    "preco_regular": NUMERO_OU_NULO,
                    "promocao_ate": {"type": "string"},
                    "pagina": {"type": "integer"},
                },
                "required": ["codigo", "produto", "categoria", "configuracao", "acabamento", "medidas", "preco",
                             "preco_texto", "situacao", "preco_regular", "promocao_ate", "pagina"],
                "additionalProperties": False,
            },
        },
        "correcoes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "codigo": {"type": "string"},
                    "acabamento": {"type": "string"},
                    "novo_preco": NUMERO_OU_NULO,
                    "descricao": {"type": "string"},
                },
                "required": ["codigo", "acabamento", "novo_preco", "descricao"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["fornecedor", "numero_tabela", "vigencia", "condicoes", "itens", "correcoes"],
    "additionalProperties": False,
}

INSTRUCOES = """Você extrai tabelas de preço de fornecedores de móveis para uma planilha.
Leia TODAS as páginas do PDF, inclusive as que forem imagem escaneada.

Regras:
- Um item por combinação de código + configuração + acabamento. Em tabelas com colunas de grade de tecido
  (Grade 1, Grade 2, ..., Couro), gere um item por coluna, com acabamento igual ao nome da coluna.
- Quando o nome do produto aparece só na primeira linha de um grupo, repita-o nas linhas seguintes do mesmo grupo,
  inclusive quando o grupo continua na página seguinte.
- preco: número em reais, sem símbolo (ex.: "9.870,00" vira 9870). Copie EXATAMENTE como está impresso, mesmo que
  pareça errado: a conferência é feita depois, por regras.
- preco_texto: o preço como aparece impresso, caractere a caractere.
- "sob consulta" vira situacao="sob_consulta" e preco=null; "—" ou célula vazia vira situacao="indisponivel" e
  preco=null.
- Preço promocional (valor riscado + valor novo): preco = valor promocional, preco_regular = valor riscado,
  promocao_ate = data de validade da promoção.
- Seções de correção/errata/avisos (ex.: "Correções desta edição") NÃO alteram os itens: liste cada uma em
  correcoes, com o código, o acabamento afetado e o novo preço (null se a correção não muda o preço).
- condicoes: as condições comerciais gerais em frases curtas (IPI, frete, descontos, tecido do cliente).
- Não invente itens nem preços. Se algo estiver ilegível, use preco=null e explique em preco_texto."""


def ler_pdf_com_ia(pdf: Path) -> dict:
    import anthropic

    cliente = anthropic.Anthropic()
    dados = base64.standard_b64encode(pdf.read_bytes()).decode()
    with cliente.beta.messages.stream(
        model=MODELO,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=INSTRUCOES,
        messages=[{
            "role": "user",
            "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": dados}},
                {"type": "text", "text": "Extraia a tabela de preços deste PDF."},
            ],
        }],
    ) as stream:
        resposta = stream.get_final_message()
    if resposta.stop_reason == "refusal":
        raise RuntimeError("O modelo recusou o pedido.")
    if resposta.stop_reason == "max_tokens":
        raise RuntimeError("A resposta foi cortada pelo limite de tokens; divida o PDF.")
    texto = next(bloco.text for bloco in resposta.content if bloco.type == "text")
    return json.loads(texto)


def paginas_sem_texto(pdf: Path) -> set[int]:
    from pypdf import PdfReader

    leitor = PdfReader(str(pdf))
    return {i + 1 for i, pagina in enumerate(leitor.pages) if len((pagina.extract_text() or "").strip()) < 50}


def variacao(item: dict) -> str:
    return " · ".join(parte for parte in (item["configuracao"], item["acabamento"]) if parte)


def chave(item: dict) -> tuple[str, str]:
    return (item["codigo"].strip().upper(), variacao(item).strip().lower())


PRIORIDADE = {OK: 0, SEM_PRECO: 1, CORRIGIDO: 2, CONFERIR: 3}


def marcar(linha: dict, status: str, motivo: str) -> None:
    if PRIORIDADE[status] > PRIORIDADE[linha["status"]]:
        linha["status"] = status
    linha["motivos"].append(motivo)


def conferir(extracao: dict, escaneadas: set[int], anterior: dict[tuple, float]) -> list[dict]:
    linhas = []
    for item in extracao["itens"]:
        linhas.append({**item, "variacao": variacao(item), "preco_impresso": item["preco_texto"],
                       "status": OK if item["situacao"] == "preco" else SEM_PRECO, "motivos": []})
        if item["situacao"] == "sob_consulta":
            linhas[-1]["motivos"].append("sob consulta")
        if item["situacao"] == "indisponivel":
            linhas[-1]["motivos"].append("não disponível nesta grade/acabamento")

    regra_grades_fora_de_ordem(linhas)
    regra_preco_destoa_do_produto(linhas)
    for linha in linhas:
        if linha["pagina"] not in escaneadas:
            regra_formato_do_preco(linha)
        regra_promocao(linha)
        if linha["pagina"] in escaneadas:
            marcar(linha, CONFERIR, f"lido de página escaneada (p. {linha['pagina']}): confira contra a imagem")
    aplicar_correcoes(linhas, extracao.get("correcoes", []))
    regra_duplicados(linhas)
    if anterior:
        regra_comparar_com_anterior(linhas, anterior)
    return linhas


def regra_grades_fora_de_ordem(linhas: list[dict]) -> None:
    grupos = defaultdict(list)
    for linha in linhas:
        if linha["acabamento"].strip().lower() in ORDEM_GRADES and linha["preco"] is not None:
            grupos[(linha["codigo"], linha["configuracao"])].append(linha)
    for grupo in grupos.values():
        grupo.sort(key=lambda l: ORDEM_GRADES.index(l["acabamento"].strip().lower()))
        for i, linha in enumerate(grupo):
            anterior = grupo[i - 1]["preco"] if i > 0 else None
            seguinte = grupo[i + 1]["preco"] if i + 1 < len(grupo) else None
            if (anterior and linha["preco"] < anterior) and (seguinte is None or linha["preco"] < seguinte):
                marcar(linha, CONFERIR, f"mais barato que a grade anterior (R$ {anterior:,.2f}): possível erro de digitação"
                       .replace(",", "X").replace(".", ",").replace("X", "."))


def regra_preco_destoa_do_produto(linhas: list[dict]) -> None:
    por_codigo = defaultdict(list)
    for linha in linhas:
        if linha["preco"] is not None:
            por_codigo[linha["codigo"]].append(linha)
    for grupo in por_codigo.values():
        if len(grupo) < 3:
            continue
        mediana = statistics.median(l["preco"] for l in grupo)
        for linha in grupo:
            if linha["preco"] < mediana * 0.3 or linha["preco"] > mediana * 3:
                if not any("erro de digitação" in m for m in linha["motivos"]):
                    marcar(linha, CONFERIR, "preço muito diferente das outras variações do mesmo produto")


def regra_formato_do_preco(linha: dict) -> None:
    texto = linha["preco_texto"]
    if linha["preco"] is not None and re.search(r"\d", texto) and not re.search(r",\d{2}(\D|$)", texto):
        marcar(linha, CONFERIR, f"preço impresso sem centavos ('{texto}')")


def regra_promocao(linha: dict) -> None:
    if linha.get("promocao_ate"):
        regular = linha.get("preco_regular")
        complemento = f"; depois volta a R$ {regular:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if regular else ""
        marcar(linha, CONFERIR, f"preço promocional válido até {linha['promocao_ate']}{complemento}")


def aplicar_correcoes(linhas: list[dict], correcoes: list[dict]) -> None:
    for correcao in correcoes:
        alvo = [l for l in linhas
                if l["codigo"].upper() == correcao["codigo"].upper()
                and correcao["acabamento"].strip().lower() in l["acabamento"].strip().lower()]
        if not alvo:
            linhas.append({"codigo": correcao["codigo"], "produto": "", "categoria": "", "configuracao": "",
                           "acabamento": correcao["acabamento"], "variacao": correcao["acabamento"], "medidas": "",
                           "preco": correcao["novo_preco"], "preco_impresso": "", "pagina": 0,
                           "status": CONFERIR, "motivos": [f"correção sem item correspondente: {correcao['descricao']}"]})
            continue
        for linha in alvo:
            if correcao["novo_preco"] is not None and correcao["novo_preco"] != linha["preco"]:
                antes = linha["preco_impresso"] or linha["preco"]
                linha["preco"] = correcao["novo_preco"]
                if linha["situacao"] != "preco":
                    linha["status"] = OK
                marcar(linha, CORRIGIDO, f"corrigido pela errata do fornecedor (impresso: {antes})")
            else:
                linha["motivos"].append(f"aviso do fornecedor: {correcao['descricao']}")


def regra_duplicados(linhas: list[dict]) -> None:
    vistos = defaultdict(list)
    for linha in linhas:
        vistos[chave(linha)].append(linha)
    for grupo in vistos.values():
        if len(grupo) > 1:
            for linha in grupo:
                marcar(linha, CONFERIR, "item repetido na extração")


def regra_comparar_com_anterior(linhas: list[dict], anterior: dict[tuple, float]) -> None:
    for linha in linhas:
        antes = anterior.get(chave(linha))
        if antes is None:
            marcar(linha, CONFERIR, "item novo: não estava na tabela anterior")
            continue
        linha["preco_anterior"] = antes
        if linha["preco"] is not None and antes:
            linha["variacao_pct"] = linha["preco"] / antes - 1
            if abs(linha["variacao_pct"]) > LIMITE_VARIACAO:
                marcar(linha, CONFERIR, f"mudou {linha['variacao_pct']:+.0%} em relação à tabela anterior")


def ler_anterior(caminho: Path | None) -> dict[tuple, float]:
    if not caminho:
        return {}
    from openpyxl import load_workbook

    planilha = load_workbook(caminho, read_only=True)["Preços"]
    linhas = planilha.iter_rows(values_only=True)
    cabecalho = list(next(linhas))
    i_cod, i_var, i_preco = cabecalho.index("Código"), cabecalho.index("Variação"), cabecalho.index("Preço (R$, sem IPI)")
    return {(str(l[i_cod]).upper(), str(l[i_var]).lower()): l[i_preco] for l in linhas if l[i_cod]}


def gerar_planilha(extracao: dict, linhas: list[dict], destino: Path, tem_anterior: bool) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    cores = {OK: "E2F0D9", CONFERIR: "FFF2CC", CORRIGIDO: "DDEBF7", SEM_PRECO: "EDEDED"}
    colunas = ["Status", "Código", "Produto", "Categoria", "Variação", "Medidas", "Preço (R$, sem IPI)",
               "Preço impresso", "Página", "Motivo / observação"]
    if tem_anterior:
        colunas[7:7] = ["Preço anterior", "Variação %"]

    def valores(linha):
        base = [linha["status"], linha["codigo"], linha["produto"], linha["categoria"], linha["variacao"],
                linha["medidas"], linha["preco"], linha["preco_impresso"], linha["pagina"] or "", "; ".join(linha["motivos"])]
        if tem_anterior:
            base[7:7] = [linha.get("preco_anterior"), linha.get("variacao_pct")]
        return base

    def preencher(aba, conjunto, com_decisao=False):
        cab = colunas + (["Decisão do conferente", "Preço final"] if com_decisao else [])
        aba.append(cab)
        for c in aba[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F4E46")
        for linha in conjunto:
            aba.append(valores(linha))
            for c in aba[aba.max_row]:
                c.fill = PatternFill("solid", fgColor=cores[linha["status"]])
        i_preco = cab.index("Preço (R$, sem IPI)") + 1
        for (c,) in aba.iter_rows(min_row=2, min_col=i_preco, max_col=i_preco):
            c.number_format = '#,##0.00'
        if tem_anterior:
            i_pct = cab.index("Variação %") + 1
            for (c,) in aba.iter_rows(min_row=2, min_col=i_pct, max_col=i_pct):
                c.number_format = '+0.0%;-0.0%'
        larguras = {"Status": 12, "Código": 10, "Produto": 24, "Categoria": 22, "Variação": 34, "Medidas": 16,
                    "Motivo / observação": 70, "Decisão do conferente": 22, "Preço final": 14}
        for i, nome in enumerate(cab, start=1):
            aba.column_dimensions[aba.cell(1, i).column_letter].width = larguras.get(nome, 15)
        for linha in aba.iter_rows(min_row=2):
            linha[-1 if not com_decisao else -3].alignment = Alignment(wrap_text=True, vertical="top")
        aba.freeze_panes = "C2"
        aba.auto_filter.ref = aba.dimensions

    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    contagem = defaultdict(int)
    for linha in linhas:
        contagem[linha["status"]] += 1
    resumo.append(["Fornecedor", extracao["fornecedor"]])
    resumo.append(["Tabela nº", extracao["numero_tabela"]])
    resumo.append(["Vigência", extracao["vigencia"]])
    resumo.append(["Total de linhas", len(linhas)])
    for status in (OK, CORRIGIDO, CONFERIR, SEM_PRECO):
        resumo.append([f"  {status}", contagem[status]])
    resumo.append([])
    resumo.append(["Condições comerciais (para cadastro)"])
    for condicao in extracao.get("condicoes", []):
        resumo.append(["", condicao])
    resumo.append([])
    resumo.append(["Como usar", "1) Confira só a aba 'Conferir'. 2) Preencha 'Decisão' e 'Preço final'. "
                                 "3) As linhas OK e CORRIGIDO já podem ser importadas."])
    resumo.column_dimensions["A"].width = 34
    resumo.column_dimensions["B"].width = 90
    for celula in ("A1", "A2", "A3", "A4", "A10"):
        resumo[celula].font = Font(bold=True)

    preencher(livro.create_sheet("Conferir"), [l for l in linhas if l["status"] in (CONFERIR, CORRIGIDO)], com_decisao=True)
    preencher(livro.create_sheet("Preços"), linhas)
    livro.save(destino)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--modo", choices=["gratis", "ia"], default="gratis",
                        help="gratis: pdfplumber + OCR local (padrão); ia: Claude via API")
    parser.add_argument("--json", type=Path, help="usa uma extração salva em vez de ler o PDF")
    parser.add_argument("--anterior", type=Path, help="planilha do mês anterior, para comparar preços")
    parser.add_argument("--saida", type=Path)
    args = parser.parse_args()

    if args.json:
        extracao = json.loads(args.json.read_text(encoding="utf-8"))
    else:
        if args.modo == "ia":
            print("Lendo o PDF com o Claude (API)...")
            extracao = ler_pdf_com_ia(args.pdf)
        else:
            print("Lendo o PDF localmente (pdfplumber + OCR)...")
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from leitor_gratuito import ler_pdf_gratis
            extracao = ler_pdf_gratis(args.pdf)
        salvo = args.pdf.with_suffix(".extracao.json")
        salvo.write_text(json.dumps(extracao, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Extração salva em {salvo.name}")

    escaneadas = paginas_sem_texto(args.pdf)
    linhas = conferir(extracao, escaneadas, ler_anterior(args.anterior))
    destino = args.saida or args.pdf.with_name(f"precos_{extracao['fornecedor'].split()[0].lower()}_tabela{extracao['numero_tabela']}.xlsx")
    gerar_planilha(extracao, linhas, destino, bool(args.anterior))

    contagem = defaultdict(int)
    for linha in linhas:
        contagem[linha["status"]] += 1
    print(f"{len(linhas)} linhas: " + ", ".join(f"{n} {s}" for s, n in contagem.items()))
    if escaneadas:
        print(f"Páginas escaneadas (sem texto): {sorted(escaneadas)}")
    print(f"Planilha: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
