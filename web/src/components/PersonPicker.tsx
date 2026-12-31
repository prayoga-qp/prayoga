// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A person by name or e-mail, with suggestions (Add a TA, Add a coordinator): from two letters the server's candidates
// route lists matching active accounts - name and e-mail - leaving out who cannot be chosen there. Choosing one sends
// their e-mail address; typing a whole address or exact name still works.
import { Autocomplete } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get } from "../lib/api";

export interface Candidate { id: number; name: string; email: string }

export function PersonPicker({ url, label, onPick, testId, w = 280 }: {
  url: string; label: string; onPick: (who: string) => void; testId?: string; w?: number;
}) {
  const [text, setText] = useState("");
  const [q] = useDebouncedValue(text.trim(), 250);
  const found = useQuery({ queryKey: ["candidates", url, q], enabled: q.length >= 2,
    queryFn: () => get<Candidate[]>(`${url}?q=${encodeURIComponent(q)}`), placeholderData: (p) => p });
  const options = (q.length >= 2 ? found.data ?? [] : []).map((c) => ({ value: c.email, label: `${c.name} <${c.email}>` }));
  return (
    <Autocomplete size="xs" w={w} label={label} placeholder="name or e-mail address" value={text} data={options}
      data-testid={testId} filter={({ options: o }) => o}
      onChange={(v) => { setText(v); const m = /<([^<>]+@[^<>]+)>$/.exec(v); onPick(m ? m[1] : v); }} />
  );
}
