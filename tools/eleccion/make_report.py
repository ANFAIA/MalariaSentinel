"""Tablas (CSV) y figuras pequenas del informe de eleccion de persona, a partir de runs/eleccion/res/*.jsonl."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib  # noqa: E402

RES = lib.SCRATCH / "res"
OUT = lib.REPO / "docs" / "plans" / "in-process" / "eleccion-persona"
OUT.mkdir(parents=True, exist_ok=True)


def load(suite):
    rows = [json.loads(line) for line in open(RES / f"{suite}.jsonl")]
    return pd.DataFrame([r for r in rows if "error" not in r])


def ci(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return float("nan")
    return float(stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x)))


def summ(df, cols, ref=None, log_cols=()):
    """mean +- 95% CI per arm; if ref: paired difference (same seed) vs the reference arm."""
    rows = []
    for arm, g in df.groupby("arm", sort=False):
        r = {"arm": arm, "n": len(g)}
        for c in cols:
            r[c] = g[c].mean()
            r[c + "_ci"] = ci(g[c])
        if ref:
            base = df[df.arm == ref].set_index("seed")
            gg = g.set_index("seed")
            for c in cols:
                d = (gg[c] - base[c]).dropna()
                r[c + "_d"] = d.mean()
                r[c + "_dci"] = ci(d)
            for c in log_cols:
                d = (np.log(gg[c]) - np.log(base[c])).replace([np.inf, -np.inf], np.nan).dropna()
                r[c + "_logratio"] = d.mean()
                r[c + "_logratio_ci"] = ci(d)
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    core = ["bites", "people_bitten", "s_top10", "gini_bitten", "top20pct_bitten", "collision", "n_eff",
            "frac_rank1", "first_s_top10", "day1_s_top10", "frac_day1"]
    # ---- T1 reference
    ref = load("ref")
    t1 = summ(ref, core, ref="C0_e27_control")
    t1.to_csv(OUT / "t1_referencia.csv", index=False)
    # ---- T2 start site
    st = load("start")
    t2 = summ(st, core + ["disp_index"], ref="start0000_ctl", log_cols=["n_eff"])
    t2.to_csv(OUT / "t2_sitio_de_partida.csv", index=False)
    # ---- T3 factorial
    fa = load("fact")
    t3 = summ(fa, core, ref="f_st0000_mob0_N100k", log_cols=["n_eff"])
    t3.to_csv(OUT / "t3_factorial.csv", index=False)
    # main effects on log N_eff and on s_top10 (paired by seed)
    fa = fa.copy()
    fa["st"] = fa.arm.str.extract(r"st(\d+)")[0].astype(int)
    fa["mob"] = fa.arm.str.extract(r"mob(\d)")[0].astype(int)
    fa["N"] = fa.arm.str.extract(r"N(\d+)k")[0].astype(int)
    fa["ln_neff"] = np.log(fa.n_eff)
    eff = []
    for fct, lo, hi in (("st", 0, 1000), ("mob", 0, 1), ("N", 100, 10)):
        for m in ("ln_neff", "s_top10"):
            a = fa[fa[fct] == hi].groupby("seed")[m].mean()
            b = fa[fa[fct] == lo].groupby("seed")[m].mean()
            d = (a - b).dropna()
            eff.append({"factor": fct, "from": lo, "to": hi, "metric": m, "effect": d.mean(), "ci95": ci(d)})
    pd.DataFrame(eff).to_csv(OUT / "t3b_efectos_principales.csv", index=False)
    # ---- T4 sensitivity (nulls)
    parts = []
    base = load("ref")
    base = base[base.arm == "C0_e27_control"].assign(arm="REF")
    for s in ("sense", "flight", "wind", "mob", "cycle", "phase"):
        d = load(s)
        d = pd.concat([base, d.assign(arm=s + ":" + d.arm)], ignore_index=True)
        t = summ(d, ["bites", "s_top10", "n_eff", "frac_rank1"], ref="REF", log_cols=["n_eff"])
        parts.append(t[t.arm != "REF"])
    t4 = pd.concat(parts)
    t4.to_csv(OUT / "t4_sensibilidad.csv", index=False)
    # ---- T5 village
    vi = load("village")
    vcols = ["bites", "mean_bites_at_risk", "disp_index", "nb_k", "gini_at_risk", "top1pct_at_risk", "top5pct_at_risk",
             "top20pct_at_risk", "first_disp_index", "first_top20pct_at_risk", "d1_disp_index", "d1_top20pct_at_risk",
             "frac_rank1", "collision_fold"]
    t5 = summ(vi, [c for c in vcols if c in vi])
    t5.to_csv(OUT / "t5_aldea.csv", index=False)
    # ---- T6 density
    de = load("density")
    summ(de, ["bites", "people_bitten", "s_top10", "n_eff", "frac_rank1", "mean_n100_at_start"]).to_csv(
        OUT / "t6_densidad.csv", index=False)
    g2 = load("gen2")
    summ(g2, ["bites", "s_top10", "seeded_s_top10", "seeded_bites", "emerged_bites", "emerged_people", "emerged_s_top10",
              "emerged_gini", "emerged_collision", "emerged_rank1"]).to_csv(OUT / "t7_poza_y_segunda_generacion.csv", index=False)

    # ---- T9 rank of the bitten person by day-of-life block (control arms, home positions)
    import glob
    rk = []
    for arm in ("start0000_ctl", "start0300_ctl", "start1000_ctl"):
        hb = pd.concat([pd.read_parquet(f) for f in glob.glob(str(lib.SCRATCH / "out" / "start" / arm / "seed*" / "hb.parquet"))])
        hb["bloque"] = pd.cut(hb.day, [0, 1, 5, 10, 30], labels=["dia 1", "dias 2-5", "dias 6-10", "dias 11-30"])
        gg = hb.groupby("bloque", observed=True).agg(picaduras=("rank", "size"), rank1=("rank", lambda x: float((x == 1).mean())),
                                                   rank_le3=("rank", lambda x: float((x <= 3).mean())),
                                                   rango_mediano=("rank", "median"), d_mediana_m=("d_start_home", "median"),
                                                   n100=("n100", "mean")).round(3).reset_index()
        gg.insert(0, "arm", arm)
        rk.append(gg)
        # repeated person: consecutive bites of the same female
        h2 = hb.sort_values(["mosquito_uid", "day"])
        nx = h2.groupby("mosquito_uid").human_id.shift(-1)
        mk = nx.notna()
        print(arm, "misma persona en picaduras consecutivas:", round(float((nx[mk] == h2.human_id[mk]).mean()), 3), int(mk.sum()))
    pd.concat(rk).to_csv(OUT / "t9_rango_por_dia.csv", index=False)
    # ---- T10 Accra reference run (read only, main checkout)
    import analysis as an
    bacc = pd.read_parquet("/Users/davidflorezmazuera/Downloads/MalariaSentinel/runs/step5-2b/accra-coastal/accra-coastal-test_abm_seed0042_bites.parquet")
    ha = bacc[bacc.host == "HUMAN"].sort_values(["mosquito_uid", "day"])
    mA = an.concentration(ha.groupby("human_id").size().values)
    nxa = ha.groupby("mosquito_uid").human_id.shift(-1); mka = nxa.notna()
    mA["repite_persona_consecutivas"] = float((nxa[mka] == ha.human_id[mka]).mean())
    mF = an.concentration(ha.groupby("mosquito_uid").head(1).groupby("human_id").size().values)
    pd.DataFrame([{"corrida": "Accra ref (todas las picaduras)", **mA}, {"corrida": "Accra ref (primera picadura por hembra)", **mF}]).to_csv(
        OUT / "t10_accra_referencia.csv", index=False)
    # ---- figures
    # F1: start spread
    fig, ax = plt.subplots(1, 2, figsize=(6.4, 2.4))
    xs = [0, 100, 300, 600, 1000, 2000, 3000]
    for suf, lab, c in (("ctl", "sin movilidad", "#1b6ca8"), ("mob", "con movilidad (2d)", "#d1495b")):
        sub = t2.set_index("arm")
        ax[0].errorbar(xs, [sub.loc[f"start{x:04d}_{suf}", "s_top10"] for x in xs],
                       [sub.loc[f"start{x:04d}_{suf}", "s_top10_ci"] for x in xs], marker="o", ms=3, label=lab, color=c)
        ax[1].errorbar(xs, [sub.loc[f"start{x:04d}_{suf}", "n_eff"] for x in xs],
                       [sub.loc[f"start{x:04d}_{suf}", "n_eff_ci"] for x in xs], marker="o", ms=3, color=c)
    ax[0].set_xscale("symlog", linthresh=50); ax[1].set_xscale("symlog", linthresh=50); ax[1].set_yscale("log")
    ax[0].set_xlabel("radio de dispersión de los puntos de partida (m)"); ax[1].set_xlabel("idem")
    ax[0].set_ylabel("s (10 más picados)"); ax[1].set_ylabel("personas efectivas 1/colisión")
    ax[0].legend(frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "f1_sitio_de_partida.png", dpi=130); plt.close(fig)
    # F2: lorenz village
    fig, ax = plt.subplots(figsize=(3.6, 3.2))
    q = np.linspace(0, 1, 21)
    rows = [json.loads(line) for line in open(RES / "village.jsonl")]
    for arm, c in (("vil_m0001_ctl", "#1b6ca8"), ("vil_m0010_ctl", "#2a9d8f"), ("vil_m0100_ctl", "#e9c46a"), ("vil_m1000_ctl", "#d1495b")):
        L = np.mean([r["lorenz_at_risk"] for r in rows if r.get("arm") == arm and "lorenz_at_risk" in r], axis=0)
        ax.plot(q, L, label={"m0001": "1 hembra por origen", "m0010": "10", "m0100": "100", "m1000": "1000"}[arm[4:9]], color=c)
    ax.plot([0, 1], [0, 1], color="#888", lw=0.7)
    ax.plot([0, 0.8, 1], [0, 0.2, 1], ls="--", color="k", lw=0.8, label="regla 20/80")
    ax.set_xlabel("fracción de personas (de menos a más picadas)"); ax.set_ylabel("fracción acumulada de picaduras")
    ax.legend(frameon=False, title="cohorte por origen", fontsize=7)
    fig.tight_layout(); fig.savefig(OUT / "f2_lorenz_aldea.png", dpi=130); plt.close(fig)
    # F3: forest of sensitivity (delta s_top10 vs C0)
    t = t4[t4.arm.str.contains("sense|flight|wind|mob|cycle|phase")].copy()
    t = t[~t.arm.str.contains("wind_strong|act_")]
    t = t.sort_values("s_top10_d")
    fig, ax = plt.subplots(figsize=(4.2, 0.16 * len(t) + 0.8))
    ax.errorbar(t.s_top10_d, range(len(t)), xerr=t.s_top10_dci, fmt="o", ms=2.5, color="#1b6ca8", lw=0.8)
    ax.axvline(0, color="#888", lw=0.7)
    ax.set_yticks(range(len(t))); ax.set_yticklabels(t.arm, fontsize=5.5)
    ax.set_xlabel("Δ s respecto de E27 control (pareado, IC 95 %)")
    fig.tight_layout(); fig.savefig(OUT / "f3_sensibilidad.png", dpi=130); plt.close(fig)
    print("ok")


if __name__ == "__main__":
    main()
