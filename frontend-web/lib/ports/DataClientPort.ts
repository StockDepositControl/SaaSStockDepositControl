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

export interface DataClientPort {
  /**
   * Returns articles tailored to the requester's role.
   * If role is ADMINISTRADOR, returns ArticuloAdminView[] with pcio_com_siva.
   * If role is SUPERVISOR or AUDITOR, returns ArticuloPublicView[] without pcio_com_siva.
   */
  getArticulos(role?: UserRole): Promise<ArticuloPublicView[] | ArticuloAdminView[]>;

  /**
   * Returns one server-side page of the catalog, filtered by the query
   * and projected according to the requester's role.
   */
  getPaginatedArticles(
    query?: ArticleCatalogQuery,
    role?: UserRole
  ): Promise<PaginatedArticlesResult>;

  /**
   * Returns all product families available for catalog filtering.
   */
  getFamilies(): Promise<ArticleFamily[]>;

  /**
   * Search an article by its exact identifier or barcode.
   */
  getArticuloByBarcode(
    barcodeOrId: string,
    role?: UserRole
  ): Promise<ArticuloPublicView | ArticuloAdminView | null>;

  /**
   * Search articles by matching text (name, barcode, or id).
   */
  searchArticulos(
    query: string,
    role?: UserRole
  ): Promise<(ArticuloPublicView | ArticuloAdminView)[]>;

  /**
   * Registers a physical audit record for an article, updating stock and audit status.
   */
  registerAudit(entry: AuditEntry): Promise<AuditResult>;

  /**
   * Retrieves authoritative theoretical stock position for an article in the active deposit.
   */
  getStockPosition?(articleId: string): Promise<{ stock_real: number } | null>;

  /**
   * Retrieves live computed KPIs according to the role.
   */
  getKPIs(role?: UserRole): Promise<DashboardKPIsBase | DashboardKPIsAdmin>;

  /**
   * Retrieves full chronological audit logs.
   */
  getAuditLog(): Promise<AuditResult[]>;

  /**
   * Gets current active mock role.
   */
  getCurrentRole(): UserRole;

  /**
   * Switches the active mock role.
   */
  setRole(role: UserRole): void;

  /**
   * Retrieves list of all organization users.
   */
  getUsers(includeInactive?: boolean): Promise<MockUser[]>;

  /**
   * Creates a new active user in the administrator's organization.
   */
  createUser(input: CreateUserInput): Promise<MockUser>;

  /**
   * Toggles activation status for a user.
   */
  updateUserStatus(userId: string | number, isActive: boolean): Promise<MockUser>;

  /**
   * Assigns operational role to a user.
   */
  updateUserRole(userId: string | number, role: UserRole): Promise<MockUser>;

  /**
   * Assigns or updates a user's branch.
   */
  updateUserBranch?(userId: string | number, branchId: number | null): Promise<MockUser>;

  /**
   * Lists branches belonging to a tenant.
   */
  getBranches?(tenantId: number): Promise<Branch[]>;

  /**
   * Retrieves the authenticated user's fresh profile from the backend.
   */
  getProfile?(): Promise<MockUser>;

  /**
   * Updates the authenticated user's own login credentials and refreshes session JWT.
   */
  updateProfileCredentials?(input: UpdateProfileCredentialsInput): Promise<MockUser>;

  /**
   * Public self-registration creating an inactive auditor awaiting approval.
   */
  register?(input: RegisterUserInput): Promise<RegisterUserResult>;

  /**
   * Gets current authenticated mock user.
   */
  getCurrentUser(): Promise<MockUser | null>;

  /**
   * Authenticates with username and password, updating current user & role.
   */
  login(username: string, password?: string): Promise<MockUser>;

  /**
   * Quick-switches current user by ID.
   */
  switchUser(userId: string): void;

  /**
   * Logs out current user, reverting to default role or guest.
   */
  logout(): void;

  /**
   * Resets mock data to initial seed state.
   */
  resetData(): void;
}

