// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Every kind of link a notice carries (noticeLinks.json, checked against the server by tests/test_notice_links.py)
// lands on its own page - never on the fallback, which shows the home page (the stack test of 0020: "You coordinate
// the study ..." opened the Welcome page).
import { matchRoutes } from "react-router";
import { appRoutes } from "./App";
import notice from "./noticeLinks.json";

it.each(notice.links.map((l) => [l.example, l.route]))("%s opens %s", (example, route) => {
  const path = example.split("?")[0];
  const m = matchRoutes(appRoutes, path);
  expect(m?.at(-1)?.route.path).toBe(route);
});

it("an unknown address still falls back to the home page", () => {
  expect(matchRoutes(appRoutes, "/no/such/page")?.at(-1)?.route.path).toBe("*");
});
