// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "Send feedback" (the DFT page) and Admin -> Feedback.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { FeedbackButton } from "../../components/Feedback";
import { FeedbackTab } from "./FeedbackTab";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
function stub(calls: Call[], handle: (c: Call) => Response | null) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    return handle(c) ?? json({ detail: "not found" }, 404);
  }));
}
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("Send feedback", () => {
  it("sends the kind, rating, message and where it came from", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => (c.path === "/feedback" ? json({ id: 1 }, 201) : null));
    wrap(<FeedbackButton product="dft" context={{ project_id: "p1", job_id: "j1" }} />);
    await userEvent.click(screen.getByTestId("feedback-open"));
    const form = await screen.findByTestId("feedback-form");
    expect(screen.getByTestId("feedback-send")).toBeDisabled();
    await userEvent.click(within(form).getByText("Something broke"));
    fireEvent.change(within(form).getByRole("textbox", { name: "Message" }), { target: { value: "The DOS tab is empty" } });
    await userEvent.click(screen.getByTestId("feedback-send"));
    await waitFor(() => expect(calls.find((c) => c.path === "/feedback")).toBeTruthy());
    const body = calls.find((c) => c.path === "/feedback")!.body;
    expect(body).toMatchObject({ product: "dft", kind: "bug", rating: null, message: "The DOS tab is empty",
      context: { project_id: "p1", job_id: "j1" } });
    expect(await screen.findByText(/your feedback has been sent/)).toBeInTheDocument();
  });
});

describe("Admin: feedback", () => {
  it("lists the new ones with counts; marks one done", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path.startsWith("/admin/feedback?")) return json({ counts: { new: 1, read: 0, done: 2 }, items: [
        { id: 7, product: "dft", kind: "results", rating: 4, message: "NiO gap looks low", context: { job_id: "j9" }, status: "new",
          created_at: "2026-10-05T10:00:00", note: "", updated_at: null, user: { id: 2, email: "fay@example.org", name: "Fay Roy" } }] });
      if (c.path === "/admin/feedback/7") return json({});
      return null;
    });
    wrap(<FeedbackTab />);
    const tab = await screen.findByTestId("admin-feedback");
    await within(tab).findByText("NiO gap looks low");
    expect(within(tab).getByText("Done (2)")).toBeInTheDocument();
    expect(within(tab).getByText(/job_id: j9/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/admin/feedback?status=new")).toBe(true);
    await userEvent.click(within(tab).getByRole("button", { name: "done 7" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done" }));
  });
});
