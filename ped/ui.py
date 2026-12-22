"""PySide6 interface for staff processing and reviewing batches."""
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .files import BillingError
from .store import Workspace
from .theme import font, stylesheet

PAGES = (
    "Dashboard", "Excel Processing", "XML Generator", "Failed Customer Exclusion",
    "Removed Customer Report", "Backup and Download Centre", "Processing History", "Settings",
)
EXCEL_FILTER = "Excel workbooks (*.xls *.xlsx *.xlsm)"
SCHEMA_FILTER = "XML Schema (*.xsd)"
XML_FILTER = "XML files (*.xml)"


def label(text, style="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def button(text, action, *, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(action)
    return widget


def section(layout, title=None, description=None, *, style="card"):
    frame = QFrame()
    frame.setObjectName(style)
    body = QVBoxLayout(frame)
    body.setContentsMargins(20, 16, 20, 16)
    body.setSpacing(10)
    if title:
        body.addWidget(label(title, "section", True))
    if description:
        body.addWidget(label(description, "muted", True))
    layout.addWidget(frame)
    return body


def actions(body, *buttons):
    row = QHBoxLayout()
    for widget in buttons:
        row.addWidget(widget)
    row.addStretch()
    body.addLayout(row)


def make_table(headers):
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    widget.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    widget.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    widget.verticalHeader().hide()
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    widget.horizontalHeader().setStretchLastSection(True)
    widget.setShowGrid(False)
    widget.setWordWrap(False)
    widget.setMinimumHeight(250)
    return widget


def fill(table, rows):
    table.setRowCount(len(rows))
    for index, row in enumerate(rows):
        for col, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            table.setItem(index, col, item)


class FileChoice(QWidget):
    def __init__(self, description, file_filter):
        super().__init__()
        self.file_filter = file_filter
        self.path = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.display = QLineEdit()
        self.display.setReadOnly(True)
        self.display.setPlaceholderText(description)
        self.display.setAccessibleName(description)
        row.addWidget(self.display, 1)
        row.addWidget(button("Browse…", self.choose))
        clear = button("Clear", lambda: self.set_path(None))
        clear.setAccessibleName(f"Clear {description}")
        row.addWidget(clear)

    def set_path(self, path):
        self.path = Path(path) if path else None
        self.display.setText(self.path.name if self.path else "")
        self.display.setToolTip(str(self.path) if self.path else "")

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose a local file", "", self.file_filter)
        if name:
            self.set_path(name)


class WorkerSignals(QObject):
    finished = Signal(object, object)


class Worker(QRunnable):
    def __init__(self, job):
        super().__init__()
        self.job = job
        self.signals = WorkerSignals()

    @Slot()
    def run(self):
        try:
            result = self.job()
        except BillingError as exc:
            self.signals.finished.emit(None, str(exc))
        except (OSError, PermissionError):
            self.signals.finished.emit(None, "Check the file and folder permissions and available disk space.")
        except Exception:
            self.signals.finished.emit(None, "The operation could not be completed. Check the inputs and local storage.")
        else:
            self.signals.finished.emit(result, None)


class BillingWindow(QMainWindow):
    def __init__(self, workspace: Workspace, settings=None):
        super().__init__()
        self.workspace = workspace
        self.settings = settings if settings is not None else QSettings()
        self.batch = None
        self.selection = None
        self.task = None
        self.on_success = None
        self.setWindowTitle("PED Bill Cycle")
        self.setMinimumSize(920, 650)
        self.resize(1220, 800)
        self.create_shell()
        self.build_dashboard()
        self.build_excel()
        self.build_xml()
        self.build_exclusion()
        self.build_removed()
        self.build_downloads()
        self.build_history()
        self.build_settings()
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(145)
        self.statusBar().addPermanentWidget(self.progress)
        self.progress.hide()
        self.statusBar().showMessage("Ready")
        self.refresh_batches()
        self.change_theme()

    def create_shell(self):
        shell = QWidget()
        shell.setObjectName("shell")
        self.setCentralWidget(shell)
        row = QHBoxLayout(shell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(252)
        nav_column = QVBoxLayout(sidebar)
        nav_column.setContentsMargins(14, 21, 14, 18)
        nav_column.addWidget(label("PED Bill Cycle", "product"))
        nav_column.addWidget(label("Puducherry Electricity Department", "department", True))
        nav_column.addSpacing(19)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.addItems(PAGES)
        self.nav.setAccessibleName("Navigation")
        nav_column.addWidget(self.nav, 1)
        row.addWidget(sidebar)

        main = QWidget()
        column = QVBoxLayout(main)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        top = QFrame()
        top.setObjectName("topBar")
        toolbar = QHBoxLayout(top)
        toolbar.setContentsMargins(26, 10, 26, 10)
        toolbar.addWidget(label("Active batch", "muted"))
        self.batches = QComboBox()
        self.batches.setAccessibleName("Active batch")
        self.batches.currentIndexChanged.connect(self.batch_changed)
        self.batches.setMinimumWidth(240)
        toolbar.addWidget(self.batches)
        toolbar.addStretch()
        toolbar.addWidget(label("Offline", "onlineStatus"))
        column.addWidget(top)
        self.stack = QStackedWidget()
        column.addWidget(self.stack, 1)
        row.addWidget(main, 1)

    def page(self, title, subtitle):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        widget = QWidget()
        widget.setObjectName("page")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(27, 22, 27, 22)
        layout.setSpacing(14)
        layout.addWidget(label(title, "pageTitle", True))
        layout.addWidget(label(subtitle, "muted", True))
        scroll.setWidget(widget)
        self.stack.addWidget(scroll)
        return layout

    def build_dashboard(self):
        page = self.page("Dashboard", "Process meter readings and track the reconciliation status of the active batch.")
        hero = section(page, "Start a billing batch",
                       "Process the original Excel workbook or import an XML file that is ready for reconciliation.",
                       style="hero")
        actions(hero, button("Process Excel", lambda: self.nav.setCurrentRow(1), primary=True),
                button("Import XML", lambda: self.nav.setCurrentRow(2)))
        self.metric_values = {}
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, (key, title) in enumerate((
            ("total", "Total records"), ("remaining", "Remaining"), ("removed_total", "Removed"),
            ("validated", "XML validation"), ("entered", "IDs entered"), ("matched", "IDs matched"),
            ("unmatched", "IDs unmatched"), ("ambiguous", "IDs ambiguous"),
        )):
            holder = QVBoxLayout()
            card = section(holder, title)
            value = label("—", "metric")
            card.addWidget(value)
            self.metric_values[key] = value
            grid.addLayout(holder, index // 4, index % 4)
        page.addLayout(grid)
        recent = section(page, "Recent activity")
        self.recent = make_table(["Time (UTC)", "Action"])
        self.recent.setMinimumHeight(145)
        recent.addWidget(self.recent)
        page.addStretch()

    def build_excel(self):
        page = self.page("Excel Processing", "Combine billing sheets and apply the rules identified in the supplied VBA.")
        panel = section(page, "Source files")
        self.excel = FileChoice("Original Excel workbook", EXCEL_FILTER)
        self.macro = FileChoice("Optional macro reference", "Macro-enabled workbooks (*.xlsm)")
        self.quick_schema = FileChoice("Optional XSD for direct conversion", SCHEMA_FILTER)
        form = QFormLayout()
        form.addRow("Billing workbook", self.excel)
        form.addRow("Macro reference", self.macro)
        form.addRow("XSD for Excel to XML", self.quick_schema)
        panel.addLayout(form)
        panel.addWidget(label("Macro references are archived. The app reads worksheets as data.", "muted", True))
        options = section(page, "Billing period")
        form = QFormLayout()
        self.month = QSpinBox()
        self.month.setRange(1, 12)
        self.month.setValue(date.today().month)
        self.year = QSpinBox()
        self.year.setRange(1, 9999)
        self.year.setValue(date.today().year)
        form.addRow("Reading month", self.month)
        form.addRow("Reading year", self.year)
        options.addLayout(form)
        self.zero_export = QCheckBox("I confirm zero Active Export for sheets without an export column.")
        options.addWidget(self.zero_export)
        actions(options, button("Convert Excel to XML", lambda: self.process_workbook(direct=True), primary=True),
                button("Process workbook", self.process_workbook))
        page.addStretch()

    def build_xml(self):
        page = self.page("XML Generator", "Generate XML from processed readings or start a batch from an existing XML file.")
        generate = section(page, "Generate from active Excel batch")
        form = QFormLayout()
        self.generate_schema = FileChoice("XSD schema", SCHEMA_FILTER)
        self.reference = QLineEdit()
        self.reference.setMaxLength(1000)
        self.upload_date = QLineEdit()
        self.upload_date.setMaxLength(120)
        self.count = QCheckBox("Include COUNT as the number of reading records")
        form.addRow("Schema", self.generate_schema)
        form.addRow("Reference (optional)", self.reference)
        form.addRow("Upload date (optional)", self.upload_date)
        form.addRow("", self.count)
        generate.addLayout(form)
        actions(generate, button("Generate and validate XML", self.generate_xml, primary=True))
        imported = section(page, "Import existing XML", "Attach the original workbook to include full source details in removal reports.")
        form = QFormLayout()
        self.import_xml = FileChoice("Existing XML file", XML_FILTER)
        self.import_schema = FileChoice("XSD schema", SCHEMA_FILTER)
        self.import_source = FileChoice("Optional original workbook", EXCEL_FILTER)
        form.addRow("XML file", self.import_xml)
        form.addRow("Schema", self.import_schema)
        form.addRow("Original Excel", self.import_source)
        imported.addLayout(form)
        actions(imported, button("Import and validate XML", self.open_xml))
        page.addStretch()

    def build_exclusion(self):
        page = self.page("Failed Customer Exclusion", "Review the portal’s failed ConsumerNo values before creating a new XML version.")
        form = section(page, "Failed ConsumerNo values",
                       "Separate IDs with spaces, tabs, commas, or newlines. Include any leading zeros.")
        self.paste = QPlainTextEdit()
        self.paste.setAccessibleName("Failed ConsumerNo values")
        self.paste.setPlaceholderText("Paste IDs from the official portal")
        self.paste.setFixedHeight(112)
        self.paste.textChanged.connect(self.invalidate_review)
        form.addWidget(self.paste)
        self.include_multiple = QCheckBox("Include every XML reading for IDs that match more than one record.")
        self.include_multiple.toggled.connect(self.invalidate_review)
        form.addWidget(self.include_multiple)
        actions(form, button("Review matches", self.preview, primary=True))
        approval = section(page, "Review and confirm")
        self.review_stats = label("Review matches to see which records can be removed.", "muted", True)
        approval.addWidget(self.review_stats)
        self.review_text = QPlainTextEdit()
        self.review_text.setReadOnly(True)
        self.review_text.setAccessibleName("Matched, unmatched, ambiguous and duplicate IDs")
        self.review_text.setMinimumHeight(120)
        self.review_text.setMaximumHeight(180)
        approval.addWidget(self.review_text)
        self.recount = QCheckBox("I confirm that COUNT should be updated to the remaining record count.")
        self.recount.hide()
        self.confirm = QCheckBox("I reviewed the matches and approve removal of the listed records.")
        self.confirm.setEnabled(False)
        self.confirm.toggled.connect(self.update_approval)
        self.recount.toggled.connect(self.update_approval)
        approval.addWidget(self.recount)
        approval.addWidget(self.confirm)
        self.apply_button = button("Apply exclusions and validate", self.apply_review, primary=True)
        self.apply_button.setEnabled(False)
        actions(approval, self.apply_button)
        page.addStretch()

    def build_removed(self):
        page = self.page("Removed Customer Report", "Review all removals for the active batch and add reasons supplied by staff.")
        panel = section(page, "Removed records")
        self.removed_table = make_table(["ConsumerNo", "Removed at (UTC)", "Version",
                                         "XML position", "Source rows", "Manual reason"])
        panel.addWidget(self.removed_table)
        actions(panel, button("Edit selected reason", self.edit_reason),
                button("Save Excel report…", lambda: self.report("Removed customer report"), primary=True))
        page.addStretch()

    def build_downloads(self):
        page = self.page("Backup and Download Centre", "Choose an original, a processed file or any saved XML version.")
        panel = section(page, "Files for the active batch")
        self.artifact_table = make_table(["File type", "Version", "Suggested filename"])
        panel.addWidget(self.artifact_table)
        actions(panel, button("Save selected file as…", self.download, primary=True),
                button("Save processing summary…", lambda: self.report("Processing summary")))
        page.addStretch()

    def build_history(self):
        page = self.page("Processing History", "Review local audit records for processing, validation, removals, and downloads.")
        panel = section(page, "Audit log")
        self.history_table = make_table(["Time (UTC)", "Batch", "Action", "Details"])
        self.history_table.setMinimumHeight(385)
        panel.addWidget(self.history_table)
        page.addStretch()

    def build_settings(self):
        page = self.page("Settings", "Manage display preferences and view where the app keeps batch files.")
        panel = section(page, "Appearance")
        self.theme = QComboBox()
        self.theme.addItems(["Light", "Dark"])
        self.theme.setCurrentText(self.settings.value("theme", "Light", type=str))
        self.theme.currentTextChanged.connect(self.change_theme)
        form = QFormLayout()
        form.addRow("Theme", self.theme)
        panel.addLayout(form)
        storage = section(page, "Local storage", "Saved copies, reports in progress and audit history are stored per Windows user.")
        location = QLineEdit(str(self.workspace.directory))
        location.setReadOnly(True)
        storage.addWidget(location)
        page.addStretch()

    def change_theme(self):
        self.settings.setValue("theme", self.theme.currentText())
        QApplication.instance().setFont(font())
        self.setStyleSheet(stylesheet(self.theme.currentText() == "Dark"))

    def refresh_batches(self, selected=None):
        batch = selected or self.batch
        self.batches.blockSignals(True)
        self.batches.clear()
        for entry in self.workspace.batches():
            date_label = entry["created"][:16].replace("T", " ")
            self.batches.addItem(f"{entry['kind']} · {date_label} · {entry['id'][:8]}", entry["id"])
        self.batches.setPlaceholderText("No batch selected")
        index = self.batches.findData(batch)
        if index >= 0:
            self.batches.setCurrentIndex(index)
        self.batches.blockSignals(False)
        self.batch_changed()

    def batch_changed(self):
        self.batch = self.batches.currentData()
        self.include_multiple.setChecked(False)
        self.invalidate_review()
        self.refresh_details()

    def refresh_details(self):
        metrics = self.workspace.metrics(self.batch) if self.batch else {}
        for key, widget in self.metric_values.items():
            value = metrics.get(key, "—")
            if key == "validated" and metrics:
                value = "Valid" if value else "Pending"
            widget.setText(f"{value:,}" if isinstance(value, int) else str(value))
        history = self.workspace.history(self.batch)
        fill(self.recent, [(event["created"], event["action"]) for event in history[:4]])
        fill(self.history_table, [(event["created"], event["batch"][:8], event["action"], event["detail"])
                                  for event in history])
        self.artifacts = self.workspace.artifacts(self.batch) if self.batch else []
        fill(self.artifact_table, [(row["kind"], row["version"], row["label"]) for row in self.artifacts])
        self.removed = self.workspace.removals(self.batch) if self.batch else []
        fill(self.removed_table, [(row["consumer"], row["removed_at"], row["version"],
                                   row["xml_position"] or "—", row["source_count"], row["reason"])
                                  for row in self.removed])

    def fail(self, message):
        self.statusBar().showMessage("Action required")
        QMessageBox.warning(self, "PED Bill Cycle", message)

    def run_job(self, message, job, success=None):
        if self.task:
            return
        self.on_success = success
        self.statusBar().showMessage(message)
        self.progress.show()
        self.centralWidget().setEnabled(False)
        self.task = Worker(job)
        self.task.signals.finished.connect(self.job_finished)
        QThreadPool.globalInstance().start(self.task)

    @Slot(object, object)
    def job_finished(self, result, error):
        self.task = None
        success = self.on_success
        self.on_success = None
        self.centralWidget().setEnabled(True)
        self.progress.hide()
        if error:
            self.fail(error)
        elif success:
            success(result)
        else:
            self.refresh_details()
            self.statusBar().showMessage("Completed", 8000)

    def process_workbook(self, *, direct=False):
        source, macro = self.excel.path, self.macro.path
        month, year = self.month.value(), self.year.value()
        allow_zero = self.zero_export.isChecked()
        if source is None:
            return self.fail("Choose the original billing workbook.")
        schema = self.quick_schema.path if direct else None
        if direct and schema is None:
            return self.fail("Choose the XSD for direct conversion.")
        self.run_job("Converting Excel to XML…" if direct else "Processing workbook…",
                     lambda: self.workspace.import_excel(source, month, year, template=macro,
                                                         allow_zero_export=allow_zero, schema=schema),
                     self.converted if direct else self.processed)

    def converted(self, batch):
        self.zero_export.setChecked(False)
        self.refresh_batches(batch)
        self.nav.setCurrentRow(5)
        self.statusBar().showMessage("Excel converted to validated XML and ready to save.", 8000)

    def processed(self, batch):
        self.zero_export.setChecked(False)
        self.refresh_batches(batch)
        self.nav.setCurrentRow(2)
        self.statusBar().showMessage("Processed Excel saved. Choose an XSD to generate XML.", 8000)

    def open_xml(self):
        xml, schema, source = self.import_xml.path, self.import_schema.path, self.import_source.path
        if not xml or not schema:
            return self.fail("Choose both the original XML and its XSD.")
        self.run_job("Validating original XML…", lambda: self.workspace.import_xml(xml, schema, excel=source),
                     self.imported)

    def imported(self, batch):
        self.refresh_batches(batch)
        self.nav.setCurrentRow(3)
        self.statusBar().showMessage("XML imported and validated", 8000)

    def generate_xml(self):
        batch, schema = self.batch, self.generate_schema.path
        if not batch or not schema:
            return self.fail("Select a processed Excel batch and choose its XSD.")
        reference, upload = self.reference.text().strip(), self.upload_date.text().strip()
        count = self.count.isChecked()
        self.run_job("Generating and validating XML…",
                     lambda: self.workspace.generate(batch, schema, reference=reference,
                                                     upload_date=upload, include_count=count),
                     self.generated)

    def generated(self, _):
        self.refresh_details()
        self.nav.setCurrentRow(5)
        self.statusBar().showMessage("XML validated and ready to save", 8000)

    def invalidate_review(self):
        self.selection = None
        self.review_stats.setText("Review matches to see which records can be removed.")
        self.review_text.clear()
        self.confirm.setChecked(False)
        self.confirm.setEnabled(False)
        self.recount.setChecked(False)
        self.recount.hide()
        self.update_approval()

    def preview(self):
        batch, pasted = self.batch, self.paste.toPlainText()
        include_multiple = self.include_multiple.isChecked()
        self.invalidate_review()
        if not batch:
            return self.fail("Choose a batch that contains XML.")
        self.run_job("Checking for matching ConsumerNo values…",
                     lambda: self.workspace.preview(batch, pasted, include_multiple=include_multiple),
                     self.show_review)

    def show_review(self, result):
        self.selection = result
        _, review = result
        self.review_stats.setText(
            f"{review.entered:,} entered · {len(review.matched):,} matched · "
            f"{len(review.unmatched):,} unmatched · {len(review.ambiguous):,} ambiguous · "
            f"{review.removed_count:,} readings to remove · {review.remaining:,} would remain")
        matched = tuple(f"{key} ({count:,} readings)" if count > 1 else key
                        for key, count in review.match_counts)
        self.review_text.setPlainText("\n\n".join(
            f"{title}\n" + ("\n".join(ids) if ids else "None")
            for title, ids in (("Will be removed", matched), ("Unmatched", review.unmatched),
                               ("Ambiguous (multiple XML records)", review.ambiguous),
                               ("Duplicate pasted IDs", review.duplicates))
        ))
        self.confirm.setEnabled(bool(review.matched and review.remaining))
        self.recount.setVisible(review.has_count and self.confirm.isEnabled())
        status = ("Review complete" if review.remaining else
                  "Applying these exclusions would leave no readings and fail the schema.")
        self.statusBar().showMessage(status)
        self.update_approval()

    def update_approval(self):
        review = self.selection[1] if self.selection else None
        self.apply_button.setEnabled(bool(review and review.matched and review.remaining
                                          and self.confirm.isChecked()
                                          and (not review.has_count or self.recount.isChecked())))

    def apply_review(self):
        if not self.selection or not self.apply_button.isEnabled():
            return
        batch = self.batch
        version, selection = self.selection
        recount = self.recount.isChecked()
        self.run_job("Applying exclusions and validating the complete XML…",
                     lambda: self.workspace.apply(batch, version, selection, approved=True, recount=recount),
                     self.applied)

    def applied(self, version):
        self.include_multiple.setChecked(False)
        self.invalidate_review()
        self.refresh_details()
        self.nav.setCurrentRow(5)
        self.statusBar().showMessage(f"Regenerated XML version {version} validated and ready to save.", 10000)

    def edit_reason(self):
        index = self.removed_table.currentRow()
        if index < 0:
            return self.fail("Select a removed record to edit its reason.")
        batch, row = self.batch, self.removed[index]
        reason, accepted = QInputDialog.getMultiLineText(self, "Manual error reason", "Error reason", row["reason"])
        if accepted:
            self.run_job("Saving manual reason…", lambda: self.workspace.reason(batch, row["id"], reason))

    def destination(self, suggestion):
        extension = Path(suggestion).suffix
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save As", suggestion, f"{extension[1:].upper()} files (*{extension})",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return None
        path = Path(filename)
        return path if path.suffix else path.with_suffix(extension)

    def download(self):
        index = self.artifact_table.currentRow()
        if index < 0:
            return self.fail("Select a file or XML version to save.")
        batch, row = self.batch, self.artifacts[index]
        path = self.destination(row["label"])
        if path:
            self.run_job("Saving file…", lambda: self.workspace.download(batch, row["kind"], row["version"], path))

    def report(self, kind):
        batch = self.batch
        if not batch:
            return self.fail("Select a batch to export.")
        path = self.destination(kind.lower().replace(" ", "-") + ".xlsx")
        if path:
            self.run_job("Writing Excel report…", lambda: self.workspace.report(batch, kind, path))

    def closeEvent(self, event):
        if self.task:
            self.statusBar().showMessage("Wait for the current operation to finish before closing.")
            event.ignore()
        else:
            super().closeEvent(event)
