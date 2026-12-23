# PED browser workflow

The GitHub-hosted app runs in a browser tab. Choose the billing workbook and select **CSU** or **SR**. The app reads `.xlsx` and `.xlsm` data without running embedded macros. Files, consumer IDs and reports stay in browser memory until downloaded or the tab is closed.

## Convert and reconcile

1. Choose the billing workbook. Pick **CSU · Smart consumers** or **SR · Smart meter readings** in **XML format**.
2. Confirm the upload date and billing cycle. For **SR**, enter the reading month and year separately from the upload date.
3. Click **Generate XML** and download the original XML. Switch formats to generate the other file from the same workbook. Both exports include every eligible row, in workbook order. Submit the appropriate XML to the portal manually.
4. Select the format the portal rejected. Paste the failed ConsumerNo values, select **Review exclusions**, and check the projected counts. Confirm **Remove all XML records for the matched IDs**, then click **Apply exclusions**.
5. Download the corrected XML for resubmission and the separate Excel report. Each format keeps its own counts and removed records. A second attempt uses that format's latest XML. The corrected XML keeps the portal reference and filename. If your browser adds a suffix such as `(1)` when saving a file, use a separate folder to keep the exact portal filename.
6. To start from an existing XML, choose **open an existing portal XML**. The app detects whether it is CSU or SR. Original workbook rows are included in the report when the browser session generated that XML from Excel.

## Portal mappings

| Format | Root | Record fields | File name |
| --- | --- | --- | --- |
| CSU | `SMARTCONSUMERS` | `ConsumerNo`, `IsSmart` | `CSUddmmyy-CCCC.xml` |
| SR | `SMART_METER_READINGS` | `ConsumerNo`, `MeterReadingMonth`, `MeterReadingYear`, `ActiveImport`, `ActiveExport` | `SRddmmyy-CCCC.xml` |

Both files use the same eligible rows and preserve ConsumerNo text, including leading zeroes and letter suffixes. The app removes hyphens from workbook IDs and skips rows with blank Active Import or Active Import that rounds to zero. Generated CSU rows use `IsSmart=1`. SR uses the selected reading period and rounds both readings to the nearest integer, with halves rounded away from zero. If an eligible row lacks a numeric Active Export, SR stops and identifies the row to correct. The SR schema requires at least one reading.

Both formats include `REFERENCE`, `UPLOAD_DATE`, and `COUNT`. SR also writes `BILL_MONTH` and `BILL_YEAR`. The upload date defaults to today in Puducherry. The app takes the cycle from a filename segment such as `40-93` or a common four-digit ConsumerNo prefix. Enter the cycle if the app cannot detect it.

For the **Consumer Number** layout, the accepted workbook headers start with `Date`, `Name`, `Consumer Number`, `Active Energy Import(kWh_Imp)` and `Active Energy Export(kWh_Exp)`. The older **Reference Code** layout also uses the shared eligibility rule.

The browser checks the structure and field types. The supplied `SmartMeterReadings.xsd` applies to SR. The CSU structure is based on the supplied portal examples.

## Build and publish

```sh
cd web
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

GitHub Pages must be enabled under **Settings → Pages**, with **GitHub Actions** as the source. The **PED website** workflow builds and publishes `web/dist` from the development branch. If the `github-pages` environment has a deployment branch restriction, allow `development/ped-bill-cycle`. The desktop app remains available in the same repository.
