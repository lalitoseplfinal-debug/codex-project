from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import math
from pathlib import Path
from typing import Iterable

import pandas as pd


COLUMN_SYNONYMS = {
    "date": {"date", "transaction date", "purchase date"},
    "vendor": {"vendor", "supplier", "merchant"},
    "category": {"category", "department", "group"},
    "item": {"item", "product", "description", "sku"},
    "quantity": {"quantity", "qty", "units"},
    "unit_cost": {"unit cost", "unit price", "price"},
    "total_cost": {"total cost", "line total", "amount", "total"},
}

REQUIRED_COLUMNS = {"vendor", "category", "item", "quantity", "unit_cost"}


@dataclasses.dataclass
class AnalysisConfig:
    min_variance_transactions: int = 4
    small_purchase_threshold: float = 200.0
    consolidation_min_count: int = 5


@dataclasses.dataclass
class AnalysisResults:
    total_spend: float
    total_transactions: int
    total_vendors: int
    total_categories: int
    vendor_spend: pd.DataFrame
    category_spend: pd.DataFrame
    item_variance: pd.DataFrame
    consolidation_opportunities: pd.DataFrame
    monthly_spend: pd.DataFrame
    notes: list[str]


def _normalize_column(name: str) -> str:
    return " ".join(name.strip().lower().replace("_", " ").split())


def standardize_columns(df: pd.DataFrame) -> pd.DataFrame:
    normalized = {_normalize_column(col): col for col in df.columns}
    rename_map: dict[str, str] = {}
    for canonical, options in COLUMN_SYNONYMS.items():
        for option in options:
            if option in normalized:
                rename_map[normalized[option]] = canonical
                break
    df = df.rename(columns=rename_map)
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(
            "Missing required columns: " + ", ".join(sorted(missing))
        )
    if "total_cost" not in df.columns:
        df["total_cost"] = df["quantity"].astype(float) * df["unit_cost"].astype(float)
    return df


