# codex-project

## Purchase Analyzer Tool

This repository contains a Python CLI tool that analyzes purchase data from Excel files and generates cost-saving reports.

### Expected columns

The analyzer looks for these columns (case-insensitive, with synonyms):

- Date (optional): `date`, `transaction date`, `purchase date`
- Vendor: `vendor`, `supplier`, `merchant`
- Category: `category`, `department`, `group`
- Item: `item`, `product`, `description`, `sku`
- Quantity: `quantity`, `qty`, `units`
- Unit cost: `unit cost`, `unit price`, `price`
- Total cost (optional): `total cost`, `line total`, `amount`, `total`

If `total cost` is not present, it is computed as `quantity * unit cost`.

### Usage

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Run the analyzer:

```bash
python -m purchase_analyzer --input path/to/purchases.xlsx
```

Optional arguments:

```bash
python -m purchase_analyzer \
  --input path/to/purchases.xlsx \
  --output purchase_report.md \
  --output-dir report_outputs \
  --min-variance-transactions 4 \
  --small-purchase-threshold 200 \
  --consolidation-min-count 5
```

### Outputs

- `purchase_report.md`: Executive summary plus top vendors, categories, and savings opportunities.
- `report_outputs/`: CSV exports for vendor spend, category spend, price variance, consolidation, and monthly trends.
