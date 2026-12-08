"""Lógica do MVP (Entrega 7): prever o mês-alvo usando apenas meses anteriores a ele.

A interface (app.py) só chama estas funções. Nada aqui lê o mês-alvo: o modelo é treinado com os meses
anteriores, as variáveis do mês-alvo são defasagens desses meses e a dispersão do erro vem de previsões
fora da amostra do próprio histórico."""
from statistics import NormalDist

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from src import config
from src.config import COL_ALVO, COL_MES, COL_MUNICIPIO, COL_UNIDADE, NUMERICAS, SEMENTE
from src.dados import carregar_mensal_agregado
from src.limiar import limiar_otimo, previsto_limiar_em_exames, prob_estouro, sigma_do_total
from src.modelos import previsoes_fora_da_amostra
from src.preprocessamento import construir_pipeline
from src.variaveis import criar_variaveis, variaveis_sem_filtro

_N = NormalDist()
MODELO_PRINCIPAL = "Random forest"
REGRAS = ["Média do treino", "Persistência (mês anterior)"]
# Hiperparâmetros escolhidos por validação cruzada temporal na Entrega 6 (resultados/real/resumo.json)
PARAMS_RF = {"n_estimators": 200, "max_depth": 3, "max_features": 0.5, "min_samples_leaf": 2}
MIN_MESES_TREINO = 4  # meses com variáveis completas antes do mês-alvo


def carregar_base(arquivo=None) -> pd.DataFrame:
    """Base mensal longa (unidade, mes, exames, municipio). `arquivo`: planilha enviada pela interface,
    no mesmo formato de dados/bruto/dados_lapae.xlsx; sem ela, usa a planilha do repositório."""
    if arquivo is not None:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "enviado.xlsx").write_bytes(arquivo.read() if hasattr(arquivo, "read") else arquivo)
            base = carregar_mensal_agregado(Path(d))
        if base is None:
            raise ValueError("Planilha fora do formato esperado: uma linha por série e uma coluna por mês, como 'Agosto(2025)'.")
        return base
    base = carregar_mensal_agregado()
    if base is None:
        p = config.PROCESSADO / "base_mensal.csv"
        if not p.exists():
            raise FileNotFoundError("Coloque a planilha do LAPAE em dados/bruto/ (formato de dados_lapae.xlsx).")
        base = pd.read_csv(p, parse_dates=[COL_MES])
    return base


def colunas(base: pd.DataFrame) -> list[str]:
    tem_mun = COL_MUNICIPIO in base.columns and base[COL_MUNICIPIO].notna().any()
    return NUMERICAS + [COL_UNIDADE] + ([COL_MUNICIPIO] if tem_mun else []) + ["mes_do_ano"]


def meses_disponiveis(base: pd.DataFrame) -> list[pd.Timestamp]:
    """Meses que podem ser previstos: do primeiro com histórico suficiente até o mês seguinte ao último dado."""
    feats, _ = criar_variaveis(base)
    meses_feat = sorted(feats[COL_MES].unique())
    if len(meses_feat) < MIN_MESES_TREINO:
        return []
    ultimo = base[COL_MES].max()
    candidatos = [pd.Timestamp(m) for m in meses_feat[MIN_MESES_TREINO:]] + [ultimo + pd.offsets.MonthBegin(1)]
    return candidatos


def _pipeline(cols):
    num = [c for c in NUMERICAS if c in cols]
    cat = [c for c in cols if c not in num]
    return construir_pipeline(RandomForestRegressor(random_state=SEMENTE, n_jobs=1, **PARAMS_RF), num, cat, escalar=False)


