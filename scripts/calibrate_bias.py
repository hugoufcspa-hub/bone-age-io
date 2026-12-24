"""Analisa viés sistemático da IA nos casos validados localmente (data/benchmark.db)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import compute_benchmark_stats, list_validations


def main() -> None:
    stats = compute_benchmark_stats()
    n = stats["n_compared"]
    print(f"Casos comparados (IA vs. Manual): {n} (sendo {stats['n_blinded']} em modo cego)")
    if n == 0:
        print("Nenhum caso comparado ainda. Registre leituras manuais na interface primeiro.")
        return

    print(f"MAE global         : {stats['mae_months']:.2f} meses")
    print(f"RMSE               : {stats['rmse_months']:.2f} meses")
    print(f"Viés (IA - Manual) : {stats['bias_months']:+.2f} meses")
    print(f"Limites Bland-Alt. : {stats['loa_lower_months']:+.2f} a {stats['loa_upper_months']:+.2f} meses")
    if stats["pearson_r"] is not None:
        print(f"Pearson r          : {stats['pearson_r']:.4f}")
    if stats["clinical_concordance_pct"] is not None:
        print(f"Concordância ±2 DP : {stats['clinical_concordance_pct']:.1f}% (n={stats['clinical_concordance_n']})")

    if n >= 20:
        rows = [r for r in list_validations(limit=10000) if r["manual_bone_age_months"] is not None]
        x = np.array([r["ai_bone_age_months"] for r in rows], dtype=np.float64)
        y = np.array([r["manual_bone_age_months"] for r in rows], dtype=np.float64)
        slope, intercept = np.polyfit(x, y, 1)
        pred_cal = slope * x + intercept
        mae_cal = float(np.mean(np.abs(pred_cal - y)))
        print("\nSimulação de recalibração linear local (y_manual ≈ a * x_IA + b):")
        print(f"  Equação: manual ≈ {slope:.4f} * IA + ({intercept:+.2f} meses)")
        print(f"  MAE antes: {stats['mae_months']:.2f}m -> após calibração (in-sample): {mae_cal:.2f}m")
        print("  (Valide sempre com divisão treino/teste ou validação cruzada antes de aplicar ajuste.)")
    else:
        print("\nAcumule pelo menos 20–30 casos comparados para avaliar calibração local.")


if __name__ == "__main__":
    main()
