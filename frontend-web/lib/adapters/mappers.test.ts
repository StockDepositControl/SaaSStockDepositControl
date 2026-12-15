import { describe, it, expect } from "vitest";
import {
  mapArticleByRole,
  mapToArticuloPublicView,
  mapToArticuloAdminView,
  mapToDomainAuditResult,
  mapToDomainUser,
} from "./mappers";
import { UserRole, TipoAccion } from "../types/domain";
import { ApiArticuloAdminOut, ApiAuditEntryResult, ApiUserResponse } from "../types/api";

describe("mappers - RBAC Field Stripping & Conversions", () => {
  const rawAdminArticle: ApiArticuloAdminOut = {
    id_articulo: "ART-101",
    des_articulo: "Amoxicilina 500mg",
    presentacion: "Caja x 20 comp",
    id_marca: 1,
    des_marca: "Laboratorio Roemmers",
    id_familia: "FAM-MED",
    des_familia: "Medicamentos",
    id_grupo: "GRP-ANT",
    des_grupo: "Antibióticos",
    stock_real: 150,
    fue_auditado: true,
    pcio_com_siva: "4500.50",
  };

  it("should structurally exclude pcio_com_siva for AUDITOR role", () => {
    const result = mapArticleByRole(rawAdminArticle, UserRole.AUDITOR);
    expect("pcio_com_siva" in result).toBe(false);
    expect(result.id_articulo).toBe("ART-101");
    expect(result.stock_real).toBe(150);
  });

  it("should structurally exclude pcio_com_siva for SUPERVISOR role", () => {
    const result = mapArticleByRole(rawAdminArticle, UserRole.SUPERVISOR);
    expect("pcio_com_siva" in result).toBe(false);
  });

  it("should include numeric pcio_com_siva for ADMINISTRADOR role", () => {
    const result = mapArticleByRole(rawAdminArticle, UserRole.ADMINISTRADOR);
    expect("pcio_com_siva" in result).toBe(true);
    if ("pcio_com_siva" in result) {
      expect(result.pcio_com_siva).toBe(4500.5);
    }
  });

  it("mapToArticuloPublicView never outputs pcio_com_siva even if present in input", () => {
    const publicView = mapToArticuloPublicView(rawAdminArticle);
    expect("pcio_com_siva" in publicView).toBe(false);
    expect(Object.keys(publicView)).not.toContain("pcio_com_siva");
  });

  it("mapToArticuloPublicView maps audited_by from the raw API response", () => {
    const publicView = mapToArticuloPublicView({ ...rawAdminArticle, audited_by: "Carlos Auditor" });
    expect(publicView.audited_by).toBe("Carlos Auditor");
  });

  it("mapToArticuloPublicView defaults audited_by to null when absent", () => {
    const publicView = mapToArticuloPublicView(rawAdminArticle);
    expect(publicView.audited_by).toBeNull();
  });

  it("maps ApiAuditEntryResult correctly to domain AuditResult", () => {
    const apiAudit: ApiAuditEntryResult = {
      client_uuid: "uuid-1234",
      id_articulo: "ART-101",
      stock_real: 150,
      stock_fisico_contado: 140,
      delta_stock: -10,
      tipo_accion: TipoAccion.BAJA,
      cantidad_afectada: 10,
      audit_quantity: 140,
      monto_valorizado: "45005.00",
      audit_id: 42,
    };

    const domainAudit = mapToDomainAuditResult(apiAudit, "Amoxicilina 500mg", "Falta física");
    expect(domainAudit.client_uuid).toBe("uuid-1234");
    expect(domainAudit.audit_id).toBe(42);
    expect(domainAudit.delta_stock).toBe(-10);
    expect(domainAudit.monto_valorizado).toBe(45005);
    expect(domainAudit.tipo_accion).toBe(TipoAccion.BAJA);
    expect(domainAudit.observation).toBe("Falta física");
  });

  it("maps ApiUserResponse correctly to domain MockUser", () => {
    const apiUser: ApiUserResponse = {
      user_id: 15,
      tenant_id: 1,
      username: "jperez",
      first_name: "Juan",
      last_name: "Pérez",
      email: "juan@example.com",
      branch_id: 2,
      is_active: true,
      roles: ["supervisor"],
    };

    const domainUser = mapToDomainUser(apiUser);
    expect(domainUser.id).toBe("15");
    expect(domainUser.username).toBe("jperez");
    expect(domainUser.name).toBe("Juan Pérez");
    expect(domainUser.email).toBe("juan@example.com");
    expect(domainUser.role).toBe(UserRole.SUPERVISOR);
    expect(domainUser.is_active).toBe(true);
    expect(domainUser.tenant_id).toBe(1);
    expect(domainUser.branch_id).toBe(2);
  });

  it("maps self-registered user with null email and names safely using username", () => {
    const apiUser: ApiUserResponse = {
      user_id: 22,
      tenant_id: 1,
      username: "jdoe",
      first_name: null,
      last_name: null,
      email: null,
      branch_id: null,
      is_active: false,
      roles: ["auditor"],
    };

    const domainUser = mapToDomainUser(apiUser);
    expect(domainUser.username).toBe("jdoe");
    expect(domainUser.name).toBe("jdoe");
    expect(domainUser.email).toBe("");
    expect(domainUser.branch_id).toBeNull();
    expect(domainUser.is_active).toBe(false);
  });

  it("structurally excludes pcio_com_siva for ADMINISTRADOR_SISTEMA role", () => {
    const result = mapArticleByRole(rawAdminArticle, UserRole.ADMINISTRADOR_SISTEMA);
    expect("pcio_com_siva" in result).toBe(false);
  });
});

