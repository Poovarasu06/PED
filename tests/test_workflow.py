import hashlib
from pathlib import Path

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook

from examples.generate import create
from ped.excel import EXPORT_FIELD, SOURCE_FIELDS, Reading, process
from ped.files import BillingError, save_as
from ped.store import Workspace
from ped.xmlio import Format, exclude, review

SCHEMA = Path(__file__).resolve().parents[1] / "examples" / "SmartMeterReadings.xsd"


@pytest.fixture
def demo(tmp_path):
    create(tmp_path)
    return tmp_path / "synthetic-billing.xlsx", tmp_path / "synthetic-readings.xml"


def checksum(path):
    return hashlib.sha256(path.read_bytes()).digest()


def test_full_batch_workflow(demo, tmp_path):
    source, _ = demo
    original_bytes = checksum(source)
    store = Workspace(tmp_path / "state")
    batch = store.import_excel(source, 11, 2030)
    store.generate(batch, SCHEMA)
    version, preview = store.preview(batch, "00001, 00001\t00002\n777 1")
    assert preview.matched == ("00001", "00002")
    assert preview.unmatched == ("777", "1")
    assert preview.duplicates == ("00001",)
    assert preview.entered == 5
    with pytest.raises(BillingError, match="confirm"):
        store.apply(batch, version, preview)
    assert store.apply(batch, version, preview, approved=True) == 1
    with pytest.raises(BillingError, match="newer"):
        store.apply(batch, version, preview, approved=True)
    version, preview = store.preview(batch, "00001 00003")
    assert preview.unmatched == ("00001",)
    store.apply(batch, version, preview, approved=True)
    assert store.metrics(batch)["remaining"] == 2
    assert store.metrics(batch)["removed_total"] == 3

    store = Workspace(tmp_path / "state")
    custom = tmp_path / "Portal Ready.xml"
    store.download(batch, "Regenerated XML", 2, custom)
    with pytest.raises(BillingError, match="already exists"):
        store.download(batch, "Regenerated XML", 2, custom)
    fmt = Format(SCHEMA)
    _, tree = fmt.load(custom)
    assert [key for key, _ in fmt.records(tree)] == ["00004", "00005"]
    assert sum(a["kind"] == "Regenerated XML" for a in store.artifacts(batch)) == 2
    removed = store.removals(batch)
    store.reason(batch, removed[0]["id"], "Staff-entered reason")
    report = tmp_path / "removed report.xlsx"
    store.report(batch, "Removed customer report", report)
    book = load_workbook(report, read_only=True)
    try:
        headings, *rows = book.active.values
        details = [dict(zip(headings, row)) for row in rows]
        assert [row["Customer ID"] for row in details] == ["00001", "00002", "00003"]
        assert details[0]["Manual error reason"] == "Staff-entered reason"
        assert details[1]["Manual error reason"] is None
        source_headings, *source_rows = book["Original billing rows"].values
        first_source = dict(zip(source_headings, source_rows[0]))
        assert first_source["Source · Reference Code"] == "00-001"
        assert first_source["Source · Demo note"] == "Synthetic information"
    finally:
        book.close()
    summary = tmp_path / "history.xlsx"
    store.report(batch, "Processing summary", summary)
    assert summary.is_file()
    assert checksum(source) == original_bytes


def test_large_batch_preserves_namespace_encoding_records_and_attributes(tmp_path):
    namespace = "urn:ped:synthetic"
    schema = tmp_path / "namespaced.xsd"
    schema.write_bytes(SCHEMA.read_bytes().replace(
        b'elementFormDefault="qualified"', b'targetNamespace="urn:ped:synthetic" elementFormDefault="qualified"'))
    fmt = Format(schema)
    rows = [Reading(f"{i:06}", 11, 2030, i + 1, 0) for i in range(25_000)]
    root = etree.fromstring(fmt.generate(rows, reference="SYNTHETIC", include_count=True))
    active = tmp_path / "source.xml"
    active.write_bytes(etree.tostring(root, encoding="UTF-16", xml_declaration=True))
    removed = [row.consumer for row in rows[:20]]
    selection = review(fmt, active, "\n".join(removed))
    assert selection.total == 25_000 and selection.remaining == 24_980
    payload = exclude(fmt, active, selection, recount=True)
    tree = etree.fromstring(payload)
    fmt.validate(tree.getroottree())
    assert tree.nsmap == {None: namespace}
    assert tree.attrib == {"REFERENCE": "SYNTHETIC", "COUNT": "24980"}
    assert tree.getroottree().docinfo.encoding == "UTF-16"
    assert [node[0].text for node in tree] == [row.consumer for row in rows[20:]]
    assert all(a.tag == b.tag and list(a.itertext()) == list(b.itertext())
               for a, b in zip(root[20:], tree, strict=True))


