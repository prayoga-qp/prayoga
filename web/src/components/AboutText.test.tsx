// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { AboutText } from "./Layout";
import { COPYRIGHT_NOTICE, CREDIT_LINE, LICENSE_SPDX, PRE_RELEASE_NOTE, resetPublicRelease, SOURCE_URL } from "../lib/branding";

/** The web server's /site/public-release answer (PRAYOGA_PUBLIC_RELEASE). */
function release(answer: string | null) {
  resetPublicRelease();
  vi.stubGlobal("fetch", vi.fn(async () => (answer === null ? new Response("", { status: 404 }) : new Response(answer))));
}
afterEach(() => { vi.unstubAllGlobals(); resetPublicRelease(); });

describe("About text (the app's footer)", () => {
  it("after the public release: says the licence and links the source code (AGPL network use)", async () => {
    release("true\n");
    render(<MantineProvider><AboutText /></MantineProvider>);
    const src = await screen.findByTestId("source-link");
    expect(src).toHaveAttribute("href", SOURCE_URL);
    expect(src).toHaveTextContent("Source code");
    const lic = screen.getByTestId("license-text");
    expect(lic).toHaveTextContent(LICENSE_SPDX);
    expect(lic).toHaveTextContent(COPYRIGHT_NOTICE);
    expect(lic).toHaveTextContent("source code");
    expect(screen.queryByTestId("pre-release")).toBeNull();
    expect(screen.getByTestId("about-link")).toHaveAttribute("href", "/about.html?from=app");
  });

  it.each([["false"], [null]])("before it (%s): public release coming soon, no link to the repository", async (answer) => {
    release(answer);
    render(<MantineProvider><AboutText /></MantineProvider>);
    expect(await screen.findByTestId("pre-release")).toHaveTextContent(PRE_RELEASE_NOTE);
    expect(screen.getByTestId("license-text")).toHaveTextContent(COPYRIGHT_NOTICE);
    expect(screen.queryByTestId("source-link")).toBeNull();
    expect(document.body.innerHTML).not.toContain("github.com");
    expect(screen.getByTestId("license-text").textContent!.match(/AGPL/g)).toHaveLength(1);     // once is enough
  });

  it("carries the credit line word for word (support, not ownership)", () => {
    release("false");
    render(<MantineProvider><AboutText /></MantineProvider>);
    const credit = screen.getByTestId("credit-line");
    expect(credit.textContent!.replace(/\s+/g, " ").trim()).toBe(CREDIT_LINE);
    expect(credit.textContent).not.toMatch(/developed at|product of/i);
    expect(screen.getByRole("link", { name: "Quantum Materials and Devices Hub" })).toHaveAttribute("href", "https://qmdhub.co.in/");
  });
});

describe("the menu's last line (19 Dec)", () => {
  it("About PRAYOGA · Support: About opens the full text, Support writes to the support address", async () => {
    release("false");
    const { AboutLine } = await import("./Layout");
    const { default: userEvent } = await import("@testing-library/user-event");
    render(<MantineProvider><AboutLine /></MantineProvider>);
    expect(screen.getByTestId("about-line")).toHaveTextContent(/About PRAYOGA\s*·\s*Support/);
    expect(screen.queryByTestId("credit-line")).toBeNull();                   // folded: one line
    expect(screen.getByTestId("support-link").getAttribute("href")).toMatch(/^mailto:/);
    await userEvent.click(screen.getByTestId("about-open"));
    const credit = await screen.findByTestId("credit-line");
    expect(credit.textContent!.replace(/\s+/g, " ").trim()).toBe(CREDIT_LINE);
    expect(screen.getByTestId("license-text")).toHaveTextContent(COPYRIGHT_NOTICE);
    expect(screen.getByTestId("about-link")).toHaveAttribute("href", "/about.html?from=app");
  });
});
