"""MVP do projeto LAPAE (Entrega 7): previsão mensal de exames.

Rodar, a partir da raiz do repositório:   streamlit run app.py
"""
import pandas as pd
import streamlit as st

from src import config
from src.mvp import MODELO_PRINCIPAL, REGRAS, carregar_base, meses_disponiveis, prever_mes

st.set_page_config(page_title="LAPAE | Previsão mensal de exames", layout="wide")

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def nome_mes(m) -> str:
    m = pd.Timestamp(m)
    return f"{MESES[m.month - 1]}/{m.year}"


def n(x, d=0) -> str:
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


LIMITES = """
**Condições de uso e limitações**
- A previsão é de **volume**: apoia a organização do mês e não decide sozinha. Não use para avaliar o desempenho de unidades ou de pessoas.
- O modelo aprendeu com **apenas 14 meses** (ago/2025 a set/2026). Ele **não consegue aprender sazonalidade**: o pico de outubro relatado pelo laboratório (1.971 exames em out/2025) não é previsto.
- Na avaliação da Entrega 6, o erro médio foi de cerca de 27 a 44 exames por série e mês; nas séries pequenas (Viver Mais, Particulares) o erro relativo passa de 50%.
- B e C (custos de agir ou não agir) são **hipóteses da equipe**; a capacidade de 1.850 é a média informada pelo laboratório. Ajuste os três na barra lateral.
- Só entram meses **anteriores** ao mês previsto. Use contagens fechadas: um mês ainda incompleto distorce a previsão do mês seguinte.
- Dados agregados por série e mês, sem identificação de pacientes.
"""

# ---------------- barra lateral: entradas ----------------
st.sidebar.header("Entradas")
arquivo = st.sidebar.file_uploader("Planilha atualizada (opcional, mesmo formato de dados_lapae.xlsx)", type=["xlsx"])
try:
    base = carregar_base(arquivo)
except Exception as e:  # noqa: BLE001
    st.error(f"Não foi possível ler os dados: {e}")
    st.stop()

meses = meses_disponiveis(base)
ultimo = base[config.COL_MES].max()
mes_alvo = st.sidebar.selectbox("Mês a prever", meses, index=len(meses) - 1, format_func=nome_mes,
                                help="O último mês da lista é o primeiro sem dado. Os anteriores servem para conferir a previsão contra o que de fato chegou.")
st.sidebar.subheader("Capacidade e decisão")
k = st.sidebar.number_input("Capacidade do laboratório (exames/mês)", min_value=100, max_value=10000, value=config.CAPACIDADE_K, step=50)
B = st.sidebar.number_input("B: ganho de reforçar num mês que estoura", min_value=0.1, value=config.B_HIPOTESE, step=0.5,
                            help="Em horas-equipe ou qualquer unidade comum a B e C. Hipótese da equipe.")
C = st.sidebar.number_input("C: custo de reforçar num mês que não estoura", min_value=0.1, value=config.C_HIPOTESE, step=0.5)

with st.spinner("Treinando com os meses anteriores ao mês escolhido..."):
    R = prever_mes(base, mes_alvo, k, B, C)

# ---------------- cabeçalho ----------------
st.title("Previsão mensal de exames | LAPAE")
st.caption(f"Previsão para **{nome_mes(R['mes_alvo'])}**, feita com dados até **{nome_mes(R['treino_ate'])}** "
           f"({R['n_meses_treino']} meses com histórico completo). Modelo: {MODELO_PRINCIPAL}.")

