# PED browser workflow

The GitHub-hosted app runs in a browser tab. Choose the billing workbook and select **CSU** or **SR**. The app reads `.xlsx` and `.xlsm` data without running embedded macros. Files, consumer IDs and reports stay in browser memory until downloaded or the tab is closed.

## Convert and reconcile

1. Choose the billing workbook. Pick **CSU · Smart consumers** or **SR · Smart meter readings** in **XML format**.
2. Confirm the upload date and billing cycle. For **SR**, enter the reading month and year separately from the upload date.
3. For workbooks with **Consumer Number** headers, paste the approved ConsumerNo values for the selected format. **SR** also requires an approved list with the older workbook layout. An ID can be approved for both formats. For the older **Reference Code** layout, the existing CSU conversion automatically uses the nonzero import rows.
4. Click **Generate XML** and download the original XML. You can switch formats and generate the other file from the same workbook. Submit the appropriate XML to the portal manually.
5. Select the format the portal rejected. Paste the failed ConsumerNo values, select **Review exclusions**, and check the projected counts. Confirm **Remove all XML records for the matched IDs**, then click **Apply exclusions**.
6. Download the corrected XML for resubmission and the separate Excel report. Each format keeps its own counts and removed records. A second attempt uses that format's latest XML. The corrected XML keeps the portal reference and filename. If your browser adds a suffix such as `(1)` when saving a file, use a separate folder to keep the exact portal filename.
7. To start from an existing XML, choose **open an existing portal XML**. The app detects whether it is CSU or SR. Original workbook rows are included in the report when the browser session generated that XML from Excel.

## Portal mappings

| Format | Root | Record fields | File name |
| --- | --- | --- | --- |
| CSU | `SMARTCONSUMERS` | `ConsumerNo`, `IsSmart` | `CSUddmmyy-CCCC.xml` |
| SR | `SMART_METER_READINGS` | `ConsumerNo`, `MeterReadingMonth`, `MeterReadingYear`, `ActiveImport`, `ActiveExport` | `SRddmmyy-CCCC.xml` |

Both files use workbook order and preserve ConsumerNo text, including leading zeroes and letter suffixes. The app removes hyphens from workbook IDs, as in the samples. Generated CSU rows use `IsSmart=1`. SR uses the selected reading period and rounds both readings to the nearest integer, with halves rounded away from zero. An SR export needs a numeric import and export for each selected row. The SR schema requires at least one reading.

Both formats include `REFERENCE`, `UPLOAD_DATE`, and `COUNT`. SR also writes `BILL_MONTH` and `BILL_YEAR`. The upload date defaults to today in Puducherry. The app takes the cycle from a filename segment such as `40-93` or a common four-digit ConsumerNo prefix. Enter the cycle if the app cannot detect it.

For the **Consumer Number** layout, the accepted workbook headers start with `Date`, `Name`, `Consumer Number`, `Active Energy Import(kWh_Imp)` and `Active Energy Export(kWh_Exp)`. The two supplied exports used different and partly overlapping sets of IDs. An automatic rule for deciding CSU or SR membership has not been supplied, so each export uses the IDs approved by the operator.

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
