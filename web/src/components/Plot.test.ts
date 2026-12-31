// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { imageName, themeData, themeLayout } from "./Plot";

describe("plots in light and dark", () => {
  const layout = {
    title: { text: "Energy <b>levels</b>", font: { size: 14 } },
    xaxis: { title: { text: "B" }, gridcolor: "#e6e6e6" }, yaxis2: { zerolinecolor: "#888" },
    legend: { bgcolor: "rgba(255,255,255,0.7)" },
    annotations: [
      { text: "box", bgcolor: "whitesmoke", bordercolor: "#999", font: { size: 11, color: "#222" } },
      { text: "gap", bgcolor: "rgba(255,255,255,0.7)", font: { color: "crimson" } },
      { text: "plain" },
    ],
  };
  it("leaves a light page's figure as it is", () => {
    expect(themeLayout(layout, false)).toBe(layout);
  });
  it("gives a dark page light text and axes and dark label boxes", () => {
    const d = themeLayout(layout, true);
    expect(d.font.color).toBe("#d4d4d8");
    expect(d.xaxis.gridcolor).toContain("255,255,255");
    expect(d.xaxis.title.text).toBe("B");
    expect(d.yaxis2.zerolinecolor).toContain("255,255,255");
    expect(d.legend.bgcolor).toContain("36,36,40");
    expect(d.annotations[0]).toMatchObject({ bgcolor: expect.stringContaining("36,36,40"), bordercolor: "#6b6b70", font: { color: "#e4e4e7", size: 11 } });
    expect(d.annotations[1].font.color).toBe("crimson");              // coloured text stays
    expect(d.annotations[2]).toEqual({ text: "plain" });
    expect(d.modebar.color).toBeDefined();
    expect(layout.xaxis.gridcolor).toBe("#e6e6e6");                   // the figure itself is not changed
  });
  it("names the downloaded image after the title", () => {
    expect(imageName(layout)).toBe("energy_levels");
    expect(imageName({ title: { text: "Energy Spectrum vs Magnetic Field (n=1 electrons)" } })).toBe("energy_spectrum_vs_magnetic_field_n_1_electrons");
    expect(imageName({})).toBe("plot");
  });
});

describe("themeData", () => {
  const data = [
    { y: [1], line: { color: "#0b0b0b", width: 1.5 }, name: "DFT" },
    { y: [1], line: { color: "#eb6834", dash: "dash" } },
    { y: [1], marker: { color: "black" } },
    { y: [1], marker: { color: [1, 2] } },
  ];
  it("keeps the traces on a light page", () => {
    expect(themeData(data, false)).toBe(data);
  });
  it("makes black lines light on a dark page and keeps other colours", () => {
    const d = themeData(data, true) as any[];
    expect(d[0].line.color).not.toBe("#0b0b0b");
    expect(d[0].line.width).toBe(1.5);
    expect(d[1]).toBe(data[1]);
    expect(d[3]).toBe(data[3]);
    expect((data[0] as any).line.color).toBe("#0b0b0b");
  });
});