c1, c2, c3, c4 = st.columns(4)
fmin, fmax = R["faixa_total"]
c1.metric("Total previsto", f"{n(R['total'])} exames", help=f"Faixa de {int(R['nivel'] * 100)}%: {n(fmin)} a {n(fmax)}")
c1.caption(f"Faixa provável ({int(R['nivel'] * 100)}%): {n(fmin)} a {n(fmax)}")
c2.metric("Capacidade", f"{n(R['k'])} exames")
c3.metric("Chance de passar da capacidade", f"{R['prob_estouro']:.0%}")
c3.caption(f"Limiar de ação t* = C/(B+C) = {R['t_star']:.2f}")
if R["real_total"] is not None:
    erro = R["total"] - R["real_total"]
    c4.metric("Chegaram de fato", f"{n(R['real_total'])} exames", delta=f"previsão errou {n(abs(erro))} {'para mais' if erro > 0 else 'para menos'}",
              delta_color="off")
else:
    c4.metric("Chegaram de fato", "sem dado")

if R["reforcar"]:
    st.warning(f"**Recomendação: planejar reforço.** A chance de passar de {n(R['k'])} exames é {R['prob_estouro']:.0%}, "
               f"acima do limiar de {R['t_star']:.0%}.")
else:
    st.success(f"**Recomendação: mês dentro da capacidade.** A chance de passar de {n(R['k'])} exames é {R['prob_estouro']:.0%}, "
               f"abaixo do limiar de {R['t_star']:.0%}. O reforço só seria indicado com um total previsto acima de "
               f"{n(R['total_que_dispara'])} exames.")
if pd.Timestamp(R["mes_alvo"]).month == 10:
    st.error("**Atenção: outubro.** O laboratório relata que outubro é o mês mais cheio (1.971 exames em out/2025). "
             "Com 14 meses de histórico o modelo não aprende esse pico e tende a subestimar este mês.")

# ---------------- por série ----------------
st.subheader("Previsão por série")
x = R["por_serie"].sort_values("Random forest", ascending=False)
tab = pd.DataFrame({
    "Série": x[config.COL_UNIDADE],
    "Previsto": x["Random forest"].round(0).astype(int),
    "Faixa provável": [f"{n(a)} a {n(b)}" for a, b in zip(x["faixa_min"], x["faixa_max"])],
    "Mês anterior": x["lag_1"].round(0).astype(int),
    "Média 3 meses": x["media_movel_3"].round(0).astype(int),
    "Erro típico (±)": x["erro_tipico"].round(0).astype(int),
})
if "real" in x:
    tab["Chegaram de fato"] = x["real"].round(0).astype(int)
st.dataframe(tab, hide_index=True, use_container_width=True)
st.caption("Erro típico: erro absoluto médio do modelo nesta série quando previu meses passados sem conhecê-los. "
           "Faixa provável: onde o valor deve cair em cerca de 80% dos meses.")
st.markdown("**Por que esse número**")
st.markdown("\n".join(f"- **{r[config.COL_UNIDADE]}: {n(r['Random forest'])}**, {r['explicacao']}" for _, r in x.iterrows()))

col_a, col_b = st.columns(2)
with col_a:
    st.subheader("Comparação com regras simples")
    comp = pd.DataFrame({"Regra": [MODELO_PRINCIPAL] + REGRAS,
                         "Total previsto": [R["total"]] + [R["total_regras"][r] for r in REGRAS]})
    if R["real_total"] is not None:
        comp["Erro do total"] = (comp["Total previsto"] - R["real_total"]).round(0).astype(int)
    comp["Total previsto"] = comp["Total previsto"].round(0).astype(int)
    st.dataframe(comp, hide_index=True, use_container_width=True)
    st.caption("Na avaliação da Entrega 6 (meses jun a set/2026), o modelo errou em média 18 a 20 exames por série a menos "
               "que repetir o mês anterior. Contra a média do treino o ganho foi menor e não se confirmou no total de jun e jul.")
with col_b:
    st.subheader("O que o modelo mais usa")
    st.bar_chart(R["importancia"].rename("peso"), horizontal=True)

st.divider()
st.info(LIMITES)
st.caption("Projeto aplicado de MLS 2026.2, UFPB/CCSA. Equipe: Vítor Batista, Marcello Siqueira e Ricardo César. "
           "Repositório: github.com/vitorblm31/lapae")