def test_ambiguous_ids_and_count_confirmation(tmp_path):
    source = tmp_path / "source.xml"
    fmt = Format(SCHEMA)
    source.write_bytes(fmt.generate([Reading(key, 11, 2030, 1, 0) for key in ("0001", "0001", "0002")],
                                    include_count=True))
    preview = review(fmt, source, "0001 0002")
    assert preview.ambiguous == ("0001",)
    assert preview.matched == ("0002",)
    with pytest.raises(BillingError, match="COUNT"):
        exclude(fmt, source, preview)
    assert [n[0].text for n in etree.fromstring(exclude(fmt, source, preview, recount=True))] == ["0001", "0001"]
    source.write_bytes(fmt.generate([Reading("0002", 11, 2030, 1, 0)]))
    with pytest.raises(BillingError, match="changed"):
        exclude(fmt, source, preview, recount=True)
    with pytest.raises(BillingError, match="no readings"):
        exclude(fmt, source, review(fmt, source, "0002"))


def test_invalid_and_corrupted_inputs(tmp_path):
    store = Workspace(tmp_path / "state")
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a ZIP")
    with pytest.raises(BillingError, match="could not be read"):
        store.import_excel(bad, 11, 2030)
    fmt = Format(SCHEMA)
    xml = tmp_path / "bad.xml"
    for contents in (b"<incomplete", b"<!DOCTYPE SMART_METER_READINGS><SMART_METER_READINGS/>",
                     b"<SMART_METER_READINGS><SMART_METER_READING/></SMART_METER_READINGS>"):
        xml.write_bytes(contents)
        with pytest.raises(BillingError):
            store.import_xml(xml, SCHEMA)
    assert store.batches() == []
    schema = tmp_path / "external.xsd"
    schema.write_text('<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:include schemaLocation="other.xsd"/></xs:schema>')
    with pytest.raises(BillingError, match="standalone"):
        Format(schema)
    with pytest.raises(BillingError, match="extension"):
        save_as(bad, tmp_path / "wrong.xml")
    assert fmt.root_name() == "SMART_METER_READINGS"


def test_rounding_filter_missing_export_and_excel_text(tmp_path):
    path = tmp_path / "input.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(SOURCE_FIELDS)
    sheet.append(["2030-11-01", "=1+1", 123, 1.5])
    sheet["C2"].number_format = "000000"
    sheet.append(["2030-11-01", "Synthetic", "00-245", 0.49])
    sheet.append(SOURCE_FIELDS)
    sheet.append(["2030-11-01", "Synthetic", "00-246", None])
    book.save(path)
    with pytest.raises(BillingError, match="missing"):
        process(path, 11, 2030)
    data = process(path, 11, 2030, allow_zero_export=True)
    assert data.readings == [Reading("000123", 11, 2030, 2, 0)]
    assert data.filtered == 2 and data.defaulted_export == 1
    store = Workspace(tmp_path / "store")
    batch = store.import_excel(path, 11, 2030, allow_zero_export=True)
    store.generate(batch, SCHEMA)
    version, selection = store.preview(batch, "000123")
    assert selection.remaining == 0


