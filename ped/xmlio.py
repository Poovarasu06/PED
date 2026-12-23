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
        contents, tree, _ = self.load_records(path)
        return contents, tree

    def load_records(self, path: Path):
        contents = read_limited(path, MAX_XML)
        tree = parse(contents)
        self.validate(tree)
        return contents, tree, self.records(tree)

    def records(self, tree):
        records = []
        consumer_name = self.name("ConsumerNo")
        for record in tree.getroot().iterchildren(self.name(RECORD)):
            fields = record.findall(consumer_name)
            if len(fields) != 1 or not fields[0].text or len(fields[0]):
                raise BillingError("Each supported XML record must contain one text ConsumerNo.")
            records.append((fields[0].text, record))
        if not records:
            raise BillingError("No SMART_METER_READING records were found.")
        return records

    def generate(self, readings: list[Reading], *, reference="", upload_date="", include_count=False):
        if not readings:
            raise BillingError("Generate XML from a batch with at least one reading.")
        root = ET.Element(self.root_name(), nsmap={None: self.namespace} if self.local_namespace else None)
        for name, value in (("REFERENCE", reference), ("UPLOAD_DATE", upload_date)):
            if value:
                root.set(name, value)
        if include_count:
            root.set("COUNT", str(len(readings)))
        record_name = self.name(RECORD)
        field_names = tuple(map(self.name, PROCESSED_FIELDS))
        for reading in readings:
            if not reading.consumer:
                raise BillingError("A reading has no ConsumerNo.")
            record = ET.SubElement(root, record_name)
            for name, value in zip(field_names, reading.values(), strict=True):
                ET.SubElement(record, name).text = str(value)
        tree = root.getroottree()
        self.validate(tree)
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
    match_counts: tuple[tuple[str, int], ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[str, ...]
    total: int
    has_count: bool

    @property
    def matched(self):
        return tuple(key for key, _ in self.match_counts)

    @property
    def removed_count(self):
        return sum(n for _, n in self.match_counts)

    @property
    def remaining(self):
        return self.total - self.removed_count


def review(fmt: Format, source: Path, pasted: str, *, include_multiple=False):
    if len(pasted) > 2_000_000:
        raise BillingError("The pasted ID list exceeds the supported size limit.")
    tokens = re.findall(r"[^,\s]+", pasted)
    seen = Counter(tokens)
    if not seen:
        raise BillingError("Paste at least one ConsumerNo.")
    contents, tree, records = fmt.load_records(source)
    index = Counter(key for key, _ in records)
    return Review(
        sha256(contents).hexdigest(), sha256(fmt.contents).hexdigest(), len(tokens),
        tuple(key for key in seen if seen[key] > 1),
        tuple((key, index[key]) for key in seen if index[key] == 1 or (include_multiple and index[key] > 1)),
        tuple(key for key in seen if key not in index),
        tuple(key for key in seen if index[key] > 1 and not include_multiple),
        sum(index.values()), "COUNT" in tree.getroot().attrib,
    )


def exclude(fmt: Format, source: Path, selection: Review, *, recount=False):
    return reconcile(fmt, source, selection, recount=recount)[0]


def reconcile(fmt: Format, source: Path, selection: Review, *, recount=False):
    contents, tree, records = fmt.load_records(source)
    if (sha256(contents).hexdigest() != selection.digest
            or sha256(fmt.contents).hexdigest() != selection.schema_digest):
        raise BillingError("The XML or XSD changed after review. Review the exclusions again.")
    if not selection.match_counts:
        raise BillingError("No reviewed records are available to remove.")
    if not selection.remaining:
        raise BillingError("The exclusion would leave no readings. The supported XML must contain at least one.")
    if selection.has_count and not recount:
        raise BillingError("Confirm that COUNT is the record count before applying this exclusion.")
    selected = dict(selection.match_counts)
    root = tree.getroot()
    confirmations = Counter(key for key, _ in records if key in selected)
    if confirmations != selected or len(records) != selection.total:
        raise BillingError("The records no longer match the reviewed exclusion.")
    removed = []
    for position, (key, record) in enumerate(records, 1):
        if key in selected:
            removed.append((key, position, {
                child.tag: child.text for child in record if isinstance(child.tag, str)
            }))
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
    return ET.tostring(tree, encoding=encoding, xml_declaration=True), removed