def prever_mes(base: pd.DataFrame, mes_alvo, k: float, B: float, C: float, nivel: float = config.NIVEL_INTERVALO) -> dict:
    """Previsão do mês-alvo por série e no total, com faixa, chance de passar de k e recomendação.
    Usa só meses < mes_alvo. Se o mês-alvo já tiver dado real, ele é mostrado à parte, para conferência."""
    mes_alvo = pd.Timestamp(mes_alvo)
    hist = base[base[COL_MES] < mes_alvo].copy()
    real = base[base[COL_MES] == mes_alvo].set_index(COL_UNIDADE)[COL_ALVO] if (base[COL_MES] == mes_alvo).any() else None
    cols = colunas(base)

    treino, _ = criar_variaveis(hist)
    assert treino[COL_MES].max() < mes_alvo
    unidades = sorted(hist[COL_UNIDADE].unique())
    futuro = pd.DataFrame({COL_UNIDADE: unidades, COL_MES: mes_alvo, COL_ALVO: np.nan})
    if COL_MUNICIPIO in hist.columns:
        futuro[COL_MUNICIPIO] = hist.groupby(COL_UNIDADE)[COL_MUNICIPIO].last().reindex(unidades).to_numpy()
    x = variaveis_sem_filtro(pd.concat([hist, futuro], ignore_index=True))
    x = x[x[COL_MES] == mes_alvo].reset_index(drop=True)
    x = x[x[["lag_1", "lag_2", "lag_3", "media_movel_3"]].notna().all(axis=1)].reset_index(drop=True)

    modelo = _pipeline(cols).fit(treino[cols], treino[COL_ALVO])
    x["Random forest"] = modelo.predict(x[cols])
    media_treino = treino.groupby(COL_UNIDADE)[COL_ALVO].mean()
    x["Média do treino"] = x[COL_UNIDADE].map(media_treino)
    x["Persistência (mês anterior)"] = x["lag_1"]

    # dispersão do erro: previsões fora da amostra no próprio histórico (janela expansiva)
    oof = previsoes_fora_da_amostra(_pipeline(cols), treino, colunas=cols)
    sig = sigma_do_total(oof)
    erro_tipico = (oof[COL_ALVO] - oof["previsto"]).abs().groupby(oof[COL_UNIDADE]).mean()
    z = _N.inv_cdf(0.5 + nivel / 2)

    # faixa por série: erro quadrático médio da própria série nas previsões fora da amostra
    rms_serie = (oof[COL_ALVO] - oof["previsto"]).pow(2).groupby(oof[COL_UNIDADE]).mean().pow(0.5)
    sd = x[COL_UNIDADE].map(rms_serie).fillna(sig["sigma_unidade"])
    x["faixa_min"] = (x["Random forest"] - z * sd).clip(lower=0)
    x["faixa_max"] = x["Random forest"] + z * sd
    x["erro_tipico"] = x[COL_UNIDADE].map(erro_tipico)
    x["explicacao"] = [explicar(r) for _, r in x.iterrows()]
    if real is not None:
        x["real"] = x[COL_UNIDADE].map(real)

    total = float(x["Random forest"].sum())
    t_star = limiar_otimo(B, C)
    p = float(prob_estouro([total], k, sig["sigma"])[0])
    importancia = pd.Series(modelo.named_steps["modelo"].feature_importances_,
                            index=modelo.named_steps["pre"].get_feature_names_out())
    return {
        "mes_alvo": mes_alvo, "treino_ate": hist[COL_MES].max(), "n_meses_treino": int(treino[COL_MES].nunique()),
        "por_serie": x, "total": total,
        "total_regras": {r: float(x[r].sum()) for r in REGRAS},
        "faixa_total": (max(0.0, total - z * sig["sigma"]), total + z * sig["sigma"]),
        "sigma_total": sig["sigma"], "n_meses_sigma": sig["n_meses"], "nivel": nivel,
        "k": k, "B": B, "C": C, "t_star": t_star, "prob_estouro": p,
        "reforcar": p >= t_star, "total_que_dispara": previsto_limiar_em_exames(k, sig["sigma"], t_star),
        "real_total": float(real.sum()) if real is not None else None,
        "importancia": _agrupar_importancia(importancia),
    }


def explicar(r: pd.Series) -> str:
    """Explicação de um caso em termos que o demandante usa: comparação com o mês anterior e com a média recente."""
    p, ant, mm = r["Random forest"], r["lag_1"], r["media_movel_3"]
    def rel(a, b, nome):
        d = a - b
        if abs(d) < max(5, 0.03 * b):
            return f"perto do {nome}"
        return f"{abs(d):.0f} {'acima' if d > 0 else 'abaixo'} do {nome}"
    txt = f"{rel(p, ant, 'mês anterior')} ({ant:.0f}); {rel(p, mm, 'patamar dos últimos 3 meses')} ({mm:.0f})"
    if ant > 1.3 * mm:
        txt += ". O mês anterior saiu muito acima da média recente; o modelo puxa a previsão de volta para o patamar"
    elif ant < 0.7 * mm:
        txt += ". O mês anterior saiu muito abaixo da média recente; o modelo puxa a previsão de volta para o patamar"
    return txt + "."


def _agrupar_importancia(imp: pd.Series) -> pd.Series:
    nomes = {"lag_1": "Mês anterior", "lag_2": "Dois meses antes", "lag_3": "Três meses antes",
             "media_movel_3": "Média dos últimos 3 meses", "dias_uteis": "Dias úteis do mês",
             COL_UNIDADE: "Qual é a série", COL_MUNICIPIO: "Município", "mes_do_ano": "Mês do ano"}
    agrup = {}
    for nome, v in imp.items():
        base = nome.split("__", 1)[1]
        chave = next((c for c in nomes if base == c or base.startswith(c + "_")), base)
        agrup[nomes.get(chave, chave)] = agrup.get(nomes.get(chave, chave), 0) + v
    return pd.Series(agrup).sort_values(ascending=False)
