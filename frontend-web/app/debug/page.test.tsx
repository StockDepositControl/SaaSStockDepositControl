// @vitest-environment jsdom
import React from "react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, cleanup } from "@testing-library/react";

const mockNotFound = vi.fn(() => {
  throw new Error("NEXT_NOT_FOUND");
});

vi.mock("next/navigation", () => ({
  notFound: () => mockNotFound(),
}));

vi.mock("../../lib/hooks/useDataClient", () => ({
  useDataClient: () => ({
    currentUser: null,
    currentRole: null,
    users: [],
    switchUser: vi.fn(),
    client: {},
  }),
}));

vi.mock("../../lib/hooks/useArticles", () => ({
  useArticles: () => ({ articles: [], refetch: vi.fn() }),
}));

vi.mock("../../lib/hooks/useKPIs", () => ({
  useKPIs: () => ({ kpis: {}, refetch: vi.fn() }),
}));

vi.mock("../../lib/hooks/useAuditLogs", () => ({
  useAuditLogs: () => ({ auditLogs: [], refetch: vi.fn() }),
}));

import DebugPage from "./page";

afterEach(() => {
  cleanup();
  mockNotFound.mockClear();
  vi.unstubAllEnvs();
});

describe("DebugPage production guard", () => {
  it("calls notFound() when NODE_ENV is production", () => {
    vi.stubEnv("NODE_ENV", "production");
    expect(() => render(<DebugPage />)).toThrow("NEXT_NOT_FOUND");
    expect(mockNotFound).toHaveBeenCalled();
  });
});