def test_direct_xml_with_optional_source_and_safe_report(demo, tmp_path):
    source, xml = demo
    book = load_workbook(source)
    book.active["F2"] = "=1+1"
    book.active.append(SOURCE_FIELDS + (EXPORT_FIELD, "Demo note"))
    book.active.append(("Synthetic date", "Duplicate source", "00-001", 20, 1, "Second source row"))
    book.save(source)
    store = Workspace(tmp_path / "state")
    batch = store.import_xml(xml, SCHEMA, excel=source)
    version, selection = store.preview(batch, "00001")
    store.apply(batch, version, selection, approved=True, recount=True)
    report = tmp_path / "details.xlsx"
    store.report(batch, "Removed customer report", report)
    book = load_workbook(report, read_only=True)
    try:
        assert len(list(book["Removed XML records"].values)) == 2
        headers, *records = book["Original billing rows"].iter_rows()
        col = [x.value for x in headers].index("Source · Demo note")
        assert len(records) == 2
        assert records[0][col].value == "=1+1"
        assert records[0][col].data_type == "s"
    finally:
        book.close()


def test_legacy_xls_preserves_formatted_id(tmp_path):
    import xlwt

    path = tmp_path / "legacy.xls"
    book = xlwt.Workbook()
    sheet = book.add_sheet("Synthetic legacy")
    for index, header in enumerate(SOURCE_FIELDS + (EXPORT_FIELD,)):
        sheet.write(0, index, header)
    sheet.write(1, 0, "2030-11-01")
    sheet.write(1, 1, "Synthetic")
    sheet.write(1, 2, 123, xlwt.easyxf(num_format_str="000000"))
    sheet.write(1, 3, 10.5)
    sheet.write(1, 4, -1.5)
    book.save(str(path))
    assert process(path, 11, 2030).readings == [Reading("000123", 11, 2030, 11, -2)]


def test_direct_xml_report_without_original_does_not_invent_fields(demo, tmp_path):
    _, xml = demo
    store = Workspace(tmp_path / "state")
    batch = store.import_xml(xml, SCHEMA)
    version, selection = store.preview(batch, "00001")
    store.apply(batch, version, selection, approved=True, recount=True)
    report = tmp_path / "details.xlsx"
    store.report(batch, "Removed customer report", report)
    book = load_workbook(report, read_only=True)
    try:
        headers, row = book.active.values
        detail = dict(zip(headers, row))
        assert detail["Customer ID"] == "00001"
        assert detail["Source match"] == "Source details unavailable"
        assert detail["Manual error reason"] is None
        assert detail["XML · ActiveImport"] == "10"
    finally:
        book.close()


def test_approved_repeated_consumer_removes_all_matches_and_exports_each_reading(tmp_path):
    xml = tmp_path / "import.xml"
    fmt = Format(SCHEMA)
    xml.write_bytes(fmt.generate([Reading(key, 11, 2030, n, 0)
                                  for n, key in enumerate(("0001", "0002", "0001", "0003"), 1)],
                                 include_count=True))
    store = Workspace(tmp_path / "state")
    batch = store.import_xml(xml, SCHEMA)
    version, default = store.preview(batch, "0001,0001")
    assert default.ambiguous == ("0001",)
    assert not default.matched
    _, confirmed = store.preview(batch, "0001,0001 0009", include_multiple=True)
    assert confirmed.match_counts == (("0001", 2),)
    assert confirmed.unmatched == ("0009",)
    assert confirmed.remaining == 2
    with pytest.raises(BillingError, match="confirm"):
        store.apply(batch, version, confirmed, recount=True)
    store.apply(batch, version, confirmed, recount=True, approved=True)
    result = tmp_path / "remaining.xml"
    store.download(batch, "Regenerated XML", 1, result)
    _, tree = fmt.load(result)
    assert [key for key, _ in fmt.records(tree)] == ["0002", "0003"]
    assert tree.getroot().get("COUNT") == "2"
    report = tmp_path / "separate-removed.xlsx"
    store.report(batch, "Removed customer report", report)
    book = load_workbook(report, read_only=True)
    try:
        headers, *records = book["Removed XML records"].values
        details = [dict(zip(headers, row)) for row in records]
        assert [row["Customer ID"] for row in details] == ["0001", "0001"]
        assert [row["Position in prior XML"] for row in details] == [1, 3]
        assert [row["XML · ActiveImport"] for row in details] == ["1", "3"]
    finally:
        book.close()
