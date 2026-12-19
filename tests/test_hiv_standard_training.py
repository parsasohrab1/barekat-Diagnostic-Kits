"""Tests for the research-only HIV standard-dilution training workflow."""

import zipfile

import pandas as pd

from scripts.train_hiv_standard_model import load_standard_rows, train_and_evaluate


def test_loader_filters_to_reference_standards_and_training_is_grouped(tmp_path):
    archive_path = tmp_path / "dataverse.zip"
    rows = []
    for run in range(1, 9):
        for sample in range(6):
            rows.append({
                "serial": f"{run}-{sample}",
                "run": run,
                "type": "std",
                "conc_given": 100 + run * 20 + sample * 5,
                "cq_HIV": 20 + run + sample * 0.2,
                "mr_HIV": 0.8 + run * 0.01 + sample * 0.001,
                "fcna_HIV": 0.1 + run * 0.01 + sample * 0.002,
                "cq_IC": 25 + run * 0.5 + sample * 0.1,
                "mr_IC": 0.7 + run * 0.01 + sample * 0.001,
                "fcna_IC": 0.2 + run * 0.01 + sample * 0.002,
            })
    rows.append({
        "serial": "unknown-1", "run": 99, "type": "ukn", "conc_given": None,
        "cq_HIV": 30, "mr_HIV": 0.5, "fcna_HIV": 0.2,
        "cq_IC": 25, "mr_IC": 0.7, "fcna_IC": 0.2,
    })
    source = pd.DataFrame(rows).to_csv(sep="\t", index=False).encode("utf-8")
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("viralLoads.csv", source)

    frame, hashes = load_standard_rows(archive_path)
    _, metrics, predictions = train_and_evaluate(frame)

    assert len(frame) == 48
    assert "archive_sha256" in hashes
    assert metrics["n_total"] == 48
    assert metrics["run_overlap"] == 0
    assert metrics["n_train_runs"] + metrics["n_test_runs"] == 8
    assert len(predictions) == metrics["n_test"]
