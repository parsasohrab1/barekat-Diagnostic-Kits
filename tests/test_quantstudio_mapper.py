"""Tests for explicit QuantStudio-to-model mapping; all inputs are synthetic."""

import hashlib

import numpy as np
import pytest

from parsel_diagnostics.importers.quantstudio import parse_quantstudio_export
from parsel_diagnostics.ml.qpcr_curve import QPCRCurvePredictor
from parsel_diagnostics.importers.quantstudio_mapper import (
    QuantStudioMappingError,
    map_quantstudio_raw_to_qpcr_model,
)


def _synthetic_export(cycles=range(1, 41), signal="FAM"):
    rows = "".join(f"1\t{cycle}\t{float(cycle * 10)}\n" for cycle in cycles)
    content = (
        "* Instrument Type = QuantStudio 5\n"
        "Raw data\n"
        f"Well\tCycle\t{signal}\n"
        f"{rows}"
    )
    return parse_quantstudio_export(content)


def _map(export, **overrides):
    args = {
        "run_id": "RUN-SYNTHETIC",
        "filter_set": "FAM",
        "dye": "FAM",
        "well_position_map": {1: "A1"},
        "instrument_signal_type": "raw_fluorescence",
        "training_signal_type": "raw_fluorescence",
        "signal_compatibility_confirmed": True,
        "signal_compatibility_reference": "engineering-review-QS5-001",
    }
    args.update(overrides)
    return map_quantstudio_raw_to_qpcr_model(export, **args)


def test_mapper_requires_explicit_signal_compatibility_confirmation():
    with pytest.raises(QuantStudioMappingError, match="independently confirmed"):
        _map(_synthetic_export(), signal_compatibility_confirmed=False)


def test_mapper_rejects_mismatched_instrument_and_training_signal_types():
    with pytest.raises(QuantStudioMappingError, match="does not match"):
        _map(_synthetic_export(), training_signal_type="delta_rn")


def test_mapper_requires_explicit_well_position_mapping():
    with pytest.raises(QuantStudioMappingError, match="position map"):
        _map(_synthetic_export(), well_position_map={})


def test_mapper_creates_exact_40_cycle_model_schema_and_preserves_provenance():
    mapped = _map(_synthetic_export())

    assert len(mapped) == 1
    assert mapped.loc[0, "card"] == "RUN-SYNTHETIC"
    assert mapped.loc[0, "dye"] == "FAM"
    assert mapped.loc[0, "position"] == "A1"
    assert mapped.loc[0, "instrument_model"] == "QuantStudio 5"
    assert mapped.loc[0, "filter_set"] == "FAM"
    assert mapped.loc[0, "source_sha256"] == hashlib.sha256(
        ("* Instrument Type = QuantStudio 5\nRaw data\nWell\tCycle\tFAM\n"
         + "".join(f"1\t{cycle}\t{cycle * 10.0}\n" for cycle in range(1, 41))).encode()
    ).hexdigest()
    assert [column for column in mapped.columns if column.startswith("Cyc")] == [
        f"Cyc{cycle}" for cycle in range(1, 41)
    ]
    assert mapped.loc[0, "Cyc1"] == 10.0
    assert mapped.loc[0, "Cyc40"] == 400.0


def test_mapper_rejects_missing_or_extra_cycles_without_padding_or_truncation():
    export = _synthetic_export(cycles=list(range(1, 40)) + [41])

    with pytest.raises(QuantStudioMappingError, match="exactly cycles 1-40"):
        _map(export)


def test_mapper_rejects_missing_selected_filter_set():
    with pytest.raises(QuantStudioMappingError, match="filter set"):
        _map(_synthetic_export(signal="ROX"))


def test_mapper_rejects_missing_or_non_finite_signal_values():
    export = _synthetic_export()
    export.raw_data.loc[0, "FAM"] = np.nan

    with pytest.raises(QuantStudioMappingError, match="non-finite"):
        _map(export)


