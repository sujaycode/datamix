import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, setCsrfToken } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { RegisterPage } from "../pages/RegisterPage";

afterEach(() => {
  vi.restoreAllMocks();
  setCsrfToken(null);
});

describe("api client security handling", () => {
  it("attaches X-CSRF-Token on mutating requests", async () => {
    setCsrfToken("csrf-secret-123");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "1" }), {
        status: 201,
        headers: { "content-type": "application/json" },
      }),
    );

    await api.createSignal({ body: "Founder noted Q3 churn drop", local_only: true });

    const [, init] = fetchMock.mock.calls[0];
    const headers = init?.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("csrf-secret-123");
    expect(init?.credentials).toBe("include");
  });

  it("treats Cloudflare Access HTML redirects as expired session", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("<html><body>Cloudflare Access Login</body></html>", {
        status: 200,
        headers: { "content-type": "text/html" },
      }),
    );

    await expect(api.listSignals()).rejects.toMatchObject({
      status: 401,
      isSessionExpired: true,
    } satisfies Partial<ApiError>);
  });
});

describe("RegisterPage", () => {
  it("prefills referral code from query string", () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Auth required" }), {
        status: 401,
        headers: { "content-type": "application/json" },
      }),
    );

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/register?code=ABCDE-FGHIJ-KLMNO-PQRST"]}>
          <Routes>
            <Route path="/register" element={<RegisterPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>,
    );

    const input = screen.getByLabelText(/referral code/i) as HTMLInputElement;
    expect(input.value).toBe("ABCDE-FGHIJ-KLMNO-PQRST");
  });
});
