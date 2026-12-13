# Database schema

```mermaid
erDiagram
    documents ||--o{ pages : has
    documents ||--o{ invoices : contains
    documents ||--o{ chunks : "indexed as"
    documents ||--o{ jobs : "processing history"
    invoices ||--o{ line_items : has
    invoices ||--o{ validation_issues : has
    invoices ||--o{ corrections : has
    invoices ||--o{ cross_checks : "compared in"

    documents {
        uuid id PK
        text filename
        text file_type "pdf|image|xlsx|xls|csv"
        text sha256 UK "duplicate upload detection"
        text storage_path
        int page_count
        enum status "queued|processing|completed|needs_review|failed"
        float progress
        text error
    }
    pages {
        int id PK
        uuid document_id FK
        int page_no
        text sheet_name
        text text
        text method "text_layer|ocr|vision|spreadsheet"
        float ocr_confidence
        tsvector tsv "generated, GIN index"
    }
    invoices {
        uuid id PK
        uuid document_id FK
        text source "llm|spreadsheet"
        int page_start
        int page_end
        text sheet_name
        int row_index
        text invoice_number
        text invoice_number_norm "indexed, for matching"
        text invoice_date
        text supplier_name
        text customer_name
        numeric subtotal
        numeric tax
        numeric total
        text currency
        jsonb field_confidence
        jsonb raw_extraction
        bool needs_review
    }
    line_items {
        int id PK
        uuid invoice_id FK
        int position
        text description
        numeric quantity
        numeric unit_price
        numeric amount
    }
    validation_issues {
        int id PK
        uuid invoice_id FK
        text rule
        text severity "error|warning"
        text field
        text message
        bool resolved
    }
    corrections {
        int id PK
        uuid invoice_id FK
        text field
        text old_value
        text new_value
        text source "user|agent"
        text evidence
        text status "pending|applied|rejected"
    }
    cross_checks {
        uuid id PK
        uuid invoice_a_id FK
        uuid invoice_b_id FK
        text status "queued|match|mismatch|inconclusive|failed"
        jsonb diffs
        text agent_summary
        float cost_usd
    }
    jobs {
        int id PK
        uuid document_id FK
        text kind
        text stage
        text status
        int attempt
        text error
        int duration_ms
    }
    chunks {
        int id PK
        uuid document_id FK
        int page_no
        text text
        vector embedding "384 dims, HNSW cosine"
    }
```

Money is `NUMERIC(18,4)` and handled as `Decimal` in Python, never as float, so validation is exact.
`invoice_date` is stored as the ISO string the extractor returned (or null) instead of being coerced.
