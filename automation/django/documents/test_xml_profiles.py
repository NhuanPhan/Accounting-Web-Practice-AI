import re
from decimal import localcontext

from django.test import SimpleTestCase

from register.documents.invoice import (
    XML_RULES_VERSION, UnsupportedInvoice, invoice_warnings, normalized_invoice, parse_invoice, xml_financial_warnings,
)

from ..support.fixtures import SAMPLE


VAT_XML = SAMPLE.replace(b"<PBan>demo</PBan>", b"<PBan>2.1.1</PBan><KHMSHDon>1</KHMSHDon>")


class XmlProfileTests(SimpleTestCase):
    def test_traces_wrapped_xml_and_preserves_source_text(self):
        raw = VAT_XML.split(b"\n", 1)[1]
        raw = raw.replace(b"<KHHDon>", b"<THDon>VAT invoice</THDon><KHHDon>")
        raw = raw.replace(b"<SHDon>0000123</SHDon>", b"<SHDon> 0000123 </SHDon>")
        raw = raw.replace(b"2026-11-25", b"2026-11-25T18:15:00+07:00")
        raw = raw.replace(b"<HHDVu>", b"<HHDVu><TChat>1</TChat><STT>1</STT><MHHDVu>SKU-01</MHHDVu>")
        raw = raw.replace(b"</HDon>", b"<MCCQT>EXAMPLE-TAX-CODE</MCCQT><DSCKS/></HDon>")
        version, invoice = parse_invoice(b"<TDiep><DLieu>" + raw + b"</DLieu></TDiep>")

        self.assertEqual(version, "2.1.1")
        self.assertEqual(invoice["check_version"], XML_RULES_VERSION)
        self.assertEqual(invoice["header"]["number"], "0000123")
        self.assertEqual(invoice["header"]["date"], "2026-11-25")
        self.assertEqual(invoice["metadata"]["issued_at"], "2026-11-25T18:15:00+07:00")
        self.assertEqual(invoice["metadata"]["invoice_type"], "vat")
        self.assertTrue(invoice["metadata"]["signature_section_present"])
        self.assertEqual(invoice["source_fields"]["header"]["number"], {
            "value": " 0000123 ", "path": "/TDiep/DLieu/HDon/DLHDon/TTChung/SHDon",
        })
        self.assertEqual(invoice["line_metadata"][0]["item_code"], "SKU-01")
        self.assertEqual(invoice["source_fields"]["lines"][0]["item_code"]["path"],
                         "/TDiep/DLieu/HDon/DLHDon/NDHDon/DSHHDVu/HHDVu[1]/MHHDVu")
        self.assertEqual(normalized_invoice(invoice)["source_fields"], invoice["source_fields"])

    def test_pos_without_buyer_or_tax_is_supported(self):
        raw = re.sub(rb"<NMua>.*?</NMua>", b"", VAT_XML)
        raw = raw.replace(b"<KHMSHDon>1", b"<KHMSHDon>2").replace(b"C26DEMO", b"K26MAB")
        raw = raw.replace(b"<TgTThue>10000</TgTThue>", b"")
        _, invoice = parse_invoice(raw)

        self.assertEqual(invoice["metadata"]["invoice_type"], "sales")
        self.assertEqual(invoice["metadata"]["channel"], "point_of_sale")
        self.assertEqual(invoice["header"]["buyer_tax_code"], "")
        self.assertNotIn("buyer_tax_code", invoice["source_fields"]["header"])
        self.assertEqual(invoice_warnings(invoice), [])

    def test_repeated_canonical_tag_is_rejected(self):
        raw = VAT_XML.replace(b"</SHDon>", b"</SHDon><SHDon>0000999</SHDon>")
        with self.assertRaisesMessage(UnsupportedInvoice, "Expected one SHDon element"):
            parse_invoice(raw)

    def test_source_line_amount_is_kept_when_calculation_disagrees(self):
        _, invoice = parse_invoice(VAT_XML.replace(b"50000", b"50001"))
        self.assertEqual(xml_financial_warnings(invoice), [
            "An XML line amount differs from quantity times unit price less discount.",
        ])
        self.assertEqual(invoice["lines"][0]["amount"], "100000")
        self.assertEqual(invoice["source_fields"]["lines"][0]["amount"]["value"], "100000")

    def test_line_discount_and_payment_fee_are_checked(self):
        raw = VAT_XML.replace(b"<ThTien>100000", b"<TLCKhau>10</TLCKhau><STCKhau>10000</STCKhau><ThTien>90000")
        raw = raw.replace(b"<TgTCThue>100000", b"<TgTCThue>90000").replace(b"<TgTThue>10000", b"<TgTThue>9000")
        raw = raw.replace(b"<TToan>", b"<TToan><DSLPhi><LPhi><TLPhi>Fee</TLPhi><TPhi>250</TPhi></LPhi></DSLPhi>"
                         b"<TTCKTMai>10000</TTCKTMai><TGTKhac>50</TGTKhac>")
        raw = raw.replace(b"110000", b"99200")
        _, correct = parse_invoice(raw)
        self.assertEqual(invoice_warnings(correct), [])
        _, incorrect = parse_invoice(raw.replace(b"99200", b"99400"))
        self.assertEqual(xml_financial_warnings(incorrect), [
            "The XML payment total differs from the stated subtotal, tax, fees and reductions.",
        ])

    def test_vat_rates_are_checked_without_collapsing_exempt_and_zero(self):
        raw = VAT_XML.replace(b"<TToan>", b"<TToan><THTTLTSuat>"
                              b"<LTSuat><TSuat>10%</TSuat><ThTien>99950</ThTien><TThue>9995</TThue></LTSuat>"
                              b"<LTSuat><TSuat>0%</TSuat><ThTien>20</ThTien><TThue>0</TThue></LTSuat>"
                              b"<LTSuat><TSuat>KCT</TSuat><ThTien>30</ThTien></LTSuat></THTTLTSuat>")
        raw = raw.replace(b"<TgTThue>10000", b"<TgTThue>9995").replace(b"110000", b"109995")
        _, invoice = parse_invoice(raw)
        self.assertEqual(invoice_warnings(invoice), [])
        self.assertEqual([row["tax"] for row in invoice["vat_breakdown"]], ["9995", "0", ""])

        incorrect_raw = raw.replace(b">9995<", b">9996<").replace(b">109995<", b">109996<")
        _, incorrect = parse_invoice(incorrect_raw)
        self.assertEqual(xml_financial_warnings(incorrect), ["An XML VAT amount differs from its taxable amount and rate."])

    def test_explicit_money_rounding_is_independent_of_default_decimal_context(self):
        raw = VAT_XML.replace(b"50000", b"50000.25").replace(b"<ThTien>100000", b"<ThTien>100001")
        raw = raw.replace(b"<TgTCThue>100000", b"<TgTCThue>100001").replace(b"110000", b"110001")
        _, invoice = parse_invoice(raw)
        with localcontext() as context:
            context.prec = 4
            self.assertEqual(xml_financial_warnings(invoice), [])

    def test_vat_bucket_mismatch_is_flagged_with_classified_lines(self):
        raw = VAT_XML.replace(b"<HHDVu>", b"<HHDVu><TChat>1</TChat>")
        raw = raw.replace(b"</DSHHDVu>", b"<HHDVu><TChat>4</TChat><THHDVu>Note</THHDVu></HHDVu></DSHHDVu>")
        raw = raw.replace(b"<TToan>", b"<TToan><THTTLTSuat>"
                          b"<LTSuat><TSuat>8%</TSuat><ThTien>100000</ThTien><TThue>8000</TThue></LTSuat></THTTLTSuat>")
        raw = raw.replace(b"<TgTThue>10000", b"<TgTThue>8000").replace(b"110000", b"108000")
        _, invoice = parse_invoice(raw)
        self.assertEqual(xml_financial_warnings(invoice), [
            "XML VAT subtotals by rate differ from the corresponding invoice lines.",
        ])
        _, corrected = parse_invoice(raw.replace(b"<TSuat>10%", b"<TSuat>8.00%"))
        self.assertEqual(xml_financial_warnings(corrected), [])

    def test_negative_adjustment_keeps_signed_amounts_and_needs_review(self):
        relationship = (b"<TTHDLQuan><TCHDon>2</TCHDon><KHHDCLQuan>C26DEMO</KHHDCLQuan>"
                        b"<SHDCLQuan>0000111</SHDCLQuan><NLHDCLQuan>2026-11-24</NLHDCLQuan></TTHDLQuan>")
        raw = VAT_XML.replace(b"</TTChung>", relationship + b"</TTChung>")
        raw = raw.replace(b"<SLuong>2", b"<SLuong>-2").replace(b">100000<", b">-100000<")
        raw = raw.replace(b">10000<", b">-10000<").replace(b">110000<", b">-110000<")
        _, invoice = parse_invoice(raw)
        self.assertEqual(invoice["relationship"]["kind"], "adjustment")
        self.assertEqual(normalized_invoice(invoice)["header"]["total"], "-110000")
        self.assertEqual(xml_financial_warnings(invoice), [])
        self.assertEqual(invoice_warnings(invoice), ["Verify the related invoice before using it in accounting totals."])

    def test_conservatively_recognizes_invoice_relationship(self):
        relationship = (b"<TTHDLQuan><TCHDon>1</TCHDon><KHMSHDCLQuan>1</KHMSHDCLQuan>"
                        b"<KHHDCLQuan>C26DEMO</KHHDCLQuan><SHDCLQuan>0000111</SHDCLQuan>"
                        b"<NLHDCLQuan>2026-11-24</NLHDCLQuan><MSTCLQuan>0000000012</MSTCLQuan></TTHDLQuan>")
        raw = VAT_XML.replace(b"</TTChung>", relationship + b"</TTChung>")
        _, invoice = parse_invoice(raw)
        self.assertEqual(invoice["relationship"]["kind"], "replacement")
        self.assertEqual(invoice["relationship"]["related_number"], "0000111")
        self.assertEqual(invoice["relationship"]["related_seller_tax_code"], "0000000012")
        self.assertEqual(invoice["source_fields"]["relationship"]["related_date"]["path"],
                         "/HDon/DLHDon/TTChung/TTHDLQuan/NLHDCLQuan")
        self.assertIn("Verify the related invoice before using it in accounting totals.", invoice_warnings(invoice))
        _, multi = parse_invoice(raw.replace(b"<TCHDon>1", b"<TCHDon>3"))
        self.assertEqual(multi["relationship"]["kind"], "unknown")
        self.assertIn("Review the type of invoice relationship recorded in the XML.", invoice_warnings(multi))
