import { DataClientPort } from "../ports/DataClientPort";
import {
  UserRole,
  ArticuloPublicView,
  ArticuloAdminView,
  AuditEntry,
  AuditResult,
  DashboardKPIsBase,
  DashboardKPIsAdmin,
  MockUser,
  CreateUserInput,
  RegisterUserInput,
  RegisterUserResult,
  UpdateProfileCredentialsInput,
  Branch,
  ArticleCatalogQuery,
  PaginatedArticlesResult,
  ArticleFamily,
} from "../types/domain";
import {
  ApiArticleListResponse,
  ApiArticuloAdminOut,
  ApiArticuloPublicOut,
  ApiAuditEntryRequest,
  ApiAuditEntryResult,
  ApiAuthToken,
  ApiBranch,
  ApiDashboardKPIsResponse,
  ApiFamilyOut,
  ApiProfileCredentialsUpdateResponse,
  ApiRegisterResponse,
  ApiUserBranchUpdate,
  ApiUserResponse,
  ApiUserStatusUpdate,
  ApiUserRoleAssignment,
} from "../types/api";
import { httpClient, HttpClient, ApiError } from "./httpClient";
import { parseJwt, mapRoleToUserRole } from "../utils/jwt";
import {
  mapArticleByRole,
  mapToDomainAuditResult,
  mapToDomainUser,
} from "./mappers";

export class ApiDataClient implements DataClientPort {
  private http: HttpClient;
  private sessionAuditLogs: AuditResult[] = [];

  constructor(customHttpClient?: HttpClient) {
    this.http = customHttpClient || httpClient;
  }

  public getCurrentRole(): UserRole {
    const user = this.getStoredUser();
    return user ? user.role : UserRole.AUDITOR;
  }

  public setRole(_role: UserRole): void {
    // In live backend mode, RBAC is governed by the server-issued JWT token.
    console.warn("ApiDataClient: setRole is a no-op in API mode. Role is derived from authenticated JWT.");
  }

