"""Schema-validated import, generation and record exclusions."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

from lxml import etree as ET

from .excel import PROCESSED_FIELDS, Reading
from .files import BillingError, MAX_SCHEMA, MAX_XML, read_limited

ROOT = "SMART_METER_READINGS"
RECORD = "SMART_METER_READING"
XSD = "http://www.w3.org/2001/XMLSchema"


class OfflineResolver(ET.Resolver):
    def resolve(self, url, public_id, context):
        raise OSError("External XML resource access is disabled.")


def parse(document):
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                          huge_tree=False, recover=False, collect_ids=False)
    parser.resolvers.add(OfflineResolver())
    try:
        tree = ET.fromstring(document, parser).getroottree()
    except (ET.XMLSyntaxError, ValueError) as exc:
        raise BillingError("The file is not well-formed XML.") from exc
    if tree.docinfo.doctype:
        raise BillingError("XML documents with DTD declarations are unsupported.")
    return tree


class Format:
    def __init__(self, path: Path):
        self.contents = read_limited(path, MAX_SCHEMA)
        tree = parse(self.contents)
        root = tree.getroot()
        if root.tag != f"{{{XSD}}}schema":
            raise BillingError("Choose an XML Schema (.xsd) file.")
        for node in root.iter():
            if node.tag in {f"{{{XSD}}}{name}" for name in ("include", "import", "redefine", "override")}:
                raise BillingError("Choose a standalone XSD without schema imports or includes.")
        self.namespace = root.get("targetNamespace")
        self.local_namespace = self.namespace if root.get("elementFormDefault") == "qualified" else None
        try:
            self.schema = ET.XMLSchema(tree)
        except (ET.XMLSchemaParseError, OSError) as exc:
            raise BillingError("The selected XSD could not be compiled.") from exc

    def root_name(self):
        return self.qualify(ROOT, self.namespace)

    def name(self, local):
        return self.qualify(local, self.local_namespace)

    @staticmethod
    def qualify(local, namespace):
        return f"{{{namespace}}}{local}" if namespace else local

    def validate(self, tree):
        if tree.getroot().tag != self.root_name():
            raise BillingError("The XML does not use the supported SMART_METER_READINGS vocabulary.")
        if not self.schema.validate(tree):
            error = self.schema.error_log.last_error
            line = f" at XML line {error.line}" if error is not None and error.line else ""
            raise BillingError(f"The XML does not satisfy the selected XSD{line}. Check field types and record requirements.")

    def load(self, path: Path):
        contents = read_limited(path, MAX_XML)
        tree = parse(contents)
        self.validate(tree)
        self.records(tree)
        return contents, tree

    def records(self, tree):
        records = []
        for record in tree.getroot().iterchildren(self.name(RECORD)):
            fields = record.findall(self.name("ConsumerNo"))
            if len(fields) != 1 or not fields[0].text or len(fields[0]):
                raise BillingError("Each supported XML record must contain one text ConsumerNo.")
            records.append((fields[0].text, record))
        if not records:
            raise BillingError("No SMART_METER_READING records were found.")
        return records

    def generate(self, readings: list[Reading], *, reference="", upload_date="", include_count=False):
        root = ET.Element(self.root_name(), nsmap={None: self.namespace} if self.local_namespace else None)
        for name, value in (("REFERENCE", reference), ("UPLOAD_DATE", upload_date)):
            if value:
                root.set(name, value)
        if include_count:
            root.set("COUNT", str(len(readings)))
        for reading in readings:
            record = ET.SubElement(root, self.name(RECORD))
            for name, value in zip(PROCESSED_FIELDS, reading.values(), strict=True):
                ET.SubElement(record, self.name(name)).text = str(value)
        tree = root.getroottree()
        self.validate(tree)
        self.records(tree)
        contents = ET.tostring(tree, encoding="UTF-8", xml_declaration=True, pretty_print=True)
        if len(contents) > MAX_XML:
            raise BillingError("The generated XML exceeds the supported size limit.")
        return contents


@dataclass(frozen=True)
class Review:
    digest: str
    schema_digest: str
    entered: int
    duplicates: tuple[str, ...]
    matched: tuple[str, ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[str, ...]
    total: int
    has_count: bool

    @property
    def remaining(self):
        return self.total - len(self.matched)


def review(fmt: Format, source: Path, pasted: str):
    if len(pasted) > 2_000_000:
        raise BillingError("The pasted ID list exceeds the supported size limit.")
    tokens = re.findall(r"[^,\s]+", pasted)
    seen = Counter(tokens)
    if not seen:
        raise BillingError("Paste at least one ConsumerNo.")
    contents, tree = fmt.load(source)
    index = Counter(key for key, _ in fmt.records(tree))
    return Review(
        sha256(contents).hexdigest(), sha256(fmt.contents).hexdigest(), len(tokens),
        tuple(key for key in seen if seen[key] > 1),
        tuple(key for key in seen if index[key] == 1),
        tuple(key for key in seen if key not in index),
        tuple(key for key in seen if index[key] > 1),
        sum(index.values()), "COUNT" in tree.getroot().attrib,
    )


def exclude(fmt: Format, source: Path, selection: Review, *, recount=False):
    contents, tree = fmt.load(source)
    if (sha256(contents).hexdigest() != selection.digest
            or sha256(fmt.contents).hexdigest() != selection.schema_digest):
        raise BillingError("The XML or XSD changed after review. Review the exclusions again.")
    if not selection.matched:
        raise BillingError("No uniquely matching records are available to remove.")
    if not selection.remaining:
        raise BillingError("The exclusion would leave no readings. The supported XML must contain at least one.")
    if selection.has_count and not recount:
        raise BillingError("Confirm that COUNT is the record count before applying this exclusion.")
    selected = set(selection.matched)
    root = tree.getroot()
    records = fmt.records(tree)
    confirmations = Counter(key for key, _ in records if key in selected)
    if set(confirmations) != selected or any(n != 1 for n in confirmations.values()):
        raise BillingError("The reviewed IDs no longer identify unique XML records.")
    for key, record in records:
        if key in selected:
            if record.tail and record.tail.strip():
                previous = record.getprevious()
                if previous is None:
                    root.text = (root.text or "") + record.tail
                else:
                    previous.tail = (previous.tail or "") + record.tail
            root.remove(record)
    if selection.has_count:
        root.set("COUNT", str(selection.remaining))
    fmt.validate(tree)
    encoding = tree.docinfo.encoding or "UTF-8"
    return ET.tostring(tree, encoding=encoding, xml_declaration=True)
