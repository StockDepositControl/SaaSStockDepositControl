// @vitest-environment jsdom
import { describe, it, expect, beforeEach, vi } from "vitest";
import { ApiDataClient } from "./ApiDataClient";
import { HttpClient } from "./httpClient";
import { UserRole, DashboardKPIsAdmin } from "../types/domain";

describe("ApiDataClient", () => {
  let mockHttp: HttpClient;
  let client: ApiDataClient;

  beforeEach(() => {
    window.localStorage.clear();
    mockHttp = new HttpClient("http://localhost:8000");
    client = new ApiDataClient(mockHttp);
    vi.restoreAllMocks();
  });

  it("login authenticates with username, saves token, and returns user", async () => {
    // Payload: {"sub":"admin","username":"admin","role":"administrador","tenant_id":1,"branch_id":1,"user_id":10,"exp":253402300799}
    const token =
      "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." +
      "eyJzdWIiOiJhZG1pbiIsInVzZXJuYW1lIjoiYWRtaW4iLCJyb2xlIjoiYWRtaW5pc3RyYWRvciIsInRlbmFudF9pZCI6MSwiYnJhbmNoX2lkIjoxLCJ1c2VyX2lkIjoxMCwiZXhwIjoyNTM0MDIzMDA3OTl9." +
      "signature";

    const postSpy = vi.spyOn(mockHttp, "post").mockResolvedValue({
      access_token: token,
      token_type: "bearer",
    });

    const user = await client.login("admin", "password123");

    expect(postSpy).toHaveBeenCalledWith("/api/v1/auth/login", {
      username: "admin",
      password: "password123",
    });
    expect(user.username).toBe("admin");
    expect(user.role).toBe(UserRole.ADMINISTRADOR);
  });

  it("register posts to /api/v1/auth/register and returns pending auditor", async () => {
    const postSpy = vi.spyOn(mockHttp, "post").mockResolvedValue({
      user_id: 40,
      username: "jdoe",
      roles: ["auditor"],
      is_active: false,
      branch_id: null,
      message: "Pending activation",
    });

    const res = await client.register({
      username: "jdoe",
      password: "Password123",
      confirm_password: "Password123",
    });

    expect(postSpy).toHaveBeenCalledWith("/api/v1/auth/register", {
      username: "jdoe",
      password: "Password123",
      confirm_password: "Password123",
    });
    expect(res.username).toBe("jdoe");
    expect(res.is_active).toBe(false);
    expect(res.roles).toEqual([UserRole.AUDITOR]);
  });

  it("updateProfileCredentials refreshes localStorage token and returns updated user", async () => {
    const refreshedToken =
      "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." +
      "eyJzdWIiOiJqZG9lX25ldyIsInVzZXJuYW1lIjoiamRvZV9uZXciLCJyb2xlIjoiYXVkaXRvciIsInRlbmFudF9pZCI6MSwiYnJhbmNoX2lkIjoyLCJ1c2VyX2lkIjo0MCwiZXhwIjoyNTM0MDIzMDA3OTl9." +
      "signature";

    const patchSpy = vi.spyOn(mockHttp, "patch").mockResolvedValue({
      profile: {
        user_id: 40,
        tenant_id: 1,
        username: "jdoe_new",
        first_name: null,
        last_name: null,
        email: null,
        branch_id: 2,
        is_active: true,
        roles: ["auditor"],
      },
      access_token: refreshedToken,
      token_type: "bearer",
    });

    const updated = await client.updateProfileCredentials({
      current_password: "OldPassword1",
      username: "jdoe_new",
    });

    expect(patchSpy).toHaveBeenCalledWith("/api/v1/profile/credentials", {
      current_password: "OldPassword1",
      username: "jdoe_new",
    });
    expect(updated.username).toBe("jdoe_new");
    expect(window.localStorage.getItem("auth_token")).toBe(refreshedToken);
  });

  it("updateUserBranch and getBranches call backend endpoints", async () => {
    const patchSpy = vi.spyOn(mockHttp, "patch").mockResolvedValue({
      user_id: 40,
      tenant_id: 1,
      username: "jdoe",
      first_name: null,
      last_name: null,
      email: null,
      branch_id: 3,
      is_active: false,
      roles: ["auditor"],
    });
    const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue([
      { id_branch: 1, tenant_id: 1, description: "Sucursal Centro" },
      { id_branch: 3, tenant_id: 1, description: "Sucursal Norte" },
    ]);

    const branches = await client.getBranches(1);
    expect(getSpy).toHaveBeenCalledWith("/api/v1/branches/tenant/1");
    expect(branches).toHaveLength(2);

    const updated = await client.updateUserBranch(40, 3);
    expect(patchSpy).toHaveBeenCalledWith("/api/v1/users/40/branch", {
      branch_id: 3,
    });
    expect(updated.branch_id).toBe(3);
  });

  it("getArticulos fetches from /api/v1/articles and maps articles", async () => {
    const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue({
      items: [
        {
          id_articulo: "ART-1",
          des_articulo: "Paracetamol 500mg",
          stock_real: 200,
          fue_auditado: false,
          pcio_com_siva: "150.00",
        },
      ],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
    });

    // When role is AUDITOR, pcio_com_siva is omitted
    const articlesAuditor = await client.getArticulos(UserRole.AUDITOR);
    expect(articlesAuditor.length).toBe(1);
    expect(articlesAuditor[0].id_articulo).toBe("ART-1");
    expect("pcio_com_siva" in articlesAuditor[0]).toBe(false);

    // When role is ADMINISTRADOR, pcio_com_siva is present
    const articlesAdmin = await client.getArticulos(UserRole.ADMINISTRADOR);
    expect(articlesAdmin.length).toBe(1);
    expect("pcio_com_siva" in articlesAdmin[0]).toBe(true);
  });

  it("registerAudit posts to /api/v1/stock/audit and maps domain result", async () => {
    const postSpy = vi.spyOn(mockHttp, "post").mockResolvedValue({
      client_uuid: "uuid-999",
      id_articulo: "ART-1",
      stock_real: 200,
      stock_fisico_contado: 195,
      delta_stock: -5,
      tipo_accion: "Baja",
      cantidad_afectada: 5,
      audit_quantity: 195,
      monto_valorizado: "750.00",
      audit_id: 1,
    });

    const result = await client.registerAudit({
      id_articulo: "ART-1",
      stock_fisico_contado: 195,
      observation: "Conteo físico",
    });

    expect(postSpy).toHaveBeenCalledWith("/api/v1/stock/audit", {
      id_articulo: "ART-1",
      stock_fisico_contado: 195,
      observation: "Conteo físico",
    });
    expect(result.id_articulo).toBe("ART-1");
    expect(result.delta_stock).toBe(-5);
    expect(result.monto_valorizado).toBe(750);

    const logs = await client.getAuditLog();
    expect(logs.length).toBe(1);
    expect(logs[0].client_uuid).toBe("uuid-999");
  });

  it("registerAudit extracts branch_id from JWT token claims and omits hardcoded deposit", async () => {
    const token =
      "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." +
      "eyJzdWIiOiJhdWRpdG9yQGV4YW1wbGUuY29tIiwicm9sZSI6ImF1ZGl0b3IiLCJ0ZW5hbnRfaWQiOjEsImJyYW5jaF9pZCI6MiwiZXhwIjoyNTM0MDIzMDA3OTl9." +
      "signature";
    window.localStorage.setItem("auth_token", token);

    const postSpy = vi.spyOn(mockHttp, "post").mockResolvedValue({
      client_uuid: "uuid-100",
      id_articulo: "ART-1",
      stock_real: 200,
      stock_fisico_contado: 200,
      delta_stock: 0,
      tipo_accion: "Sin Acción",
      cantidad_afectada: 0,
      audit_quantity: 200,
      monto_valorizado: "0.00",
      audit_id: 2,
    });

    await client.registerAudit({
      id_articulo: "ART-1",
      stock_fisico_contado: 200,
    });

    expect(postSpy).toHaveBeenCalledWith("/api/v1/stock/audit", {
      id_articulo: "ART-1",
      id_sucursal: 2,
      stock_fisico_contado: 200,
      observation: null,
    });
  });

  it("registerAudit honors explicit id_sucursal and id_deposito overrides", async () => {
    const postSpy = vi.spyOn(mockHttp, "post").mockResolvedValue({
      client_uuid: "uuid-101",
      id_articulo: "ART-1",
      stock_real: 200,
      stock_fisico_contado: 210,
      delta_stock: 10,
      tipo_accion: "Alta",
      cantidad_afectada: 10,
      audit_quantity: 210,
      monto_valorizado: "1500.00",
      audit_id: 3,
    });

    await client.registerAudit({
      id_articulo: "ART-1",
      stock_fisico_contado: 210,
      id_sucursal: 3,
      id_deposito: 2,
      observation: "Recuento manual",
    });

    expect(postSpy).toHaveBeenCalledWith("/api/v1/stock/audit", {
      id_articulo: "ART-1",
      id_sucursal: 3,
      id_deposito: 2,
      stock_fisico_contado: 210,
      observation: "Recuento manual",
    });
  });

  describe("getKPIs", () => {
    const apiPayload = {
      total_articulos: 100,
      auditados: 40,
      pendientes: 60,
      porcentaje_avance: 40,
      discrepancias_alta: 3,
      discrepancias_baja: 5,
      sin_accion: 32,
      out_of_stock_count: 12,
      monto_valorizado_baja: "8900.50",
      monto_valorizado_alta: "1200.00",
    };

    it("executes exactly ONE HTTP call to /api/v1/stock/kpis", async () => {
      const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue(apiPayload);

      await client.getKPIs(UserRole.AUDITOR);

      expect(getSpy).toHaveBeenCalledTimes(1);
      expect(getSpy).toHaveBeenCalledWith("/api/v1/stock/kpis");
    });

    it("maps outOfStockCount and omits financial fields for non-admin", async () => {
      vi.spyOn(mockHttp, "get").mockResolvedValue(apiPayload);

      const kpis = await client.getKPIs(UserRole.SUPERVISOR);

      expect(kpis.outOfStockCount).toBe(12);
      expect(kpis.totalArticulos).toBe(100);
      expect(kpis.porcentajeAvance).toBe(40);
      expect("montoValorizadoBaja" in kpis).toBe(false);
      expect("montoValorizadoAlta" in kpis).toBe(false);
    });

    it("maps financial amounts for administrator", async () => {
      vi.spyOn(mockHttp, "get").mockResolvedValue(apiPayload);

      const kpis = (await client.getKPIs(UserRole.ADMINISTRADOR)) as DashboardKPIsAdmin;

      expect(kpis.outOfStockCount).toBe(12);
      expect(kpis.montoValorizadoBaja).toBe(8900.5);
      expect(kpis.montoValorizadoAlta).toBe(1200);
    });
  });

  describe("stored session validation", () => {
    const makeToken = (exp: number) => {
      const payload = btoa(
        JSON.stringify({ sub: "u@example.com", role: "auditor", user_id: 7, exp })
      );
      return `h.${payload}.s`;
    };

    beforeEach(() => {
      window.localStorage.clear();
    });

    it("returns null and purges storage when token is expired", async () => {
      window.localStorage.setItem("auth_token", makeToken(1));
      window.localStorage.setItem("auth_user", JSON.stringify({ id: "7" }));

      expect(await client.getCurrentUser()).toBeNull();
      expect(window.localStorage.getItem("auth_token")).toBeNull();
      expect(window.localStorage.getItem("auth_user")).toBeNull();
    });

    it("does not trust cached auth_user when token is missing", async () => {
      window.localStorage.setItem("auth_user", JSON.stringify({ id: "7" }));

      expect(await client.getCurrentUser()).toBeNull();
      expect(window.localStorage.getItem("auth_user")).toBeNull();
    });

    it("restores user from a valid unexpired token", async () => {
      window.localStorage.setItem("auth_token", makeToken(9999999999));

      const user = await client.getCurrentUser();
      expect(user?.email).toBe("u@example.com");
      expect(user?.role).toBe(UserRole.AUDITOR);
    });
  });

  describe("User Management endpoints", () => {
    it("getUsers fetches users from /api/v1/users and maps them", async () => {
      const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue([
        {
          user_id: 1,
          tenant_id: 1,
          first_name: "Admin",
          last_name: "User",
          email: "admin@example.com",
          branch_id: 1,
          is_active: true,
          roles: ["administrador"],
        },
        {
          user_id: 2,
          tenant_id: 1,
          first_name: "Auditor",
          last_name: "User",
          email: "auditor@example.com",
          branch_id: 1,
          is_active: false,
          roles: ["auditor"],
        },
      ]);

      const users = await client.getUsers(true);

      expect(getSpy).toHaveBeenCalledWith("/api/v1/users", {
        params: { include_inactive: true },
      });
      expect(users.length).toBe(2);
      expect(users[0].id).toBe("1");
      expect(users[0].name).toBe("Admin User");
      expect(users[0].role).toBe(UserRole.ADMINISTRADOR);
      expect(users[0].is_active).toBe(true);
      expect(users[1].id).toBe("2");
      expect(users[1].role).toBe(UserRole.AUDITOR);
      expect(users[1].is_active).toBe(false);
    });

    it("updateUserStatus issues PATCH /api/v1/users/{id}/status and returns mapped user", async () => {
      const patchSpy = vi.spyOn(mockHttp, "patch").mockResolvedValue({
        user_id: 2,
        tenant_id: 1,
        first_name: "Auditor",
        last_name: "User",
        email: "auditor@example.com",
        branch_id: 1,
        is_active: false,
        roles: ["auditor"],
      });

      const updated = await client.updateUserStatus("2", false);

      expect(patchSpy).toHaveBeenCalledWith("/api/v1/users/2/status", {
        is_active: false,
      });
      expect(updated.id).toBe("2");
      expect(updated.is_active).toBe(false);
    });

    it("updateUserRole issues PUT /api/v1/users/{id}/roles and returns mapped user", async () => {
      const putSpy = vi.spyOn(mockHttp, "put").mockResolvedValue({
        user_id: 3,
        tenant_id: 1,
        first_name: "Staff",
        last_name: "Member",
        email: "staff@example.com",
        branch_id: 1,
        is_active: true,
        roles: ["supervisor"],
      });

      const updated = await client.updateUserRole("3", UserRole.SUPERVISOR);

      expect(putSpy).toHaveBeenCalledWith("/api/v1/users/3/roles", {
        roles: [UserRole.SUPERVISOR],
      });
      expect(updated.id).toBe("3");
      expect(updated.role).toBe(UserRole.SUPERVISOR);
    });
  });

  describe("getPaginatedArticles", () => {
    const pageResponse = {
      items: [
        {
          id_articulo: "ART-00101",
          des_articulo: "ART Shampoo",
          stock_real: 10,
          fue_auditado: false,
          pcio_com_siva: "99.50",
        },
      ],
      total: 500,
      page: 11,
      limit: 10,
      pages: 50,
    };

    it("serializes query params and returns pagination metadata", async () => {
      const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue(pageResponse);

      const result = await client.getPaginatedArticles(
        { page: 11, limit: 10, search: "ART", id_familia: "02", fue_auditado: false },
        UserRole.AUDITOR
      );

      expect(getSpy).toHaveBeenCalledWith("/api/v1/articles", {
        params: { page: 11, limit: 10, search: "ART", id_familia: "02", fue_auditado: false },
      });
      expect(result.total).toBe(500);
      expect(result.page).toBe(11);
      expect(result.limit).toBe(10);
      expect(result.pages).toBe(50);
      expect(result.items[0].id_articulo).toBe("ART-00101");
      expect("pcio_com_siva" in result.items[0]).toBe(false);
    });

    it("defaults to page 1 / limit 10 and drops blank params", async () => {
      const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue(pageResponse);

      await client.getPaginatedArticles({ search: "   ", id_familia: "" }, UserRole.AUDITOR);

      expect(getSpy).toHaveBeenCalledWith("/api/v1/articles", {
        params: { page: 1, limit: 10 },
      });
    });

    it("keeps pcio_com_siva as a number for ADMINISTRADOR", async () => {
      vi.spyOn(mockHttp, "get").mockResolvedValue(pageResponse);

      const result = await client.getPaginatedArticles({ page: 11 }, UserRole.ADMINISTRADOR);

      expect((result.items[0] as { pcio_com_siva: number }).pcio_com_siva).toBe(99.5);
    });
  });

  it("getFamilies fetches /api/v1/articles/families", async () => {
    const families = [
      { id_familia: "01", des_familia: "Medicamentos" },
      { id_familia: "02", des_familia: "Perfumería" },
    ];
    const getSpy = vi.spyOn(mockHttp, "get").mockResolvedValue(families);

    const result = await client.getFamilies();

    expect(getSpy).toHaveBeenCalledWith("/api/v1/articles/families");
    expect(result).toEqual(families);
  });
});
