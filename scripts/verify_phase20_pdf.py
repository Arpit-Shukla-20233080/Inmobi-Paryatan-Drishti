"""Verify and render the original portfolio PDF downloaded by the Phase 20 browser test."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import A4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path)
    parser.add_argument("--image",type=Path,required=True)
    args = parser.parse_args()
    with pymupdf.open(args.pdf) as document:
        assert len(document)==1
        page = document[0]
        assert (abs(page.rect.width-A4[0])<0.1 and abs(page.rect.height-A4[1])<0.1)
        text = page.get_text()
        required = ("Weekly Project Review Brief","Synthetic demonstration data","INR 8.32 crore","INR 5.87 crore",
                    "INR 2.45 crore","70.55%","VAR-07-M2","VAR-05-M1","6 days remaining","14 days remaining",
                    "BUN-01-M1 milestone physical progress 25%","Stored materials block the ramp approach.",
                    "register.csv | data row 7","VAR-07_inspection.pdf | page 2","Approved in local demo","self-declared")
        assert all(value in text for value in required),[value for value in required if value not in text]
        assert "NOT APPROVED" not in text
        spans = [span for block in page.get_text("dict")["blocks"] if block["type"]==0
                 for line in block["lines"] for span in line["spans"] if span["text"].strip()]
        for span in spans:
            x0,y0,x1,y1 = span["bbox"]
            assert x0>=30 and y0>=24 and x1<=page.rect.width-30 and y1<=page.rect.height-24
            assert span["size"]>=9
        page.get_pixmap(matrix=pymupdf.Matrix(1.65,1.65),alpha=False).save(args.image)
        with args.pdf.open("rb") as stream:
            checksum = file_digest(stream,"sha256").hexdigest()
        print(json.dumps({"pages":len(document),"width_pt":page.rect.width,"height_pt":page.rect.height,
                          "bytes":args.pdf.stat().st_size,"sha256":checksum,"smallest_font_pt":min(s["size"] for s in spans)}))


if __name__=="__main__":
    main()
