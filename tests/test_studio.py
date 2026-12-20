import base64
import io
import unittest
import zipfile
from invoice_bridge import studio


def workbook():
    ns = studio.SHEET_NS
    rel = studio.REL_NS
    files = {
        "xl/workbook.xml": f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Requirements" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{ns}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>PUF Path</t></is></c><c r="C1" t="inlineStr"><is><t>Field name</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>/Invoice/ID</t></is></c><c r="C2" t="inlineStr"><is><t>Invoice number</t></is></c></row></sheetData></worksheet>'
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items(): z.writestr(name, content)
    return out.getvalue()


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.example = studio.example()
        self.rules = self.example["rules"]

    def test_excel(self):
        result = studio.read_requirements("xlsx", base64.b64encode(workbook()).decode())
        self.assertEqual(result["sheet"], "Requirements")
        self.assertEqual(result["rules"][0]["path"], "/Invoice/ID")
        self.assertTrue(result["rules"][0]["required"])

    def test_example_and_pdf(self):
        result = studio.validate_xml(self.example["xml"], self.rules)
        self.assertTrue(result["passed"])
        self.assertEqual(result["schema"]["status"], "not run")
        self.assertTrue(studio.specification_pdf("Example", self.rules, result).startswith(b"%PDF"))

    def test_missing_and_invalid_values(self):
        xml = "<Invoice><ID>A</ID><IssueDate>bad</IssueDate><Currency>XYZ</Currency><Total>-5</Total></Invoice>"
        result = studio.validate_xml(xml, self.rules)
        self.assertFalse(result["passed"])
        self.assertEqual(sum(c["status"] == "fail" for c in result["checks"]), 3)
        missing = studio.validate_xml("<Invoice/>", self.rules)
        self.assertTrue(all(c["status"] == "fail" for c in missing["checks"]))

    def test_malformed_and_dtd(self):
        for xml in ("<Invoice>", '<!DOCTYPE Invoice [<!ENTITY x "bad">]><Invoice>&x;</Invoice>'):
            result = studio.validate_xml(xml, self.rules)
            self.assertFalse(result["well_formed"])
            self.assertFalse(result["passed"])
            self.assertTrue(studio.specification_pdf("Bad sample", self.rules, result).startswith(b"%PDF"))

    def test_namespaces_and_attributes(self):
        rules = studio.proposed_rules([{"PUF Path":"/p:Invoice/p:ID/@scheme","Field name":"Scheme","Required":"yes"}])
        result = studio.validate_xml('<p:Invoice xmlns:p="urn:test"><p:ID scheme="abc">1</p:ID></p:Invoice>', rules)
        self.assertTrue(result["passed"])
        rules[0]["path"] = "/missing:Invoice/ID"
        self.assertFalse(studio.validate_xml("<Invoice/>", rules)["passed"])

    def test_duplicate_and_bounds(self):
        with self.assertRaises(ValueError):
            studio.check_rules(self.rules + [self.rules[0]])
        rules = [dict(self.rules[-1], min="20", max="10")]
        with self.assertRaises(ValueError): studio.check_rules(rules)

    def test_xsd(self):
        try: import lxml
        except ImportError: self.skipTest("optional lxml not installed")
        schema = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="Invoice" type="xs:string"/></xs:schema>'
        rules = studio.proposed_rules([{"PUF Path":"/Invoice","Field name":"Text"}])
        self.assertEqual(studio.validate_xml("<Invoice>ok</Invoice>", rules, schema)["schema"]["status"], "pass")
        self.assertEqual(studio.validate_xml("<Other/>", rules, schema)["schema"]["status"], "fail")
        unsafe = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:include schemaLocation="file:///etc/passwd"/></xs:schema>'
        with self.assertRaises(ValueError): studio.validate_xml("<Invoice/>", rules, unsafe)


if __name__ == "__main__":
    unittest.main()
