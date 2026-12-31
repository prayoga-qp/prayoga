// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { Anchor, Badge, Button, Card, Group, Stack, Switch, Table, Tabs, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { notifyError, notifyOk, RequestAccessModal } from "../components/Errors";
import { PageTitle } from "../components/Layout";
import { UsageMeters } from "../components/Usage";
import { formatDate, formatLimit, get, patch, post, TEACHER_REQUEST, type AccessRequest, type LimitSpec, type Notice } from "../lib/api";
import { AskToTeachModal } from "./classes/Classes";
import { useAuth } from "../lib/auth";
import { useMe, useRegistry } from "../lib/hooks";
import { useSite } from "../lib/site";

const GROUPS: Record<string, string> = { platform: "Computing", storage: "Storage", skfitter: "Tight Binding (Slater-Koster)" };

export function LimitsTable({ limits, specs, onRequest, overrides }: {
  limits: Record<string, unknown>; specs: LimitSpec[]; onRequest?: (key: string) => void; overrides?: Record<string, unknown>;
}) {
  const products = Array.from(new Set(specs.map((s) => s.product)));
  return (
    <Stack>
      {products.map((prod) => (
        <div key={prod}>
          <Text fw={600} size="sm" mb={4}>{GROUPS[prod] ?? prod}</Text>
          <Table striped withTableBorder>
            <Table.Tbody>
              {specs.filter((s) => s.product === prod).map((s) => (
                <Table.Tr key={s.key}>
                  <Table.Td w="55%">
                    <Text size="sm">{s.label}</Text>
                    {s.help && <Text size="xs" c="dimmed">{s.help}</Text>}
                  </Table.Td>
                  <Table.Td>
                    {s.kind === "bool"
                      ? <Badge color={limits[s.key] ? "teal" : "gray"} variant="light">{limits[s.key] ? "Included" : "Not included"}</Badge>
                      : <Text size="sm">{formatLimit(s, limits[s.key])}</Text>}
                    {overrides && s.key in overrides && <Badge ml="xs" size="xs" variant="outline">personal</Badge>}
                  </Table.Td>
                  {onRequest && (
                    <Table.Td w={140} ta="right">
                      {!(s.kind === "bool" && limits[s.key]) && (
                        <Button size="compact-xs" variant="subtle" onClick={() => onRequest(s.key)}>
                          {s.kind === "bool" ? "Request access" : "Request more"}
                        </Button>
                      )}
                    </Table.Td>
                  )}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </div>
      ))}
    </Stack>
  );
}

export function Account() {
  const { data: me } = useMe();
  const { data: reg } = useRegistry();
  const { hash } = useLocation();
  const [tab, setTab] = useState<string | null>(hash === "#notices" ? "notices" : "plan");
  const { accountUrl } = useAuth();
  const [requesting, setRequesting] = useState<string | null>(null);
  const [askingTeach, setAskingTeach] = useState(false);
  const qc = useQueryClient();
  const requests = useQuery({ queryKey: ["access-requests"], queryFn: () => get<AccessRequest[]>("/me/access-requests") });
  const notices = useQuery({ queryKey: ["notices"], queryFn: () => get<Notice[]>("/me/notifications") });
  const markRead = useMutation({ mutationFn: () => post("/me/notifications/read"), onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }) });

  useEffect(() => { if (hash === "#notices") setTab("notices"); }, [hash]);
  useEffect(() => {
    if (tab === "notices" && me?.unread_notifications) markRead.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, me?.unread_notifications]);

  const site = useSite();
  if (!me || !reg) return null;
  const label = (k: string) => k === TEACHER_REQUEST ? "Teacher (make classes)" : reg.limits.find((s) => s.key === k)?.label ?? k;
  return (
    <Stack>
      <PageTitle title="My plan & usage">
        <Badge size="lg" variant="light">{me.plan_name} plan</Badge>
        {!site.classes ? null : me.is_teacher ? <Badge size="lg" variant="light" color="teal">Teacher</Badge>
          : <Button variant="default" onClick={() => setAskingTeach(true)} data-testid="account-ask-teach">I want to teach</Button>}
      </PageTitle>
      <Text size="sm" data-testid="plan-source">{me.plan_group
        ? <>Your limits: <b>{me.plan_group.name}</b>{me.plan_group.own_values ? `'s values of the ${me.plan_name} plan`
          : ` (the site's ${me.plan_name} plan)`}; your usage counts against {me.plan_group.name}'s pool.</>
        : <>Your limits: the site's {me.plan_name} plan.</>}</Text>
      {me.plan_group?.pool && <Text size="xs" c="dimmed" data-testid="plan-pool">{me.plan_group.name}'s pool:{" "}
        {Object.entries(me.plan_group.pool.caps).map(([k, cap]) => `${({ cpu_hours_month: "CPU-h this month",
          storage_mb: "storage MB", jobs_per_day: "jobs today" } as Record<string, string>)[k] ?? k} ${me.plan_group!.pool!.usage[k] ?? 0} of ${cap}`).join(" · ")}</Text>}
      {(me.organization || me.country) && (
        <Text size="sm" c="dimmed" data-testid="my-affiliation">
          {[me.organization, me.country].filter(Boolean).join(" · ")}
          {accountUrl && <> · <Anchor href={accountUrl} size="sm">change</Anchor></>}
        </Text>
      )}
      <UsageMeters me={me} />
      <Tabs value={tab} onChange={setTab}>
        <Tabs.List>
          <Tabs.Tab value="plan">What my plan includes</Tabs.Tab>
          <Tabs.Tab value="requests">My requests</Tabs.Tab>
          <Tabs.Tab value="notices">Notices {me.unread_notifications ? <Badge size="xs" ml={4}>{me.unread_notifications}</Badge> : null}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="plan" pt="md">
          <LimitsTable limits={me.limits} specs={reg.limits} overrides={me.overrides} onRequest={setRequesting} />
        </Tabs.Panel>
        <Tabs.Panel value="requests" pt="md">
          <Card withBorder>
            {!requests.data?.length ? <Text c="dimmed" size="sm">No requests yet.</Text> : (
              <Table>
                <Table.Thead><Table.Tr><Table.Th>For</Table.Th><Table.Th>Asked</Table.Th><Table.Th>Status</Table.Th><Table.Th>Note</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {requests.data.map((r) => (
                    <Table.Tr key={r.id}>
                      <Table.Td>{label(r.limit_key)}{r.requested_value ? `: ${r.requested_value}` : ""}</Table.Td>
                      <Table.Td>{formatDate(r.created_at)}</Table.Td>
                      <Table.Td><Badge color={r.status === "approved" ? "teal" : r.status === "rejected" ? "red" : "gray"} variant="light">{r.status}</Badge></Table.Td>
                      <Table.Td><Text size="sm">{r.decision_note}</Text></Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            )}
          </Card>
        </Tabs.Panel>
        <Tabs.Panel value="notices" pt="md">
          <Stack>
            {site.classes && <EmailNoticesSwitch on={me.email_notices !== false} />}
            {!notices.data?.length && <Text c="dimmed" size="sm">No notices.</Text>}
            {notices.data?.map((n) => (
              <Card withBorder key={n.id}>
                <Group justify="space-between">
                  <Text fw={600}>{n.title}</Text>
                  <Text size="xs" c="dimmed">{formatDate(n.created_at, true)}</Text>
                </Group>
                {n.body && <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>{n.body}</Text>}
                <NoticeActions n={n} />
              </Card>
            ))}
          </Stack>
        </Tabs.Panel>
      </Tabs>
      {requesting && <RequestAccessModal limitKey={requesting} opened onClose={() => setRequesting(null)} />}
      <AskToTeachModal opened={askingTeach} onClose={() => setAskingTeach(false)} />
    </Stack>
  );
}

/** Where a notice's link leads, in words. */
export function linkLabel(link: string): string {
  if (/^\/classes\/[^/?]+\?tab=people/.test(link)) return "Open the requests";
  if (/^\/classes\/[^/?]+/.test(link)) return "Open the class";
  if (link === "/classes") return "Classes";
  if (link.startsWith("/assignments/")) return "Open the assignment";
  if (/^\/m\/[^/]+\/examples\/[^/]+/.test(link)) return "Open the illustrative project";
  if (/^\/m\/[^/]+\/examples/.test(link)) return "Illustrative projects";
  if (link.startsWith("/projects/")) return "Open the project";
  if (link === "/projects") return "Projects";
  if (link === "/account") return "My plan & usage";
  if (link === "/") return "Illustrative projects (Home)";
  return "Open";
}

/** A notice's next step: Accept / Decline for an invitation still open (or why it is hidden), else its link. */
export function NoticeActions({ n }: { n: Notice }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const answer = useMutation({
    mutationFn: (yes: boolean) => post(`/me/invitations/${n.ref}/${yes ? "accept" : "decline"}`, {}),
    onSuccess: (_r, yes) => {
      for (const k of ["notices", "invitations", "projects"]) qc.invalidateQueries({ queryKey: [k] });
      if (yes) nav(`/projects/${n.ref}`); else notifyOk("Invitation declined.");
    },
    onError: (e) => notifyError(e),
  });
  if (n.kind === "invitation" && n.ref && n.invitation && n.invitation !== "done") {
    return (
      <Group gap="xs" mt="xs" data-testid={`notice-actions-${n.id}`}>
        <Button size="xs" variant="default" onClick={() => answer.mutate(false)} loading={answer.isPending}>Decline</Button>
        {n.invitation === "pending"
          ? <Button size="xs" onClick={() => answer.mutate(true)} loading={answer.isPending}
              data-testid={`notice-accept-${n.id}`}>Accept</Button>
          : <Text size="xs" c="dimmed" data-testid={`notice-hidden-${n.id}`}>{n.hidden_reason || "hidden for now"}</Text>}
      </Group>
    );
  }
  if (!n.link || (n.kind === "invitation" && n.invitation === "done")) return null;
  return (
    <Group mt="xs"><Button size="xs" variant="light" component={Link} to={n.link}
      data-testid={`notice-link-${n.id}`}>{linkLabel(n.link)}</Button></Group>
  );
}

/** Class notices (a new assignment, due-date reminders and changes) also by e-mail, when the server sends mail. */
export function EmailNoticesSwitch({ on }: { on: boolean }) {
  const qc = useQueryClient();
  const set = useMutation({ mutationFn: (v: boolean) => patch("/me", { email_notices: v }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }), onError: (e) => notifyError(e) });
  return <Switch checked={on} disabled={set.isPending} onChange={(e) => set.mutate(e.currentTarget.checked)}
    data-testid="email-notices" label="Class notices also by e-mail (a new assignment, due-date reminders and changes)" />;
}
