"""Testes do MVP: entradas só do passado, mês futuro previsto, saídas coerentes."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import COL_ALVO, COL_MES  # noqa: E402
from src.dados import agregar_mensal, limpar  # noqa: E402
from src.demo import gerar_registros_sinteticos  # noqa: E402
from src.mvp import meses_disponiveis, prever_mes  # noqa: E402


@pytest.fixture(scope="module")
def base():
    limpo, _ = limpar(gerar_registros_sinteticos())
    return agregar_mensal(limpo)


def test_ultimo_mes_disponivel_e_o_primeiro_sem_dado(base):
    meses = meses_disponiveis(base)
    assert meses[-1] == base[COL_MES].max() + pd.offsets.MonthBegin(1)


def test_previsao_nao_depende_do_mes_alvo(base):
    """Mudar o valor real do mês-alvo não pode mudar a previsão (sem vazamento)."""
    meses = meses_disponiveis(base)
    alvo = meses[-2]
    a = prever_mes(base, alvo, 1850, 2, 1)
    alterada = base.copy()
    alterada.loc[alterada[COL_MES] == alvo, COL_ALVO] *= 10
    b = prever_mes(alterada, alvo, 1850, 2, 1)
    assert a["total"] == pytest.approx(b["total"])
    assert a["treino_ate"] < alvo


def test_mes_futuro_e_limiar(base):
    R = prever_mes(base, meses_disponiveis(base)[-1], 1850, 2, 1)
    assert R["real_total"] is None and R["total"] > 0
    assert R["t_star"] == pytest.approx(1 / 3)
    assert R["faixa_total"][0] <= R["total"] <= R["faixa_total"][1]
    assert (R["por_serie"]["explicacao"].str.len() > 0).all()
    # capacidade muito baixa => recomenda reforço
    assert prever_mes(base, meses_disponiveis(base)[-1], 10, 2, 1)["reforcar"]
