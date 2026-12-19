"""Regression tests for RDML imports preserving unknown QC measurements."""

from parsel_diagnostics.importers.qpcr_rdml import parse_qpcr_rdml


def test_rdml_ct_only_reaction_does_not_invent_qc_metrics():
  content = b"""<?xml version="1.0"?>
  <rdml version="1.0">
    <samples><sample id="S-RDML-001"><type>unkn</type></sample></samples>
    <runs><run id="RUN-1">
      <react id="A01">
        <sample id="S-RDML-001" />
        <data><tar id="TARGET-1"><cq>25.4</cq></tar></data>
      </react>
    </run></runs>
  </rdml>"""

  well = parse_qpcr_rdml(content)[0]

  assert well.sample.ct_value == 25.4
  assert well.sample.curve_data is None
  assert well.sample.quality_score is None
  assert well.sample.signal_to_noise is None
  assert well.sample.amplification_efficiency is None


def test_rdml_curve_only_reaction_does_not_invent_ct_or_qc_metrics():
  content = b"""<?xml version="1.0"?>
  <rdml version="1.0">
    <samples><sample id="S-RDML-002"><type>unkn</type></sample></samples>
    <runs><run id="RUN-2">
      <react id="B02">
        <sample id="S-RDML-002" />
        <data><tar id="TARGET-1">
          <adp><mdp>
            <datapoint><cyc>1</cyc><fluor>0.10</fluor></datapoint>
            <datapoint><cyc>2</cyc><fluor>0.15</fluor></datapoint>
            <datapoint><cyc>3</cyc><fluor>0.35</fluor></datapoint>
          </mdp></adp>
        </tar></data>
      </react>
    </run></runs>
  </rdml>"""

  well = parse_qpcr_rdml(content)[0]

  assert well.sample.ct_value is None
  assert well.sample.curve_data == [0.10, 0.15, 0.35]
  assert well.sample.quality_score is None
  assert well.sample.signal_to_noise is None
  assert well.sample.amplification_efficiency is None


def test_rdml_sample_only_fallback_does_not_invent_measurements():
  content = b"""<?xml version="1.0"?>
  <rdml version="1.0">
    <samples>
      <sample id="S-RDML-003">
        <type>unkn</type>
        <description>Sample metadata only; no reaction measurements</description>
      </sample>
    </samples>
  </rdml>"""

  well = parse_qpcr_rdml(content)[0]

  assert well.sample.ct_value is None
  assert well.sample.curve_data is None
  assert well.sample.quality_score is None
  assert well.sample.signal_to_noise is None
  assert well.sample.amplification_efficiency is None


def test_rdml_incomplete_datapoint_is_not_zero_filled():
  content = b"""<?xml version="1.0"?>
  <rdml version="1.0">
    <samples><sample id="S-RDML-004"><type>unkn</type></sample></samples>
    <runs><run id="RUN-4">
      <react id="D04">
        <sample id="S-RDML-004" />
        <data><tar id="TARGET-1"><adp><mdp>
          <datapoint><cyc>1</cyc><fluor>0.10</fluor></datapoint>
          <datapoint><cyc>2</cyc></datapoint>
          <datapoint><cyc>3</cyc><fluor>0.30</fluor></datapoint>
        </mdp></adp></tar></data>
      </react>
    </run></runs>
  </rdml>"""

  well = parse_qpcr_rdml(content)[0]

  assert well.sample.curve_data is None
  assert well.sample.ct_value is None
  assert well.sample.quality_score is None
  assert well.sample.signal_to_noise is None
  assert well.sample.amplification_efficiency is None


def test_rdml_duplicate_cycle_numbers_do_not_produce_a_curve():
  content = b"""<?xml version="1.0"?>
  <rdml version="1.0">
    <samples><sample id="S-RDML-005"><type>unkn</type></sample></samples>
    <runs><run id="RUN-5">
      <react id="E05">
        <sample id="S-RDML-005" />
        <data><tar id="TARGET-1"><adp><mdp>
          <datapoint><cyc>1</cyc><fluor>0.10</fluor></datapoint>
          <datapoint><cyc>1</cyc><fluor>0.20</fluor></datapoint>
        </mdp></adp></tar></data>
      </react>
    </run></runs>
  </rdml>"""

  well = parse_qpcr_rdml(content)[0]

  assert well.sample.curve_data is None
