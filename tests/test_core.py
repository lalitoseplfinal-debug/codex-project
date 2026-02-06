import pandas as pd

from purchase_analyzer.core import AnalysisConfig, analyze_purchases, standardize_columns


def test_standardize_columns_fills_total_cost():
    df = pd.DataFrame(
        {
            "Vendor": ["A"],
            "Category": ["Office"],
            "Item": ["Paper"],
            "Qty": [2],
            "Unit Price": [5.0],
        }
    )
    standardized = standardize_columns(df)
    assert standardized["total_cost"].iloc[0] == 10.0


def test_analyze_purchases_summary():
    df = pd.DataFrame(
        {
            "vendor": ["A", "A", "B"],
            "category": ["Office", "Office", "IT"],
            "item": ["Paper", "Ink", "Laptop"],
            "quantity": [2, 1, 1],
            "unit_cost": [5.0, 20.0, 900.0],
            "total_cost": [10.0, 20.0, 900.0],
        }
    )
    results = analyze_purchases(df, AnalysisConfig())
    assert results.total_transactions == 3
    assert results.total_vendors == 2
