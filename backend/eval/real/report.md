# Real-world test (public sample files)

13 files from public datasets (Hugging Face philschmid/pdf-samples and AyoubChLin/CompanyDocuments, GitHub zzzDavid/ICDAR-2019-SROIE), uploaded together through the API with 2 workers, OAuth auth, model claude-opus-5-5.

- Files processed: 13, failed: 0
- Wall-clock time for all 13 (parallel): see run log; per-file pipeline time mean 8.8 s, median 6.4 s, max 17.7 s
- Needs review: 7, done: 6

| File | Type | Pages | Read by | Seconds | Invoices | Extracted (supplier, total) | Status |
|---|---|---|---|---|---|---|---|
| company_invoice_10248.pdf | pdf | 1 | text_layer | 6.0 | 1 | — 440.0000 | needs_review |
| company_invoice_10249.pdf | pdf | 1 | text_layer | 4.9 | 1 | — 1863.4000 | needs_review |
| company_invoice_10250.pdf | pdf | 1 | text_layer | 5.5 | 1 | — 1813.0000 | needs_review |
| company_invoice_10251.pdf | pdf | 1 | text_layer | 9.2 | 1 | — 670.8000 | needs_review |
| hf_invoice.pdf | pdf | 1 | ocr | 11.4 | 1 | Williams LLC 544.4600 USD | needs_review |
| hf_invoice_with_scribbles.pdf | pdf | 1 | vision | 17.7 | 1 | SIMEDIC 1350.0000 USD | completed |
| receipt_000.jpg | image | 1 | ocr | 6.3 | 1 | BOOK TA .K (TAMAN DAYA) SDN BHD 9.0000 MYR | needs_review |
| receipt_001.jpg | image | 1 | ocr | 6.4 | 1 | INDAH GIFT & HOME DECO 60.3000 MYR | needs_review |
| receipt_002.jpg | image | 1 | ocr | 7.4 | 1 | MR D.I.Y. (JOHOR) SDN BHD 33.9000 MYR | completed |
| receipt_003.jpg | image | 1 | ocr | 6.0 | 1 | YONGFATT ENTERPRISE 80.9000 MYR | completed |
| receipt_004.png | image | 1 | vision | 15.1 | 1 | MR D.I.Y. (M) SDN BHD 30.9000 MYR | completed |
| receipt_007.jpg | image | 1 | ocr | 6.3 | 1 | S.H.H. MOTOR ( SUNGAI RENGIT ) SDN. BHD. 20.0000 MYR | completed |
| receipts_005_006.tiff | image | 2 | ocr | 11.9 | 2 | ABC HO TRADING 31.0000 MYR; SOON HUAT MACHINERY ENTERPRISE 327.0000 MYR | completed |

## Why files went to review

- **company_invoice_10248.pdf**: Supplier is missing
- **company_invoice_10249.pdf**: Supplier is missing
- **company_invoice_10250.pdf**: Supplier is missing
- **company_invoice_10251.pdf**: Supplier is missing
- **hf_invoice.pdf**: Currency was hard to read. Please check it
- **receipt_000.jpg**: Supplier was hard to read. Please check it
- **receipt_001.jpg**: Invoice number was hard to read. Please check it

## Accuracy on receipts with answer files

The 8 SROIE receipts come with the true company name, date and total.

**SROIE receipts (8): company 8/8, date 8/8, total 8/8 | overall 24/24 = 100%**

Before sending page images to Claude alongside the OCR text, the same receipts scored 17/24 (71%): OCR misread shop names and one total, and day-first dates were left empty.

The 4 CompanyDocuments invoices go to review because the documents genuinely show no supplier: the system leaves the field empty instead of inventing one.
