"""Read source workbooks as data and apply the reviewed VBA transformation."""
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import re

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ERROR_CODES
from openpyxl.utils import get_column_letter
import xlrd

from .files import BillingError, check_size, inspect_excel_archive

SOURCE_FIELDS = ("Date", "MP Name", "Reference Code", "Active Import(kWh)")
EXPORT_FIELD = "Active Export(kWh)"
PROCESSED_FIELDS = ("ConsumerNo", "MeterReadingMonth", "MeterReadingYear",
                    "ActiveImport", "ActiveExport")
MAX_ROWS = 250_000
MAX_COLUMNS = 256


@dataclass(frozen=True, slots=True)
class Reading:
    consumer: str
    month: int
    year: int
    imported: int
    exported: int

    def values(self):
        return self.consumer, self.month, self.year, self.imported, self.exported


@dataclass(frozen=True, slots=True)
class SourceRow:
    consumer: str
    sheet: str
    row: int
    fields: dict


@dataclass
class Processed:
    readings: list[Reading]
    originals: dict[str, list[SourceRow]]
    filtered: int
    defaulted_export: int


@dataclass(frozen=True, slots=True)
class Cell:
    value: object = None
    number_format: str = ""
    data_type: str = "n"


def xlsx_rows(sheet):
    sheet.reset_dimensions()  # Do not trust declared worksheet dimensions.
    for row in sheet.iter_rows():
        if len(row) > MAX_COLUMNS:
            raise BillingError("A worksheet exceeds the supported column limit.")
        yield row


def xls_rows(book, sheet):
    if sheet.ncols > MAX_COLUMNS or sheet.nrows > MAX_ROWS + 1:
        raise BillingError("A worksheet exceeds the supported row or column limit.")
    for row in sheet.get_rows():
        converted = []
        for cell in row:
            value = cell.value
            if cell.ctype in {xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK}:
                value = None
            elif cell.ctype == xlrd.XL_CELL_DATE:
                value = xlrd.xldate_as_datetime(value, book.datemode)
            fmt = ""
            if cell.xf_index is not None:
                fmt = book.format_map[book.xf_list[cell.xf_index].format_key].format_str
            converted.append(Cell(value, fmt, "e" if cell.ctype == xlrd.XL_CELL_ERROR else "n"))
        yield tuple(converted)


@contextmanager
def workbook_rows(path: Path):
    check_size(path)
    suffix = path.suffix.lower()
    if suffix == ".xls":
        book = xlrd.open_workbook(str(path), on_demand=True, formatting_info=True)
        try:
            yield ((name, xls_rows(book, book.sheet_by_name(name))) for name in book.sheet_names())
        finally:
            book.release_resources()
    elif suffix in {".xlsx", ".xlsm"}:
        inspect_excel_archive(path)
        book = openpyxl.load_workbook(path, read_only=True, keep_vba=False, keep_links=False)
        try:
            yield ((sheet.title, xlsx_rows(sheet)) for sheet in book.worksheets)
        finally:
            book.close()
    else:
        raise BillingError("Choose an .xls, .xlsx or .xlsm workbook.")


def values(row):
    result = [c.value for c in row]
    while result and result[-1] is None:
        result.pop()
    return tuple(result)


def source_rows(path: Path):
    try:
        with workbook_rows(path) as sheets:
            total = 0
            found = False
            for sheet, rows in sheets:
                headers = None
                for index, row in enumerate(rows, 1):
                    total += 1
                    if total > MAX_ROWS:
                        raise BillingError("The workbook exceeds the supported 250,000-row limit.")
                    raw = values(row)
                    if not raw:
                        continue
                    if raw[:4] == SOURCE_FIELDS:
                        headers = raw
                        found = True
                        continue
                    if headers is not None:
                        yield sheet, index, headers, row
            if not found:
                raise BillingError("No worksheet contains the four billing headers shown in the sample.")
    except BillingError:
        raise
    except Exception as exc:
        raise BillingError("The workbook could not be read. Check that it is a valid, unencrypted Excel file.") from exc


def cell_at(row, index):
    return row[index] if index < len(row) else Cell()


def invalid(cell):
    return cell.data_type in {"f", "e"}


