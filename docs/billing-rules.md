# Billing mapping

The supplied workbook was inspected as a ZIP package and its VBA source was read without running the macros. The repository contains the supplied XSD declarations and a synthetic workbook generator.

## Workbook processing

- The supplied billing tabs start with `Date`, `MP Name`, `Reference Code`, and `Active Import(kWh)` in that order. The app combines matching sheets and skips blank rows and repeated copies of that header. Other sheets are ignored.
- `Reference Code` maps to `ConsumerNo`. The VBA removes hyphens and the app keeps the result as a string. Numeric IDs are supported up to 15 digits, including leading zeros supplied by an all-zero Excel display format. IDs with separators or missing values need correction in the source.
- The reading month and year come from the selected billing period. The original macro hardcodes a single month and year.
- Active Import and Active Export use Excel worksheet ROUND semantics, with halves rounded away from zero. Blank import and rounded zero import are filtered. Invalid or out-of-range readings stop processing.
- The inspected tabs have no export column. If a sheet supplies `Active Export(kWh)`, it must contain numeric readings for rows with nonzero import. For a sheet without that column, staff must explicitly confirm zero Active Export for the batch or supply the column. The decision and the number of affected rows are audited.
- Source reports preserve the original headers and values, plus the worksheet and row number. Excel formula text in ordinary source metadata is exported as text. Formula cells in required OOXML input fields are rejected. In legacy XLS, the reader uses stored cell values.

## XML and exclusions

The XSD root is `SMART_METER_READINGS`. Each `SMART_METER_READING` contains `ConsumerNo`, `MeterReadingMonth`, `MeterReadingYear`, `ActiveImport`, and `ActiveExport` in that order. The app validates the input and every generated result using the batch XSD. It supports the same vocabulary with a standalone namespaced XSD. Reconstructed XML keeps the source namespace declarations and encoding.

Matching uses the exact XML ConsumerNo text. A ConsumerNo with multiple readings is retained by default and shown as ambiguous. Staff can explicitly include all readings for those IDs before reviewing the exclusion. The review displays the number of readings to remove for each such ID and the projected remaining count. The separate Excel report records every removed XML reading and links to its available source rows. Repeated exclusions use the previous result. The supplied schema requires at least one reading. Exclusions that would violate that constraint are blocked.

When staff confirm that an existing `COUNT` attribute represents the number of readings, the app updates it to the number of remaining records. The exclusion flow leaves other root attributes in place. For generation, staff may opt into `COUNT` and provide the optional `REFERENCE` and `UPLOAD_DATE`. The schema permits omitted metadata. Before portal use, validate the department's required filename, metadata and operational controls with the portal owner.

## Input limits

XML is limited to 48 MiB and XSD to 1 MiB. Workbooks are limited to 128 MiB on disk, 256 MiB expanded for OOXML, 250,000 worksheet rows including headers, and 256 columns. The app supports standalone schemas, of the smart meter format described here. A different portal vocabulary or layout requires a separately reviewed mapping.
