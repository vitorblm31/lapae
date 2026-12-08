# dados/bruto/

Pasta dos dados originais enviados pelo LAPAE. A planilha contém apenas contagens de exames agregadas por série e mês,
sem identificação de pacientes, e é publicada no repositório com autorização do demandante. O código só lê esta pasta; nunca grava nela.

## Como obter novamente

1. Pedir ao demandante (Frederico Torres, LAPAE) o relatório mensal de exames por policlínica ou USF,
   com os municípios cobertos, **agregado e sem identificação de pacientes**.
2. Salvar o(s) arquivo(s) `.csv` ou `.xlsx` nesta pasta, sem editá-los.
3. Registrar na tabela abaixo a data de recebimento, o nome do arquivo e quem enviou.

| Data de recebimento | Arquivo | Enviado por | Período coberto | Observações |
|---|---|---|---|---|
| [preencher] | `dados_lapae.xlsx` | Frederico Torres (LAPAE) | ago/2025 a set/2026 | 6 séries (4 unidades, SUS e Particulares); uma coluna por mês; sem município |

## Formato lido pelo código

`carregar_mensal_agregado()` (`src/dados.py`) lê planilhas `.xlsx` com uma linha por série e uma coluna por mês
no formato `Mês(ano)`, por exemplo `Agosto(2025)`. O MVP aceita uma planilha atualizada no mesmo formato.
