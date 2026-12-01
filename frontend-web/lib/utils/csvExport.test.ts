import { describe, it, expect } from "vitest";
import { buildReportCsv } from "./csvExport";

describe("buildReportCsv", () => {
  it("escapes RFC-4180 commas and quotes cleanly for shrinkage rows", () => {
    const csv = buildReportCsv("shrinkage", {
      items: [
        {
          id_articulo: "ART-1",
          des_articulo: 'Ibuprofeno "400mg", Caja x 20',
          cantidad_mermada: 3,
          pcio_com_siva: 100.5,
          tasa_iva_aplicada: 0,
          monto_merma_valorizado: 301.5,
        },
      ],
    });
    const lines = csv.split("\r\n");
    expect(lines[0]).toBe(
      "id_articulo,des_articulo,cantidad_mermada,pcio_com_siva,tasa_iva_aplicada,monto_merma_valorizado"
    );
    expect(lines[1]).toBe(
      'ART-1,"Ibuprofeno ""400mg"", Caja x 20",3,100.5,0,301.5'
    );
  });

  it("serializes net_balance daily ledger rows", () => {
    const csv = buildReportCsv("net_balance", {
      items: [
        {
          fecha: "2026-12-01",
          total_altas: 500,
          total_mermas: 120,
          variacion_patrimonial_neta: 380,
        },
      ],
    });
    const lines = csv.split("\r\n");
    expect(lines[0]).toBe(
      "fecha,total_altas,total_mermas,variacion_patrimonial_neta"
    );
    expect(lines[1]).toBe("2026-12-01,500,120,380");
  });
});
