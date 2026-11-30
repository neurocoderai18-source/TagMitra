import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fleet"))
from ocr import document_bytes, parse_lines


class OCRParserTest(unittest.TestCase):
    def test_textract_lines_become_reviewable_rows(self):
        rows = parse_lines([
            "NETC FASTag debit at Kherki Daula Toll ₹155 on 2026-11-14 14:32:00",
            "Balance ₹2000",
        ])
        self.assertEqual(rows, [{"transaction_id": "OCR-1", "plazaName": "Kherki Daula", "amount": "155",
                                 "timestamp": "2026-11-14 14:32:00+05:30", "source": "textract"}])

    def test_recognises_supported_private_evidence_format(self):
        import base64
        encoded = base64.b64encode(b"%PDF-1.4 " + b"sample " * 20).decode()
        raw, mime, extension = document_bytes(encoded)
        self.assertEqual((raw, mime, extension), (b"%PDF-1.4 " + b"sample " * 20, "application/pdf", "pdf"))


if __name__ == "__main__":
    unittest.main()
