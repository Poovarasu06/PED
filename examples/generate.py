"""Create a synthetic workbook and a separate synthetic portal XML."""
from pathlib import Path
import argparse

from openpyxl import Workbook

from ped.excel import EXPORT_FIELD, SOURCE_FIELDS, Reading
from ped.xmlio import Format


def create(folder):
    folder.mkdir(parents=True, exist_ok=True)
    excel = folder / "synthetic-billing.xlsx"
    xml = folder / "synthetic-readings.xml"
    book = Workbook()
    sheet = book.active
    sheet.title = "Synthetic"
    sheet.append((*SOURCE_FIELDS, EXPORT_FIELD, "Demo note"))
    for number in range(1, 6):
        sheet.append(("2030-11-29", f"Demo meter {number}", f"00-{number:03}", number * 10.4, 1.5,
                      "Synthetic information"))
    summary = book.create_sheet("Notes")
    summary.append(("Generated test data only",))
    schema = Path(__file__).with_name("SmartMeterReadings.xsd")
    payload = Format(schema).generate(
        [Reading(f"00{number:03}", 11, 2030, number * 10, 2) for number in range(1, 6)],
        include_count=True)
    if excel.exists() or xml.exists():
        raise SystemExit("Example files already exist. Choose a different folder.")
    with excel.open("xb") as handle:
        book.save(handle)
    with xml.open("xb") as handle:
        handle.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    create(parser.parse_args().directory)
