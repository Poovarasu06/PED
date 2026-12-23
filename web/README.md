# PED browser workflow

The hosted app runs in a browser tab. Choose the billing workbook to generate the portal XML. The app reads data from `.xlsx` or `.xlsm` and never runs embedded macros. The portal format is built in. The GitHub Pages site itself is public, and files, customer IDs and reports stay in browser memory until downloaded or the tab is closed.

## Convert and reconcile

1. Open the site and choose the billing workbook. Review the upload date and cycle picked by the app. If either needs a change, edit it and click **Generate XML**.
2. Download the original XML and submit it to the portal manually.
3. Paste the failed ConsumerNo values, select **Review exclusions**, and check the projected counts. Confirm **Remove all XML records for the matched IDs**, then click **Apply exclusions**.
4. Download the corrected XML for resubmission and the separate Excel report for your records. A second attempt uses the latest XML and adds to the report. The corrected download keeps the portal reference and filename. Your browser may add an extension such as `(1)` if the original is already in Downloads. Save the corrected file in a separate folder or use its exact reference filename for portal submission.
5. If you already have the XML, use **open an existing portal XML** under **Remove failed consumers**. The report includes the removed XML records. Original workbook rows are available when the same session generated the XML from Excel.

## Confirmed portal mapping

The supplied portal example uses `SMARTCONSUMERS` and `SMARTCONSUMER`. The known workbook layout starts with `Date`, `MP Name`, `Reference Code`, and `Active Import(kWh)`. The app removes hyphens in Reference Code, keeps leading zeros and letters, drops blank or zero-rounded imports, and writes the surviving ConsumerNo values in workbook order. Each generated record uses `IsSmart=1`, as in every record of the supplied example. The XML includes `REFERENCE`, `UPLOAD_DATE`, and a record `COUNT`.

The cycle is taken from the workbook name if it contains a pattern such as `42-11`. Otherwise a common four-character numeric ConsumerNo prefix can supply the cycle. If the app cannot detect one, it asks for the cycle. The upload date defaults to the current date in Puducherry. Both fields are editable. The example uses names in the form `CSUddmmyy-CCCC.xml`.

The browser app validates the format shown by the portal example. The supplied `SmartMeterReadings.xsd` describes a separate `SMART_METER_READINGS` export used by the desktop app. Use an official `SMARTCONSUMERS` schema to add official XSD validation if the portal provides one.

## Build and publish

```sh
cd web
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

GitHub Pages must be enabled under **Settings → Pages**, with **GitHub Actions** as the source. The **PED website** workflow builds and publishes `web/dist` from the development branch. If the `github-pages` environment has a deployment branch restriction, allow `development/ped-bill-cycle`. The desktop workflow and source remain available in the same repository.
