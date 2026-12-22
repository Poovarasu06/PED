# -*- mode: python ; coding: utf-8 -*-

analysis = Analysis(
    ["run_ped.py"],
    datas=[("examples/SmartMeterReadings.xsd", "examples")],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"],
)
python_archive = PYZ(analysis.pure)
application = EXE(
    python_archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="PEDBillCycle",
    console=False,
    upx=False,
)
distribution = COLLECT(
    application,
    analysis.binaries,
    analysis.datas,
    name="PEDBillCycle",
    upx=False,
)
