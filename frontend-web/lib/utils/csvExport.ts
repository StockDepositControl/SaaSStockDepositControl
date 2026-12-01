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
  if (activeTab === "shrinkage" && reportData && typeof reportData === "object") {
    const items = ((reportData as { items?: Record<string, unknown>[] }).items) ?? [];
    return toCsv(
      [
        "id_articulo",
        "des_articulo",
        "cantidad_mermada",
        "pcio_com_siva",
        "tasa_iva_aplicada",
        "monto_merma_valorizado",
      ],
      items
    );
  }

  if (activeTab === "goods_received" && reportData && typeof reportData === "object") {
    const items = ((reportData as { items?: Record<string, unknown>[] }).items) ?? [];
    return toCsv(
      [
        "id_articulo",
        "des_articulo",
        "cantidad_ingresada",
        "pcio_com_siva",
        "tasa_iva_aplicada",
        "capital_inyectado",
      ],
      items
    );
  }

  if (activeTab === "net_balance" && reportData && typeof reportData === "object") {
    const items = ((reportData as { items?: Record<string, unknown>[] }).items) ?? [];
    return toCsv(
      [
        "fecha",
        "total_altas",
        "total_mermas",
        "variacion_patrimonial_neta",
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
