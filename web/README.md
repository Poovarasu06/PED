# PED browser workflow

The web app prepares files for the billing and consumer-update tabs of the government portal. Choose a billing workbook in `.xlsx` or `.xlsm` format, or open a full SR XML you have already generated. The app reads workbook data without running embedded macros. Files, consumer IDs and reports stay in browser memory until downloaded or the tab is closed.

## Billing process

1. **Prepare the full SR.** Choose the workbook, confirm the upload date and billing cycle, and set the reading month and year. Click **Generate full SR**, download it, and submit it in the portal's billing tab.
2. **Prepare CSU consumer updates.** Paste the first ConsumerNo list returned by the portal into **ConsumerNo values to update**. Click **Review CSU IDs** and verify the matches. Download the CSU and upload it in the portal's consumer-update tab. CSU includes one record per matched consumer and leaves the full SR intact.
3. **Resubmit the full SR.** After the consumer update completes, use **Download same full SR** and submit it in the billing tab again. It contains the same readings and filename as the original.
4. **Remove final billing rejections.** If the portal returns another list of ConsumerNo values to remove, paste only that later list in **Later rejected ConsumerNo values**. Review the counts, confirm, and apply exclusions. Download the corrected SR for billing and the separate Excel report of removed readings. A further exclusion uses the latest corrected SR, while the original full SR stays available.

An SR file can be loaded directly to start at any applicable step. To create a matching CSU, the SR reference inside the file must follow the standard name pattern below. When a browser adds a suffix such as `(1)` to a download, use a separate folder to keep the original portal filename. Portal uploads and updates are manual.

## Portal mappings

| File | Root | Record fields | File name |
| --- | --- | --- | --- |
| Full or corrected SR | `SMART_METER_READINGS` | `ConsumerNo`, `MeterReadingMonth`, `MeterReadingYear`, `ActiveImport`, `ActiveExport` | `SRddmmyy-CCCC.xml` |
| Consumer-update CSU | `SMARTCONSUMERS` | `ConsumerNo`, `IsSmart` | `CSUddmmyy-CCCC.xml` |

The full SR includes every eligible workbook row in order. Rows with blank Active Import or Active Import that rounds to zero are skipped. SR uses the selected reading period and rounds import and export to the nearest integer, with halves rounded away from zero. An eligible row with a missing or invalid Active Export must be corrected before SR generation. The SR schema requires at least one reading.

The CSU uses only IDs in the first portal list that match the full SR, in their SR order. Repeated IDs are included once and generated rows use `IsSmart=1`. Review flags any IDs missing from the full SR before creating the CSU. For the later SR exclusions, all readings under a confirmed ID are removed. Both paths preserve ID text, including leading zeros and letter suffixes.

Both formats include `REFERENCE`, `UPLOAD_DATE`, and `COUNT`. SR also writes `BILL_MONTH` and `BILL_YEAR`. The CSU keeps the original SR's upload date and cycle reference. For a new SR, the upload date defaults to today in Puducherry. The app takes the cycle from a filename segment such as `40-93` or a common four-digit ConsumerNo prefix. Enter it if the app cannot detect it.

For the **Consumer Number** workbook layout, headers start with `Date`, `Name`, `Consumer Number`, `Active Energy Import(kWh_Imp)` and `Active Energy Export(kWh_Exp)`. The older **Reference Code** layout also works when it includes Active Export. The app removes hyphens from workbook IDs, as in the supplied samples. The browser checks the portal XML structure and field types. The supplied `SmartMeterReadings.xsd` applies to SR. The CSU structure is based on the supplied portal example.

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
