// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { createTheme, MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, type ComponentType } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams, useRoutes, type RouteObject } from "react-router";
import { ModuleExamplesFrame } from "./components/Modules";
import { examplesPath, moduleBySlug, modulePath, OLD_EXAMPLE_ROUTES, type ModuleSlug } from "./lib/modules";
import { ModuleHome } from "./pages/ModuleHome";
import { ReferencesPage } from "./pages/References";
import { ABOUT_PAGE, Layout } from "./components/Layout";
import { isPublicPath, PublicLayout } from "./components/PublicLayout";
import { ClassesOnly } from "./components/ClassesOnly";
import { GroupPage } from "./pages/admin/GroupPage";
import { ApiError } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import { Account } from "./pages/Account";
import { DftExampleDetail, DftExamplesPage } from "./pages/DftExamples";
import { NegfExampleDetail, NegfExamplesPage } from "./pages/NegfExamples";
import { PropertiesExampleDetail, PropertiesExamplesPage } from "./pages/PropertiesExamples";
import { ExampleDetail, ExamplesPage } from "./pages/Examples";
import { Admin } from "./pages/admin/Admin";
import { UserPage } from "./pages/admin/UserPage";
import { StudyPage } from "./pages/classes/Study";
import { Home } from "./pages/Home";
import { JobDetail, JobsPage } from "./pages/Jobs";
import { AuthError, DevLogin, Splash } from "./pages/Login";
import { ProjectDetail } from "./pages/ProjectDetail";
import { Projects } from "./pages/Projects";
import { AssignmentPage } from "./pages/classes/AssignmentPage";
import { ClassPage } from "./pages/classes/ClassPage";
import { Classes } from "./pages/classes/Classes";
import { Packages } from "./pages/classes/Packages";
import { Manual } from "./pages/Manual";

/** A module's illustrative projects (the gallery, or one project's guide), under the module's trail. */
const GALLERIES: Partial<Record<ModuleSlug, [ComponentType, ComponentType]>> = {
  "dft": [DftExamplesPage, DftExampleDetail],
  "tight-binding": [ExamplesPage, ExampleDetail],
  "properties": [PropertiesExamplesPage, PropertiesExampleDetail],
  "negf": [NegfExamplesPage, NegfExampleDetail],
};

export function ModuleExamples({ detail = false }: { detail?: boolean }) {
  const { slug } = useParams();
  const pages = moduleBySlug(slug) && GALLERIES[slug as ModuleSlug];
  if (!pages) return <Navigate to={slug && moduleBySlug(slug) ? modulePath(slug as ModuleSlug) : "/"} replace />;
  const Page = pages[detail ? 1 : 0];
  return <ModuleExamplesFrame slug={slug as ModuleSlug} detail={detail}><Page /></ModuleExamplesFrame>;
}

/** /examples/<id> and the like (before the module pages): the same project under its module. */
export function OldExample({ slug }: { slug: ModuleSlug }) {
  const { id } = useParams();
  return <Navigate to={examplesPath(slug, id)} replace />;
}

export const theme = createTheme({
  primaryColor: "blue",
  fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
  defaultRadius: "md",
});

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (n, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && n < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}

/** The app's pages (signed in). Exported so that the tests check every link the server puts in a notice
 * (src/noticeLinks.json) lands on a page and not on the fallback ("*", the home page). */
export const appRoutes: RouteObject[] = [
  { path: "/", element: <Home /> },
  { path: "/projects", element: <Projects /> },
  { path: "/projects/:id", element: <ProjectDetail /> },
  { path: "/jobs", element: <JobsPage /> },
  { path: "/classes", element: <ClassesOnly><Classes /></ClassesOnly> },
  { path: "/classes/:id", element: <ClassesOnly><ClassPage /></ClassesOnly> },
  { path: "/assignments/:id", element: <ClassesOnly><AssignmentPage /></ClassesOnly> },
  { path: "/packages", element: <ClassesOnly><Packages /></ClassesOnly> },
  { path: "/study", element: <ClassesOnly><StudyPage /></ClassesOnly> },
  { path: "/study/:id", element: <ClassesOnly><StudyPage /></ClassesOnly> },
  { path: "/study/s/:sid", element: <ClassesOnly><StudyPage /></ClassesOnly> },
  { path: "/jobs/:id", element: <JobDetail /> },
  { path: "/account", element: <Account /> },
  { path: "/admin", element: <Admin /> },
  { path: "/admin/users/:id", element: <UserPage /> },
  { path: "/admin/groups/:id", element: <GroupPage /> },
  { path: "/m/:slug", element: <ModuleHome /> },
  { path: "/m/:slug/examples", element: <ModuleExamples /> },
  { path: "/m/:slug/examples/:id", element: <ModuleExamples detail /> },
  ...Object.entries(OLD_EXAMPLE_ROUTES).flatMap(([old, slug]) => [
    { path: old, element: <Navigate to={examplesPath(slug)} replace /> },
    { path: `${old}/:id`, element: <OldExample slug={slug} /> },
  ]),
  { path: "/references", element: <ReferencesPage /> },
  { path: "/manual", element: <Manual /> },
  { path: "/manual/:page", element: <Manual /> },
  { path: "/login", element: <Navigate to="/" replace /> },
  { path: "*", element: <Home /> },
];

function AppRoutes() {
  return useRoutes(appRoutes);
}

/**
 * Not logged in: "/" shows the landing page (the static web/public/about.html), "/login" and every other address the
 * login (Keycloak; development: the e-mail form), after which "/login" leads to the user's home page. Public paths
 * (/references) are shown to everyone: without signing in in a plain frame, signed in in the usual layout.
 */
function Gate() {
  const { ready, loggedIn, mode, error, login } = useAuth();
  const { pathname } = useLocation();
  const landing = pathname === "/";
  const open = isPublicPath(pathname);                                // shown without signing in
  const leaving = ready && !loggedIn && !error && !open && (landing || mode === "oidc");
  useEffect(() => {
    if (!leaving) return;
    if (landing) window.location.replace(ABOUT_PAGE);
    else login(pathname === "/login" ? "/" : undefined);
  }, [leaving, landing, pathname, login]);
  if (!loggedIn && open && (ready || error)) {
    return <PublicLayout>{pathname.startsWith("/manual") ? <Routes>
      <Route path="/manual" element={<Manual />} /><Route path="/manual/:page" element={<Manual />} /></Routes>
      : <ReferencesPage publicPage />}</PublicLayout>;
  }
  if (error) return <AuthError message={error} />;
  if (!ready) return <Splash />;
  if (!loggedIn) return leaving ? <Splash text={landing ? "Loading…" : "Redirecting to login…"} /> : <DevLogin />;
  return (
    <Layout>
      <AppRoutes />
    </Layout>
  );
}

const queryClient = makeQueryClient();

export function App() {
  return (
    <MantineProvider theme={theme} defaultColorScheme="auto">
      <Notifications position="top-right" />
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AuthProvider>
            <Gate />
          </AuthProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </MantineProvider>
  );
}
