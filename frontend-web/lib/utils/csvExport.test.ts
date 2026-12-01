import { describe, it, expect } from "vitest";
import { buildReportCsv } from "./csvExport";
import type {
  ApiDailyInventoryBalanceResponse,
  ApiGoodsReceivedReportResponse,
  ApiShrinkageReportResponse,
} from "../types/api";

describe("buildReportCsv (real backend API contracts)", () => {
  it("escapes RFC-4180 commas and quotes for ApiShrinkageReportResponse.line_items", () => {
    const payload: ApiShrinkageReportResponse = {
      tenant_id: "1",
      start_date: "2026-12-01",
      end_date: "2026-12-01",
      default_vat_rate: "0.21",
      total_items: 1,
      total_shrinkage_units: 3,
      total_financial_erosion: "301.50",
      line_items: [
        {
          article_code: "ART-1",
          des_articulo: 'Ibuprofeno "400mg", Caja x 20',
          des_familia: "Medicamentos",
          total_quantity: 3,
          pcio_com_siva: "100.50",
          vat_rate: "0.00",
          total_unit_cost: "100.50",
          total_financial_loss: "301.50",
        },
      ],
    };

    const csv = buildReportCsv("shrinkage", payload);
    const lines = csv.split("\r\n");
    expect(lines[0]).toBe(
      "article_code,des_articulo,des_familia,total_quantity,pcio_com_siva,vat_rate,total_unit_cost,total_financial_loss"
    );
    expect(lines[1]).toBe(
      'ART-1,"Ibuprofeno ""400mg"", Caja x 20",Medicamentos,3,100.50,0.00,100.50,301.50'
    );
  });

  it("serializes ApiGoodsReceivedReportResponse.line_items", () => {
    const payload: ApiGoodsReceivedReportResponse = {
      tenant_id: "1",
      start_date: "2026-12-01",
      end_date: "2026-12-01",
      default_vat_rate: "0.21",
      total_items: 1,
      total_added_units: 10,
      total_capital_inyectado: "1210.00",
      line_items: [
        {
          article_code: "ART-2",
          des_articulo: "Alcohol 500ml",
          des_familia: "Perfumeria",
          reason: "Alta",
          quantity_added: 10,
          pcio_com_siva: "100.00",
          vat_rate: "0.21",
          total_unit_cost: "121.00",
          capital_inyectado: "1210.00",
        },
      ],
    };

    const csv = buildReportCsv("goods_received", payload);
    const lines = csv.split("\r\n");
    expect(lines[0]).toBe(
      "article_code,des_articulo,des_familia,quantity_added,pcio_com_siva,vat_rate,total_unit_cost,capital_inyectado"
    );
    expect(lines[1]).toBe("ART-2,Alcohol 500ml,Perfumeria,10,100.00,0.21,121.00,1210.00");
  });

  it("serializes ApiDailyInventoryBalanceResponse.daily_summaries", () => {
    const payload: ApiDailyInventoryBalanceResponse = {
      tenant_id: "1",
      start_date: "2026-12-01",
      end_date: "2026-12-01",
      total_days: 1,
      net_patrimonial_variation: "380.00",
      daily_summaries: [
        {
          report_date: "2026-12-01",
          total_audit_articles: 15,
          total_processed_units: 20,
          total_addition_units: 12,
          total_shrinkage_units: 8,
          total_addition_value: "500.00",
          total_shrinkage_value: "120.00",
          net_patrimonial_variation: "380.00",
        },
      ],
    };

    const csv = buildReportCsv("net_balance", payload);
    const lines = csv.split("\r\n");
    expect(lines[0]).toBe(
      "report_date,total_audit_articles,total_processed_units,total_addition_units,total_shrinkage_units,total_addition_value,total_shrinkage_value,net_patrimonial_variation"
    );
    expect(lines[1]).toBe("2026-12-01,15,20,12,8,500.00,120.00,380.00");
  });
});