def load_purchase_data(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    df = standardize_columns(df)
    df = df.copy()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_cost"] = pd.to_numeric(df["unit_cost"], errors="coerce")
    df["total_cost"] = pd.to_numeric(df["total_cost"], errors="coerce")
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
    return df.dropna(subset=["quantity", "unit_cost", "total_cost"])


def _summarize_spend(df: pd.DataFrame, group_cols: Iterable[str]) -> pd.DataFrame:
    summary = (
        df.groupby(list(group_cols), dropna=False)["total_cost"]
        .sum()
        .reset_index()
        .sort_values("total_cost", ascending=False)
    )
    summary["share"] = summary["total_cost"] / summary["total_cost"].sum()
    return summary


def _item_price_variance(df: pd.DataFrame, config: AnalysisConfig) -> pd.DataFrame:
    grouped = (
        df.groupby(["item", "vendor"], dropna=False)
        .agg(
            transactions=("total_cost", "count"),
            total_quantity=("quantity", "sum"),
            avg_unit_cost=("unit_cost", "mean"),
            min_unit_cost=("unit_cost", "min"),
            max_unit_cost=("unit_cost", "max"),
        )
        .reset_index()
    )
    grouped = grouped[grouped["transactions"] >= config.min_variance_transactions]
    grouped["potential_savings"] = (
        (grouped["avg_unit_cost"] - grouped["min_unit_cost"]) * grouped["total_quantity"]
    ).clip(lower=0)
    grouped = grouped.sort_values("potential_savings", ascending=False)
    return grouped


def _consolidation_opportunities(df: pd.DataFrame, config: AnalysisConfig) -> pd.DataFrame:
    small = df[df["total_cost"] <= config.small_purchase_threshold]
    grouped = (
        small.groupby(["vendor", "category"], dropna=False)
        .agg(
            small_purchases=("total_cost", "count"),
            small_spend=("total_cost", "sum"),
            avg_small_purchase=("total_cost", "mean"),
        )
        .reset_index()
    )
    grouped = grouped[grouped["small_purchases"] >= config.consolidation_min_count]
    grouped = grouped.sort_values("small_spend", ascending=False)
    return grouped


def _monthly_spend(df: pd.DataFrame) -> pd.DataFrame:
    if "date" not in df.columns:
        return pd.DataFrame(columns=["month", "total_cost"])
    monthly = df.copy()
    monthly["month"] = monthly["date"].dt.to_period("M").astype(str)
    return (
        monthly.groupby("month")["total_cost"]
        .sum()
        .reset_index()
        .sort_values("month")
    )


def analyze_purchases(df: pd.DataFrame, config: AnalysisConfig) -> AnalysisResults:
    notes: list[str] = []
    if "date" not in df.columns:
        notes.append("No date column found; monthly trend analysis skipped.")

    vendor_spend = _summarize_spend(df, ["vendor"])
    category_spend = _summarize_spend(df, ["category"])
    item_variance = _item_price_variance(df, config)
    consolidation = _consolidation_opportunities(df, config)
    monthly_spend = _monthly_spend(df)

    return AnalysisResults(
        total_spend=float(df["total_cost"].sum()),
        total_transactions=int(df.shape[0]),
        total_vendors=int(df["vendor"].nunique(dropna=True)),
        total_categories=int(df["category"].nunique(dropna=True)),
        vendor_spend=vendor_spend,
        category_spend=category_spend,
        item_variance=item_variance,
        consolidation_opportunities=consolidation,
        monthly_spend=monthly_spend,
        notes=notes,
    )


def _format_currency(value: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "-"
    return f"${value:,.2f}"


def _markdown_table(df: pd.DataFrame, columns: list[str], formatters: dict[str, str]) -> str:
    if df.empty:
        return "_No data available._\n"

    lines = []
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join(["---"] * len(columns)) + " |"
    lines.extend([header, separator])

    for _, row in df.iterrows():
        cells = []
        for col in columns:
            value = row[col]
            if col in formatters:
                formatter = formatters[col]
                if formatter == "currency":
                    cells.append(_format_currency(float(value)))
                elif formatter == "percent":
                    cells.append(f"{float(value) * 100:.1f}%")
                else:
                    cells.append(str(value))
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def generate_report(results: AnalysisResults, output_path: Path) -> None:
    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    summary_lines = [
        "# Purchase Cost-Saving Report",
        "",
        f"_Generated: {timestamp}_",
        "",
        "## Executive Summary",
        f"- Total spend: {_format_currency(results.total_spend)}",
        f"- Transactions analyzed: {results.total_transactions}",
        f"- Vendors: {results.total_vendors}",
        f"- Categories: {results.total_categories}",
        "",
    ]

    if results.notes:
        summary_lines.append("**Notes:**")
        for note in results.notes:
            summary_lines.append(f"- {note}")
        summary_lines.append("")

    summary_lines.append("## Top Vendors by Spend")
    summary_lines.append(
        _markdown_table(
            results.vendor_spend.head(10),
            ["vendor", "total_cost", "share"],
            {"total_cost": "currency", "share": "percent"},
        )
    )

    summary_lines.append("## Top Categories by Spend")
    summary_lines.append(
        _markdown_table(
            results.category_spend.head(10),
            ["category", "total_cost", "share"],
            {"total_cost": "currency", "share": "percent"},
        )
    )

    summary_lines.append("## Price Variance Opportunities")
    summary_lines.append(
        _markdown_table(
            results.item_variance.head(10),
            [
                "item",
                "vendor",
                "transactions",
                "total_quantity",
                "avg_unit_cost",
                "min_unit_cost",
                "max_unit_cost",
                "potential_savings",
            ],
            {
                "avg_unit_cost": "currency",
                "min_unit_cost": "currency",
                "max_unit_cost": "currency",
                "potential_savings": "currency",
            },
        )
    )

    summary_lines.append("## Consolidation Opportunities")
    summary_lines.append(
        _markdown_table(
            results.consolidation_opportunities.head(10),
            ["vendor", "category", "small_purchases", "small_spend", "avg_small_purchase"],
            {
                "small_spend": "currency",
                "avg_small_purchase": "currency",
            },
        )
    )

    if not results.monthly_spend.empty:
        summary_lines.append("## Monthly Spend Trend")
        summary_lines.append(
            _markdown_table(
                results.monthly_spend,
                ["month", "total_cost"],
                {"total_cost": "currency"},
            )
        )

    output_path.write_text("\n".join(summary_lines), encoding="utf-8")


def export_analysis(results: AnalysisResults, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    results.vendor_spend.to_csv(output_dir / "vendor_spend.csv", index=False)
    results.category_spend.to_csv(output_dir / "category_spend.csv", index=False)
    results.item_variance.to_csv(output_dir / "item_variance.csv", index=False)
    results.consolidation_opportunities.to_csv(
        output_dir / "consolidation_opportunities.csv", index=False
    )
    results.monthly_spend.to_csv(output_dir / "monthly_spend.csv", index=False)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze purchase data from Excel and generate cost-saving reports."
    )
    parser.add_argument("--input", required=True, help="Path to Excel file to analyze.")
    parser.add_argument(
        "--output",
        default="purchase_report.md",
        help="Path for the Markdown report.",
    )
    parser.add_argument(
        "--output-dir",
        default="report_outputs",
        help="Directory for detailed CSV outputs.",
    )
    parser.add_argument(
        "--min-variance-transactions",
        type=int,
        default=AnalysisConfig.min_variance_transactions,
        help="Minimum transactions before variance is evaluated.",
    )
    parser.add_argument(
        "--small-purchase-threshold",
        type=float,
        default=AnalysisConfig.small_purchase_threshold,
        help="Max spend considered a small purchase.",
    )
    parser.add_argument(
        "--consolidation-min-count",
        type=int,
        default=AnalysisConfig.consolidation_min_count,
        help="Minimum small purchases before flagging consolidation.",
    )
    return parser


def run_from_cli(args: list[str] | None = None) -> None:
    parser = build_arg_parser()
    parsed = parser.parse_args(args)

    config = AnalysisConfig(
        min_variance_transactions=parsed.min_variance_transactions,
        small_purchase_threshold=parsed.small_purchase_threshold,
        consolidation_min_count=parsed.consolidation_min_count,
    )

    df = load_purchase_data(Path(parsed.input))
    results = analyze_purchases(df, config)
    output_path = Path(parsed.output)
    generate_report(results, output_path)
    export_analysis(results, Path(parsed.output_dir))

    print(f"Report written to {output_path}")
    print(f"Detailed outputs written to {parsed.output_dir}")