def test_mapper_rejects_missing_well_positions():
    export = parse_quantstudio_export(
        "* Instrument Type = QuantStudio 5\n"
        "Raw data\n"
        "Well\tCycle\tFAM\n"
        + "".join(f"2\t{cycle}\t{cycle * 10}\n" for cycle in range(1, 41))
    )

    with pytest.raises(QuantStudioMappingError, match="missing from the explicit"):
        _map(export)


def test_mapper_requires_a_signal_compatibility_review_reference():
    with pytest.raises(QuantStudioMappingError, match="review reference"):
        _map(_synthetic_export(), signal_compatibility_reference="")


def test_mapper_rejects_export_without_quantstudio_5_instrument_identity():
    export = parse_quantstudio_export(
        "* Instrument Type = QuantStudio 3\n"
        "Raw data\n"
        "Well\tCycle\tFAM\n"
        + "".join(f"1\t{cycle}\t{cycle * 10}\n" for cycle in range(1, 41))
    )

    with pytest.raises(QuantStudioMappingError, match="does not identify"):
        _map(export)


def test_mapper_output_uses_same_normalization_as_qpcr_training_and_inference():
    export = _synthetic_export(cycles=list(range(40, 0, -1)))
    mapped = _map(export)

    normalized = QPCRCurvePredictor._prepare_curves(mapped)

    expected = np.arange(1, 400, 10, dtype=np.float32).reshape(1, 40)
    np.testing.assert_allclose(normalized, expected)


def test_mapper_does_not_reorder_metadata_when_raw_cycles_are_unsorted():
    export = _synthetic_export(cycles=[7, *[cycle for cycle in range(1, 41) if cycle != 7]])
    mapped = _map(export)

    assert mapped.loc[0, "Cyc1"] == 10.0
    assert mapped.loc[0, "Cyc7"] == 70.0
    assert mapped.loc[0, "Cyc40"] == 400.0


def _synthetic_export_with_rox():
    rows = "".join(
        f"1\t{cycle}\t{100 + 4 * cycle}\t{50 + cycle}\n"
        for cycle in range(1, 41)
    )
    content = (
        "* Instrument Type = QuantStudio 5\n"
        "Raw data\n"
        "Well\tCycle\tFAM\tROX\n"
        f"{rows}"
    )
    return parse_quantstudio_export(content)


def test_mapper_divides_reporter_by_explicit_passive_reference():
    mapped = _map(
        _synthetic_export_with_rox(),
        passive_reference_filter_set="ROX",
        source_signal_type="raw_fluorescence",
        instrument_signal_type="passive_reference_normalized_fluorescence",
        training_signal_type="passive_reference_normalized_fluorescence",
    )

    assert mapped.loc[0, "signal_preprocessing"] == "reporter_divided_by_passive_reference"
    assert mapped.loc[0, "source_signal_type"] == "raw_fluorescence"
    assert mapped.loc[0, "passive_reference_filter_set"] == "ROX"
    assert mapped.loc[0, "Cyc1"] == pytest.approx(104 / 51)
    assert mapped.loc[0, "Cyc40"] == pytest.approx(260 / 90)


def test_mapper_rejects_non_positive_passive_reference_values():
    export = _synthetic_export_with_rox()
    export.raw_data.loc[0, "ROX"] = 0

    with pytest.raises(QuantStudioMappingError, match="non-positive passive-reference"):
        _map(
            export,
            passive_reference_filter_set="ROX",
            source_signal_type="raw_fluorescence",
            instrument_signal_type="passive_reference_normalized_fluorescence",
            training_signal_type="passive_reference_normalized_fluorescence",
        )


def test_mapper_rejects_missing_explicit_passive_reference_filter_set():
    with pytest.raises(QuantStudioMappingError, match="required columns are missing"):
        _map(
            _synthetic_export(),
            passive_reference_filter_set="ROX",
            source_signal_type="raw_fluorescence",
            instrument_signal_type="passive_reference_normalized_fluorescence",
            training_signal_type="passive_reference_normalized_fluorescence",
        )
