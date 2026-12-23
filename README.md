# PED Bill Cycle Automation & Error Reconciliation

An offline Windows desktop application for Puducherry Electricity Department staff. It processes billing workbooks into schema-validated smart meter XML, records approved customer exclusions, and keeps original files and each regenerated version available for Save As. Portal submission is a manual staff step.

For the GitHub-hosted **SMARTCONSUMERS** workflow, see the [browser app guide](web/README.md).

## Run from source on Windows

Use 64-bit Python 3.12. From the checkout in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ped
```

The dependency installation needs a package source. A packaged build or an installation from previously downloaded wheels can run offline. The runtime has no server, telemetry or API requirements.

## Staff workflow

1. Open **Excel Processing**. Select the original `.xls`, `.xlsx` or `.xlsm` billing workbook. You can also attach a separate `.xlsm` as a macro reference. Select the reading month and year and confirm the zero-export option only if it applies to sheets that lack an Active Export column. Select the XSD and use **Convert Excel to XML** to create processed Excel and validated XML in one step.
2. Use **Process workbook** and then **XML Generator** if you need to enter optional XML metadata. If you already have XML, use **Import existing XML**. Include the original billing workbook when available so the removed customer report can include its source fields.
3. In **Failed Customer Exclusion**, paste failed ConsumerNo values. If the portal list applies to every reading for those IDs, select **Include every XML reading for IDs that match more than one record**. Select **Review matches** to see the readings to remove, unmatched and ambiguous IDs, duplicates, and the projected count. Confirm the matches and the meaning of `COUNT` when the input has that attribute. Apply the exclusions to create a validated version. Each new attempt starts from the newest version of that batch.
4. Open **Removed Customer Report** to enter staff-supplied reasons or save the cumulative Excel report. The **Removed XML records** sheet has one row for each removed reading, with its original position in the prior XML. The **Original billing rows** sheet carries all available source fields and links to the removed records by Customer ID, batch and version. If original data was unavailable, the report marks that gap and preserves the XML fields.
5. Use **Backup and Download Centre** to rename and save individual files or a processing summary. Keep the corresponding extension. Save As requires a new filename on a drive that supports hard links, such as local NTFS storage. The app keeps the original XML and all regenerated versions.
6. Review the validated XML and upload it to the portal manually. The app does not change any official account status.

See [billing mapping and operating limits](docs/billing-rules.md) before processing a new workbook layout.

## Try it with synthetic data

```powershell
.\.venv\Scripts\python.exe -m examples.generate examples\generated
```

Use `examples/SmartMeterReadings.xsd` as the schema. The generated workbook and XML contain five fictional records. Paste `00001, 00001, 00003, 00999` in the exclusion screen. Two records match, one ID is unmatched, and three records remain after approval.

## Test and build the Windows executable

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm PEDBillCycle.spec
.\dist\PEDBillCycle\PEDBillCycle.exe
```

Build on Windows to produce the Windows executable. Distribute the entire `dist/PEDBillCycle` folder with its bundled libraries. The GitHub Windows workflow runs pytest, freezes the application, smoke-tests the packaged executable and publishes the build as a workflow artifact. The executable is unsigned.

## Local storage and security

- PySide6 uses the current user's local application-data directory for SQLite, source copies and immutable XML version files. **Settings** shows the exact path. Control access using Windows user accounts, folder permissions and the department's disk-encryption policy.
- Workbooks are parsed as data. The app does not execute VBA, recalculate formulas, open external workbook links, or evaluate formulas during report export. XML processing blocks DTDs and external resources and requires a standalone XSD. File and worksheet size limits constrain large inputs.
- Approval is explicit and bound to the reviewed XML version. The audit history records UTC processing, exclusions, manual-reason changes and exports. The SQLite audit file is a local operational record subject to the host's access controls.
- Protect original files, generated exports and backups as consumer data. For a full workspace backup, close the app and back up the entire directory shown in Settings. Follow department retention policy for the workspace and separately saved exports.
- Commits must contain synthetic data only. Build artifacts, local data files and workbooks are excluded by `.gitignore`.
