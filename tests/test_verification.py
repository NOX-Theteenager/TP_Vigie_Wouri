"""Tests Mission 5 : extraction de prix OCR, détection de doublons et évaluation reference.csv."""

from pathlib import Path
from vigie.verification import (
    distance_hamming_hex,
    evaluer_reference,
    extraire_prix_ocr,
)


def test_extraire_prix_ocr_formats_courants():
    assert extraire_prix_ocr("Livre algorithmique\nPrix : 15 000 FCFA") == 15000.0
    assert extraire_prix_ocr("Pack complet 125.000 XAF disponible") == 125000.0
    assert extraire_prix_ocr("Aucun prix lisible ici") is None


def test_distance_hamming_hex():
    assert distance_hamming_hex("ffff", "ffff") == 0
    assert distance_hamming_hex("ffff", "fffe") == 1


def test_evaluer_reference_csv(tmp_path: Path):
    csv_file = tmp_path / "reference.csv"
    rows = ["annonce_id,prix_saisi,prix_reel,prix_ocr,anomalie_reelle,anomalie_predite,commentaire"]
    for i in range(1, 32):
        anomalie = 1 if i % 10 == 0 else 0
        prix = 50000 if anomalie else 10000
        rows.append(f"A{i:04d},10000,{prix},{prix},{anomalie},{anomalie},ligne test")
    csv_file.write_text("\n".join(rows) + "\n", encoding="utf-8")

    res = evaluer_reference(csv_file)
    assert res["present"] is True
    assert res["nb_lignes"] == 31
    assert res["atteint_minimum_30"] is True
    assert res["taux_lecture_ocr"] == 1.0
    assert res["precision_anomalies"] == 1.0
    assert res["rappel_anomalies"] == 1.0