  private getStoredToken(): string | null {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage.getItem("auth_token");
    }
    return null;
  }

  private clearStoredSession(): void {
    window.localStorage.removeItem("auth_token");
    window.localStorage.removeItem("auth_user");
  }

  private getStoredUser(): MockUser | null {
    if (typeof window === "undefined" || !window.localStorage) {
      return null;
    }

    // A session is valid only when an unexpired token exists (parseJwt rejects expired tokens).
    const token = this.getStoredToken();
    const payload = token ? parseJwt(token) : null;
    if (!token || !payload) {
      this.clearStoredSession();
      return null;
    }

    const stored = window.localStorage.getItem("auth_user");
    if (stored) {
      try {
        return JSON.parse(stored) as MockUser;
      } catch {
        // parse error: rebuild from token below
      }
    }

    const resolvedUsername = payload.username || payload.sub;
    const user: MockUser = {
      id: String(payload.user_id || payload.id_usuario || payload.sub),
      username: resolvedUsername,
      email: payload.sub.includes("@") ? payload.sub : "",
      password: "",
      name: resolvedUsername.includes("@") ? resolvedUsername.split("@")[0] : resolvedUsername,
      role: mapRoleToUserRole(payload.role),
      badgeToken: token,
      tenant_id: payload.tenant_id !== undefined ? Number(payload.tenant_id) : undefined,
      branch_id: payload.branch_id !== undefined && payload.branch_id !== null ? Number(payload.branch_id) : null,
    };
    window.localStorage.setItem("auth_user", JSON.stringify(user));
    return user;
  }

  public async login(username: string, password: string = "password123"): Promise<MockUser> {
    const data = await this.http.post<ApiAuthToken>("/api/v1/auth/login", {
      username,
      password,
    });

    const payload = parseJwt(data.access_token);
    if (!payload) {
      throw new ApiError(400, "Received invalid or unparseable JWT from backend");
    }

    const resolvedUsername = payload.username || payload.sub;
    const user: MockUser = {
      id: String(payload.user_id || payload.id_usuario || payload.sub),
      username: resolvedUsername,
      email: payload.sub.includes("@") ? payload.sub : "",
      password: "",
      name: resolvedUsername.includes("@") ? resolvedUsername.split("@")[0] : resolvedUsername,
      role: mapRoleToUserRole(payload.role),
      badgeToken: data.access_token,
      is_active: true,
      tenant_id: payload.tenant_id !== undefined ? Number(payload.tenant_id) : undefined,
      branch_id: payload.branch_id !== undefined && payload.branch_id !== null ? Number(payload.branch_id) : null,
    };

    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.setItem("auth_token", data.access_token);
      window.localStorage.setItem("auth_user", JSON.stringify(user));
    }

    return user;
  }

  public async register(input: RegisterUserInput): Promise<RegisterUserResult> {
    const data = await this.http.post<ApiRegisterResponse>("/api/v1/auth/register", {
      username: input.username,
      password: input.password,
      confirm_password: input.confirm_password,
    });
    return {
      user_id: data.user_id,
      username: data.username,
      roles: (data.roles || []).map((r) => mapRoleToUserRole(r)),
      is_active: data.is_active,
      branch_id: data.branch_id ?? null,
      message: data.message,
    };
  }

  public logout(): void {
    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.removeItem("auth_token");
      window.localStorage.removeItem("auth_user");
    }
    this.sessionAuditLogs = [];
  }

  public async getCurrentUser(): Promise<MockUser | null> {
    return this.getStoredUser();
  }

  public async getUsers(includeInactive: boolean = true): Promise<MockUser[]> {
    const data = await this.http.get<ApiUserResponse[]>("/api/v1/users", {
      params: { include_inactive: includeInactive },
    });
    return (data || []).map(mapToDomainUser);
  }

  public async createUser(input: CreateUserInput): Promise<MockUser> {
    const resolvedUsername =
      input.username?.trim() || (input.email ? input.email.split("@")[0] : "");
    const data = await this.http.post<ApiUserResponse>("/api/v1/users", {
      username: resolvedUsername,
      ...(input.first_name ? { first_name: input.first_name } : {}),
      ...(input.last_name ? { last_name: input.last_name } : {}),
      ...(input.email ? { email: input.email } : {}),
      password: input.password,
      role: input.role,
      ...(input.branch_id != null ? { branch_id: input.branch_id } : {}),
    });
    return mapToDomainUser(data);
  }

  public async updateUserStatus(userId: string | number, isActive: boolean): Promise<MockUser> {
    const payload: ApiUserStatusUpdate = { is_active: isActive };
    const data = await this.http.patch<ApiUserResponse>(
      `/api/v1/users/${encodeURIComponent(String(userId))}/status`,
      payload
    );
    return mapToDomainUser(data);
  }

  public async updateUserRole(userId: string | number, role: UserRole): Promise<MockUser> {
    const payload: ApiUserRoleAssignment = { roles: [role] };
    const data = await this.http.put<ApiUserResponse>(
      `/api/v1/users/${encodeURIComponent(String(userId))}/roles`,
      payload
    );
    return mapToDomainUser(data);
  }

  public async updateUserBranch(
    userId: string | number,
    branchId: number | null
  ): Promise<MockUser> {
    const payload: ApiUserBranchUpdate = { branch_id: branchId };
    const data = await this.http.patch<ApiUserResponse>(
      `/api/v1/users/${encodeURIComponent(String(userId))}/branch`,
      payload
    );
    return mapToDomainUser(data);
  }

  public async getBranches(tenantId: number): Promise<Branch[]> {
    const data = await this.http.get<ApiBranch[]>(
      `/api/v1/branches/tenant/${encodeURIComponent(String(tenantId))}`
    );
    return data || [];
  }

  public async getProfile(): Promise<MockUser> {
    const data = await this.http.get<ApiUserResponse>("/api/v1/profile");
    return mapToDomainUser(data);
  }

  public async updateProfileCredentials(
    input: UpdateProfileCredentialsInput
  ): Promise<MockUser> {
    const payload: Record<string, string> = {
      current_password: input.current_password,
    };
    if (input.username !== undefined && input.username.trim() !== "") {
      payload.username = input.username.trim();
    }
    if (input.new_password !== undefined && input.new_password !== "") {
      payload.new_password = input.new_password;
      payload.confirm_new_password = input.confirm_new_password ?? "";
    }

    const data = await this.http.patch<ApiProfileCredentialsUpdateResponse>(
      "/api/v1/profile/credentials",
      payload
    );
    const updatedUser: MockUser = {
      ...mapToDomainUser(data.profile),
      badgeToken: data.access_token,
    };

    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.setItem("auth_token", data.access_token);
      window.localStorage.setItem("auth_user", JSON.stringify(updatedUser));
    }

    return updatedUser;
  }


  public switchUser(_userId: string): void {
    console.warn("ApiDataClient: switchUser is disabled in API mode. Please use login with account credentials.");
  }

  public resetData(): void {
    this.sessionAuditLogs = [];
  }

  public async getArticulos(role?: UserRole): Promise<(ArticuloPublicView | ArticuloAdminView)[]> {
    const effectiveRole = role || this.getCurrentRole();
    const data = await this.http.get<ApiArticleListResponse>("/api/v1/articles", {
      params: { page: 1, limit: 100 },
    });

    return (data.items || []).map((item) => mapArticleByRole(item, effectiveRole));
  }

  public async getPaginatedArticles(
    query: ArticleCatalogQuery = {},
    role?: UserRole
  ): Promise<PaginatedArticlesResult> {
    const effectiveRole = role || this.getCurrentRole();
    const data = await this.http.get<ApiArticleListResponse>("/api/v1/articles", {
      params: buildCatalogParams(query),
    });

    return {
      items: (data.items || []).map((item) => mapArticleByRole(item, effectiveRole)),
      total: data.total,
      page: data.page,
      limit: data.limit,
      pages: data.pages,
    };
  }

  public async getFamilies(): Promise<ArticleFamily[]> {
    const data = await this.http.get<ApiFamilyOut[]>("/api/v1/articles/families");
    return data || [];
  }

  public async getArticuloByBarcode(
    barcodeOrId: string,
    role?: UserRole
  ): Promise<ArticuloPublicView | ArticuloAdminView | null> {
    const effectiveRole = role || this.getCurrentRole();
    try {
      const data = await this.http.get<ApiArticuloAdminOut | ApiArticuloPublicOut>(
        `/api/v1/articles/${encodeURIComponent(barcodeOrId)}`
      );
      if (!data) return null;
      return mapArticleByRole(data, effectiveRole);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        // Fallback to search if direct ID lookup fails
        const searchResults = await this.searchArticulos(barcodeOrId, effectiveRole);
        return searchResults.length > 0 ? searchResults[0] : null;
      }
      throw err;
    }
  }

  public async searchArticulos(
    query: string,
    role?: UserRole
  ): Promise<(ArticuloPublicView | ArticuloAdminView)[]> {
    const effectiveRole = role || this.getCurrentRole();
    const trimmed = query.trim();
    if (!trimmed) {
      return this.getArticulos(effectiveRole);
    }

    const data = await this.http.get<(ApiArticuloAdminOut | ApiArticuloPublicOut)[]>(
      "/api/v1/articles/search",
      { params: { query: trimmed } }
    );

    return (data || []).map((item) => mapArticleByRole(item, effectiveRole));
  }

  public async getStockPosition(articleId: string): Promise<{ stock_real: number } | null> {
    try {
      const data = await this.http.get<{ stock_real: number }>("/api/v1/stock/position", {
        params: { id_articulo: articleId },
      });
      if (data && typeof data.stock_real === "number") {
        return { stock_real: data.stock_real };
      }
      return null;
    } catch {
      return null;
    }
  }

  public async registerAudit(entry: AuditEntry): Promise<AuditResult> {
    const token = this.getStoredToken();
    const claims = token ? parseJwt(token) : null;
    const branchId = entry.id_sucursal ?? (claims?.branch_id ? Number(claims.branch_id) : undefined);

    const payload: ApiAuditEntryRequest = {
      id_articulo: entry.id_articulo,
      ...(branchId !== undefined ? { id_sucursal: branchId } : {}),
      ...(entry.id_deposito != null ? { id_deposito: entry.id_deposito } : {}),
      stock_fisico_contado: entry.stock_fisico_contado,
      observation: entry.observation || null,
    };

    const result = await this.http.post<ApiAuditEntryResult>("/api/v1/stock/audit", payload);
    const domainResult = mapToDomainAuditResult(result, entry.id_articulo, entry.observation);
    this.sessionAuditLogs.unshift(domainResult);
    return domainResult;
  }

  public async getAuditLog(): Promise<AuditResult[]> {
    return [...this.sessionAuditLogs];
  }

  public async getKPIs(role?: UserRole): Promise<DashboardKPIsBase | DashboardKPIsAdmin> {
    const effectiveRole = role || this.getCurrentRole();
    const isAdmin = effectiveRole === UserRole.ADMINISTRADOR;

    const data = await this.http.get<ApiDashboardKPIsResponse>("/api/v1/stock/kpis");

    const baseKPIs: DashboardKPIsBase = {
      totalArticulos: Number(data.total_articulos) || 0,
      auditados: Number(data.auditados) || 0,
      pendientes: Number(data.pendientes) || 0,
      porcentajeAvance: Number(data.porcentaje_avance) || 0,
      discrepanciasAlta: Number(data.discrepancias_alta) || 0,
      discrepanciasBaja: Number(data.discrepancias_baja) || 0,
      sinAccion: Number(data.sin_accion) || 0,
      outOfStockCount: Number(data.out_of_stock_count) || 0,
    };

    if (!isAdmin) {
      return baseKPIs;
    }

    const montoValorizadoAlta = Number(data.monto_valorizado_alta) || 0;
    const montoValorizadoBaja = Number(data.monto_valorizado_baja) || 0;

    return {
      ...baseKPIs,
      montoValorizadoTotal: montoValorizadoAlta - montoValorizadoBaja,
      montoValorizadoAlta,
      montoValorizadoBaja,
    };
  }
}

const DEFAULT_CATALOG_PAGE = 1;
const DEFAULT_CATALOG_LIMIT = 10;

/** Serializes a catalog query, dropping undefined and blank values. */
function buildCatalogParams(
  query: ArticleCatalogQuery
): Record<string, string | number | boolean> {
  const params: Record<string, string | number | boolean> = {
    page: query.page ?? DEFAULT_CATALOG_PAGE,
    limit: query.limit ?? DEFAULT_CATALOG_LIMIT,
  };
  const optional = {
    search: query.search?.trim(),
    id_familia: query.id_familia?.trim(),
    id_grupo: query.id_grupo?.trim(),
    fue_auditado: query.fue_auditado,
    id_deposito: query.id_deposito,
  };
  for (const [key, value] of Object.entries(optional)) {
    if (value !== undefined && value !== "") params[key] = value;
  }
  return params;
}
