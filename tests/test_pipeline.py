"""Tests Mission 6 : tolérance aux pannes, idempotence quotidienne et rapport."""

from pathlib import Path
from vigie.pipeline import executer_pipeline


def test_tolerance_pannes_et_idempotence_jour(tmp_path: Path):
    db = tmp_path / "test_vigie.sqlite3"
    rapports = tmp_path / "rapports"

    def etape_ok() -> dict:
        return {"ok": True}

    def etape_ko() -> dict:
        raise RuntimeError("panne simulée d'étape")

    r1 = executer_pipeline(
        db,
        rapports,
        etapes=[("etape_ok", etape_ok), ("etape_ko", etape_ko)],
    )
    assert r1["nb_erreurs"] == 1
    assert "etape_ok" in r1["etapes"]
    assert Path(r1["rapport_md"]).exists()
    assert Path(r1["rapport_html"]).exists()
    assert "panne simulée d'étape" in Path(r1["rapport_md"]).read_text(encoding="utf-8")

    # Une passe avec erreurs n'est pas marquée 'ok' : relancer réessaie proprement
    r2 = executer_pipeline(
        db,
        rapports,
        etapes=[("etape_ok", etape_ok)],
    )
    assert r2["statut"] == "ok"
    assert r2["nb_erreurs"] == 0

    # Une fois 'ok' le même jour, la relance sans --forcer est idempotente (ne crée pas de nouvelle passe)
    r3 = executer_pipeline(
        db,
        rapports,
        etapes=[("etape_ok", etape_ok)],
    )
    assert r3["statut"] == "deja_execute_aujourdhui"
    assert r3["passe_id"] == r2["passe_id"]
