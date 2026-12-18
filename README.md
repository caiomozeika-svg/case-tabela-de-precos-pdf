# Tabela de preços em PDF → planilha conferida

Case prático – Analista de IA e Automação de Processos (Novo Ambiente).

**A ideia em uma frase:** um leitor lê o PDF, regras simples em código conferem o que ele leu, e a pessoa revisa só as
linhas marcadas em amarelo, em vez de digitar todos os preços.

## Duas opções de leitura

| | **Opção 1 · Gratuita** (usada neste case) | **Opção 2 · API do Claude** (paga) |
|---|---|---|
| Como lê | `pdfplumber` no texto + OCR local (RapidOCR) na página escaneada | Claude Opus 5.5 lê o PDF inteiro, texto e imagem |
| Custo | zero | estimativa: US$ 0,30 a 0,50 por tabela de 5 páginas* |
| Onde o PDF vai | fica no computador | é enviado à API da Anthropic |
| Layout novo | precisa de ajuste no código do leitor | entende sem programar |
| Como rodar | `python extrair_tabela.py tabela.pdf` | `python extrair_tabela.py tabela.pdf --modo ia` |
| Situação | rodada: gerou a planilha entregue (104/104 preços) | código pronto, não rodado neste case (exige conta paga) |

\* Estimativa sem medição, feita pelo preço público do Opus 5.5 (US$ 4 por milhão de tokens de entrada e US$ 20 de
saída). O valor real sai no piloto.

As duas devolvem o mesmo JSON e passam pelas mesmas regras e pelo mesmo `avaliar.py`. O caminho sugerido é começar
pela opção 1 e usar a opção 2 só quando chegar um fornecedor com layout que o leitor gratuito não conhece.

## Como funciona

1. **Leitura (opção 1 ou 2, mesma saída em JSON de formato fixo):**
   - **Opção 1, gratuita (padrão):** `pdfplumber` lê o texto e a posição de cada palavra nas páginas com texto.
     Reconhece a tabela de grades (Grade 1 … Couro) pela posição das colunas e os cartões com pontilhado
     ("Freijó ..... R$ 6.850,00") pela fonte. A página escaneada vira imagem (`pypdfium2`) e passa pelo
     **RapidOCR**, um modelo de OCR que roda localmente; os preços são encaixados nas colunas pela posição.
   - **Opção 2, API do Claude (`--modo ia`):** o PDF inteiro vai para o Claude, que devolve o mesmo JSON
     (structured output).
2. **Conferência (regras em Python, explicáveis):**
   - grade mais barata que a anterior → possível erro de digitação;
   - preço que destoa das outras variações do mesmo produto;
   - preço impresso sem centavos;
   - promoção com prazo;
   - linhas lidas de página escaneada (OCR) → sempre conferir contra a imagem;
   - errata do fornecedor aplicada automaticamente, com o valor impresso guardado;
   - item repetido;
   - opcional (`--anterior`): variação maior que 10% em relação à planilha do mês anterior, ou item novo.
3. **Planilha com semáforo:** verde (OK), azul (corrigido pela errata), amarelo (conferir, com motivo e página),
   cinza (sem preço). A aba **Conferir** traz só o que precisa de olho humano, com colunas para a decisão.

## Rodar

```
pip install -r requirements.txt
python extrair_tabela.py Case_IA_Tabela_de_Precos_Exemplo.pdf
```

Saídas: `precos_oficina_tabela27.xlsx` e `Case_IA_Tabela_de_Precos_Exemplo.extracao.json`.

Opção 2, com a API do Claude (paga; precisa de credencial da API: `ant auth login` ou a variável ANTHROPIC_API_KEY):

```
python extrair_tabela.py Case_IA_Tabela_de_Precos_Exemplo.pdf --modo ia
```

Comparar com o mês anterior:

```
python extrair_tabela.py tabela_nova.pdf --anterior precos_oficina_tabela27.xlsx
```

## Medir a qualidade da leitura

`gabarito.json` é a leitura de referência do PDF de exemplo, feita à mão (`montar_gabarito.py`).

```
python avaliar.py Case_IA_Tabela_de_Precos_Exemplo.extracao.json gabarito.json
```

Resultado do modo gratuito no PDF de exemplo (em `avaliacao_resultado.txt`):

- 104 de 104 itens encontrados, 104 de 104 preços iguais ao gabarito, situação correta em 104;
- errata capturada;
- 7 nomes de produto da página escaneada saíram sem acento ou sem espaço no OCR ("Poltrona Jucara",
  "Mesadecentro:Calcario"). Essas linhas já vão para a aba Conferir por terem vindo de OCR.

Rode de novo sempre que mudar uma regra, o leitor ou entrar um fornecedor novo.

## Limites conhecidos

- O leitor gratuito conhece os dois layouts deste fornecedor. Um layout novo precisa de ajuste no leitor ou do modo `ia`.
- No OCR, uma célula com "—" pode não ser lida; o leitor trata coluna vazia como "indisponível" e marca para conferir.

## Ferramentas

- **Python 3** com `pdfplumber` (texto e posição), `pypdfium2` (página em imagem), `rapidocr-onnxruntime` (OCR local),
  `pypdf` (detecta página sem texto) e `openpyxl` (planilha). Tudo gratuito e de código aberto.
- **Opção 2 (paga):** `anthropic` (API do Claude Opus 5.5) para o `--modo ia`.
- **Claude Code** para apoiar o desenvolvimento.
