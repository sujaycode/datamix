import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, setCsrfToken } from "../api/client";
import type { SignalItem } from "../api/types";
import { SignalCard } from "../components/SignalCard";
import { SynthesisPanel } from "../components/SynthesisPanel";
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

describe("SignalCard", () => {
  it("links source, companies, and themes to timelines and shows OCR text", () => {
    const sample: SignalItem = {
      id: "sig-1",
      body: "Acme cut inference latency by 40%",
      source_label: "@Alex",
      source: { id: "src-1", name: "Alex" },
      vantage: "insider",
      claim_type: "fact",
      reference_period: "Q4 2026",
      companies: [{ id: "comp-1", name: "Acme AI" }],
      themes: [{ id: "theme-1", name: "Inference Economics" }],
      outcome: {
        verdict: "confirmed",
        notes: null,
        resolved_at: "2026-12-20T12:00:00Z",
        updated_at: "2026-12-20T12:00:00Z",
      },
      local_only: true,
      occurred_at: "2026-12-20T10:00:00Z",
      created_at: "2026-12-20T10:00:00Z",
      updated_at: "2026-12-20T10:00:00Z",
      attachments: [
        {
          id: "att-1",
          signal_id: "sig-1",
          media_type: "image/png",
          size_bytes: 1234,
          width: 400,
          height: 200,
          ocr_status: "done",
          ocr_text: "ARR reached 42M",
          ocr_error: null,
          created_at: "2026-12-20T10:00:00Z",
        },
      ],
      related_signals: [],
    };

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SignalCard signal={sample} />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.getByRole("link", { name: "@Alex" })).toHaveAttribute(
      "href",
      "/timelines/sources/src-1",
    );
    expect(screen.getByRole("link", { name: "Acme AI" })).toHaveAttribute(
      "href",
      "/timelines/companies/comp-1",
    );
    expect(screen.getByRole("link", { name: "#Inference Economics" })).toHaveAttribute(
      "href",
      "/timelines/themes/theme-1",
    );
    expect(screen.getByText("ARR reached 42M")).toBeInTheDocument();
    expect(screen.getByText("confirmed")).toBeInTheDocument();
  });
});

describe("SynthesisPanel", () => {
  it("renders cited points and excluded local-only badge", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/settings/llm")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              provider: "deepseek",
              configured: true,
              key_hint: "sk-••••1234",
              llm_enabled: true,
              updated_at: "2026-12-20T00:00:00Z",
            }),
            { status: 200, headers: { "content-type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            overview: "Retention improved while discounting surfaced.",
            key_points: [{ statement: "NRR reached 135%", citation_refs: ["S1"], signal_ids: ["id-1"] }],
            potential_contradictions: [],
            open_questions: ["Check enterprise vs SMB split"],
            cited_signals: [
              {
                ref: "S1",
                id: "id-1",
                body: "Acme Q4 NRR hit 135%",
                source_name: "Alex",
                vantage: "insider",
                claim_type: "fact",
                reference_period: "Q4 2026",
                occurred_at: "2026-12-20T00:00:00Z",
              },
            ],
            analyzed_signal_count: 1,
            excluded_local_only_count: 2,
            model_used: "deepseek-chat",
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SynthesisPanel companyId="comp-1" />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const btn = await screen.findByRole("button", { name: /synthesize/i });
    fireEvent.click(btn);

    await waitFor(() => {
      expect(screen.getByText(/Excluded 2 local-only signals/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/NRR reached 135%/i)).toBeInTheDocument();
    expect(screen.getByText("Acme Q4 NRR hit 135%")).toBeInTheDocument();
  });
});
