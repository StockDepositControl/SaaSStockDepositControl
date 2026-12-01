import type {
  ApiDailyInventoryBalanceResponse,
  ApiGoodsReceivedReportResponse,
  ApiShrinkageReportResponse,
} from "../types/api";

function escapeCsvField(value: unknown): string {
  if (value === null || value === undefined) return "";
  const str = String(value);
  if (str.includes('"') || str.includes(",") || str.includes("\n") || str.includes("\r")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function toCsv(headers: string[], rows: Record<string, unknown>[]): string {
  const headerLine = headers.map(escapeCsvField).join(",");
  const dataLines = rows.map((row) =>
    headers.map((key) => escapeCsvField(row[key])).join(",")
  );
  return [headerLine, ...dataLines].join("\r\n");
}

export function buildReportCsv(activeTab: string, reportData: unknown): string {
  if (
    activeTab === "shrinkage" &&
    reportData &&
    typeof reportData === "object" &&
    "line_items" in reportData
  ) {
    const items =
      ((reportData as ApiShrinkageReportResponse).line_items as unknown as Record<
        string,
        unknown
      >[]) ?? [];
    return toCsv(
      [
        "article_code",
        "des_articulo",
        "des_familia",
        "total_quantity",
        "pcio_com_siva",
        "vat_rate",
        "total_unit_cost",
        "total_financial_loss",
      ],
      items
    );
  }

  if (
    activeTab === "goods_received" &&
    reportData &&
    typeof reportData === "object" &&
    "line_items" in reportData
  ) {
    const items =
      ((reportData as ApiGoodsReceivedReportResponse).line_items as unknown as Record<
        string,
        unknown
      >[]) ?? [];
    return toCsv(
      [
        "article_code",
        "des_articulo",
        "des_familia",
        "quantity_added",
        "pcio_com_siva",
        "vat_rate",
        "total_unit_cost",
        "capital_inyectado",
      ],
      items
    );
  }

  if (
    activeTab === "net_balance" &&
    reportData &&
    typeof reportData === "object" &&
    "daily_summaries" in reportData
  ) {
    const items =
      ((reportData as ApiDailyInventoryBalanceResponse)
        .daily_summaries as unknown as Record<string, unknown>[]) ?? [];
    return toCsv(
      [
        "report_date",
        "total_audit_articles",
        "total_processed_units",
        "total_addition_units",
        "total_shrinkage_units",
        "total_addition_value",
        "total_shrinkage_value",
        "net_patrimonial_variation",
      ],
      items
    );
  }

  const rows = Array.isArray(reportData) ? (reportData as Record<string, unknown>[]) : [];
  return toCsv(
    [
      "scan_timestamp",
      "id_articulo",
      "des_articulo",
      "stock_real",
      "stock_fisico_contado",
      "delta_stock",
      "tipo_accion",
    ],
    rows
  );
}
