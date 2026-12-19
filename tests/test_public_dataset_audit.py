"""Regression tests for delimited tables inside the public qPCR archives."""

import zipfile

from scripts.audit_public_qpcr_archives import inspect_csv


def test_tab_file_is_parsed_as_tab_delimited(tmp_path):
    archive = tmp_path / "dataverse.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("nested/amplificationDataRaw.tab", "serial\trun\tcycle\n1\tA\t1\n2\tA\t2\n")

    result = inspect_csv(archive, "nested/amplificationDataRaw.tab", sample_rows=2)

    assert result["delimiter"] == "tab"
    assert result["columns"] == ["serial", "run", "cycle"]
    assert result["sample_rows_read"] == 2


def test_csv_file_remains_comma_delimited(tmp_path):
    archive = tmp_path / "qpcr.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("raw_training.csv", "card,position,truth\n1,A1,0\n2,A2,1\n")

    result = inspect_csv(archive, "raw_training.csv", sample_rows=2)

    assert result["delimiter"] == "comma"
    assert result["columns"] == ["card", "position", "truth"]
    assert result["sample_rows_read"] == 2