def consumer_id(cell):
    value = cell.value
    if invalid(cell) or isinstance(value, bool):
        raise BillingError("The consumer ID must be text or a whole number.")
    if isinstance(value, (int, float)) and 0 <= value < 10**15 and value == int(value):
        value = str(int(value))
        if re.fullmatch(r"0+", cell.number_format or ""):
            value = value.zfill(len(cell.number_format))
    if not isinstance(value, str):
        raise BillingError("A consumer ID is missing or cannot be read without losing precision.")
    normalized = value.replace("-", "")
    if not normalized or any(char.isspace() for char in normalized) or "," in normalized:
        raise BillingError("A consumer ID is blank or contains an ID separator.")
    return normalized


def rounded(cell):
    if invalid(cell) or isinstance(cell.value, bool):
        raise BillingError("A reading contains a spreadsheet formula or error.")
    try:
        amount = Decimal(str(cell.value))
        if not amount.is_finite() or amount.adjusted() > 19:
            raise InvalidOperation
        integer = int(amount.to_integral_value(rounding=ROUND_HALF_UP))
        if not -(2**63) <= integer < 2**63:
            raise InvalidOperation
        return integer
    except (InvalidOperation, ValueError) as exc:
        raise BillingError("A reading is missing, nonnumeric or outside the XML integer range.") from exc


def original_fields(headers, row):
    fields = {}
    for index, cell in enumerate(row):
        header = headers[index] if index < len(headers) else None
        label = str(header) if header is not None else get_column_letter(index + 1)
        if label in fields:
            label = f"{label} [{get_column_letter(index + 1)}]"
            while label in fields:
                label += "_"
        value = cell.value
        if index == 2 and isinstance(value, (int, float)) and not invalid(cell):
            value = consumer_id(cell)
        fields[label] = value
    return fields


def original_index(path):
    result = {}
    for sheet, line, headers, row in source_rows(path):
        try:
            key = consumer_id(cell_at(row, 2))
        except BillingError as exc:
            raise BillingError(f"Source row {line}: {exc}") from exc
        result.setdefault(key, []).append(SourceRow(key, sheet, line, original_fields(headers, row)))
    return result


def process(path: Path, month: int, year: int, *, allow_zero_export: bool = False):
    if not 1 <= month <= 12 or not 1 <= year <= 9999:
        raise BillingError("Enter a valid billing month and year.")
    result = Processed([], {}, 0, 0)
    for sheet, line, headers, row in source_rows(path):
        try:
            key = consumer_id(cell_at(row, 2))
            result.originals.setdefault(key, []).append(
                SourceRow(key, sheet, line, original_fields(headers, row)))
            imported = cell_at(row, 3)
            import_value = 0 if imported.value is None and not invalid(imported) else rounded(imported)
            if import_value == 0:
                result.filtered += 1
                continue
            if headers.count(EXPORT_FIELD) > 1:
                raise BillingError("The source contains multiple Active Export columns.")
            exported = cell_at(row, headers.index(EXPORT_FIELD)) if EXPORT_FIELD in headers else Cell()
            if EXPORT_FIELD not in headers and allow_zero_export:
                export_value = 0
                result.defaulted_export += 1
            else:
                export_value = rounded(exported)
            result.readings.append(Reading(key, month, year, import_value, export_value))
        except BillingError as exc:
            raise BillingError(f"Source row {line}: {exc}") from exc
    if not result.readings:
        raise BillingError("No readings remain after the Active Import filter.")
    return result


def write_workbook(path: Path, title: str, headers, rows):
    book = openpyxl.Workbook(write_only=True)
    append_sheet(book, title, headers, rows)
    book.save(path)


def append_sheet(book, title, headers, rows):
    sheet = book.create_sheet(title)
    sheet.freeze_panes = "A2"
    sheet.append([text_cell(sheet, header) for header in headers])
    for row in rows:
        sheet.append([text_cell(sheet, value) for value in row])


def text_cell(sheet, value):
    if isinstance(value, str) and (value.startswith("=") or value in ERROR_CODES):
        cell = WriteOnlyCell(sheet, value=value)
        cell.data_type = "s"
        return cell
    return value
