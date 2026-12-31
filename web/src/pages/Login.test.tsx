// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The development login: the tick boxes "I'm joining PRAYOGA as a student in a course" and "I want to teach with
// PRAYOGA" (the registration form's, Keycloak in production) go to the server: the first closes illustrative projects
// for the account, the second files a teacher request at the account's first login.
import { MantineProvider } from "@mantine/core";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "../lib/auth";
import { DevLogin } from "./Login";

afterEach(() => vi.unstubAllGlobals());
const show = () => render(<MantineProvider><QueryClientProvider client={new QueryClient()}><AuthProvider><DevLogin /></AuthProvider>
  </QueryClientProvider></MantineProvider>);

it("sends the teach tick box with the dev login", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/auth/config")) return new Response(JSON.stringify({ mode: "dev" }), { status: 200 });
    if (url.endsWith("/auth/dev-login")) {
      bodies.push(JSON.parse(String(init?.body)));
      return new Response(JSON.stringify({ access_token: "t", token_type: "bearer" }), { status: 200 });
    }
    return new Response("{}", { status: 404 });
  }));
  show();
  await userEvent.type(screen.getByLabelText(/E-mail/), "tina@example.org");
  await userEvent.click(screen.getByTestId("dev-teach"));
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(bodies[0]).toMatchObject({ email: "tina@example.org", teach: true, student: false,
                                                        admin: false }));
});

it("sends the student tick box with the dev login", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/auth/config")) return new Response(JSON.stringify({ mode: "dev" }), { status: 200 });
    if (url.endsWith("/auth/dev-login")) {
      bodies.push(JSON.parse(String(init?.body)));
      return new Response(JSON.stringify({ access_token: "t", token_type: "bearer" }), { status: 200 });
    }
    return new Response("{}", { status: 404 });
  }));
  show();
  await userEvent.type(screen.getByLabelText(/E-mail/), "sam@example.org");
  await userEvent.click(screen.getByTestId("dev-student"));
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(bodies[0]).toMatchObject({ email: "sam@example.org", student: true, teach: false }));
});

// groups G1: the site type decides the tick boxes
it.each([["research", false, false], ["edu", false, true], ["both", true, true]] as const)(
  "a %s site: the student tick box %s, the teach tick box %s", async (type, student, teach) => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/auth/config")) return new Response(JSON.stringify({ mode: "dev" }), { status: 200 });
      if (url.endsWith("/site")) return new Response(JSON.stringify({ type, label: type, classes: type !== "research",
        student_signup: type !== "research", teacher_request: type !== "research", students_by_default: type === "edu" }), { status: 200 });
      return new Response("{}", { status: 404 });
    }));
    show();
    await screen.findByLabelText(/E-mail/);
    await waitFor(() => expect(!!screen.queryByTestId("dev-teach")).toBe(teach));
    expect(!!screen.queryByTestId("dev-student")).toBe(student);
  });
