// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The 3D lattice (three.js via react-three-fiber), loaded only when a lattice view is opened (see Lattice.tsx).
// Atoms are one instanced mesh (ghost atoms - partners outside the drawn cells - another, translucent), bonds an
// instanced mesh of cylinders. Hover an atom for its tooltip; click an atom, or a bond or the space near one (the
// nearest bond within a few pixels on screen is picked).
import { GizmoHelper, GizmoViewport, Html, OrbitControls, OrthographicCamera, PerspectiveCamera } from "@react-three/drei";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { useComputedColorScheme } from "@mantine/core";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { translate, type DrawAtom, type DrawBond, type Vec3 } from "../lib/lattice";

export type ViewDir = "free" | "a" | "b" | "c" | "x" | "y" | "z";

export interface LatticeCanvasProps {
  atoms: DrawAtom[];
  bonds: DrawBond[];
  lattice: Vec3[];
  repeat?: Vec3;
  showCell?: boolean;
  showAxes?: boolean;
  showLabels?: boolean;
  atomScale?: number;
  bondRadius?: number;
  halfBonds?: boolean;                 // colour each half of a bond by its atom (else DrawBond.color)
  view?: ViewDir;
  ortho?: boolean;
  resetKey?: number;
  selectedAtom?: string | null;
  highlightBonds?: Set<number>;        // DrawBond.bond values drawn highlighted
  dimOthers?: boolean;                 // with highlights: fade the other bonds
  onAtomClick?: (a: DrawAtom) => void;
  onBondClick?: (bond: number | null) => void;
  tooltip?: (a: DrawAtom) => ReactNode;
  height?: number;
  canvasRef?: (c: HTMLCanvasElement | null) => void;
}

const SPHERE = new THREE.SphereGeometry(1, 28, 18);
const CYL = new THREE.CylinderGeometry(1, 1, 1, 14, 1);
const UP = new THREE.Vector3(0, 1, 0);

function bounds(atoms: DrawAtom[]): { centre: THREE.Vector3; radius: number } {
  if (!atoms.length) return { centre: new THREE.Vector3(), radius: 5 };
  const box = new THREE.Box3();
  for (const a of atoms) box.expandByPoint(new THREE.Vector3(...a.pos));
  const centre = box.getCenter(new THREE.Vector3());
  let r = 0;
  for (const a of atoms) r = Math.max(r, centre.distanceTo(new THREE.Vector3(...a.pos)) + a.radius * 0.5);
  return { centre, radius: Math.max(r, 2) };
}

function viewVectors(view: ViewDir, lattice: Vec3[]): { dir: THREE.Vector3; up: THREE.Vector3 } {
  const v = (x: Vec3) => new THREE.Vector3(...x).normalize();
  const a = v(lattice[0]), b = v(lattice[1]), c = v(lattice[2]);
  switch (view) {
    case "a": return { dir: a, up: c };
    case "b": return { dir: b, up: c };
    case "c": return { dir: c, up: b };
    case "x": return { dir: new THREE.Vector3(1, 0, 0), up: new THREE.Vector3(0, 0, 1) };
    case "y": return { dir: new THREE.Vector3(0, 1, 0), up: new THREE.Vector3(0, 0, 1) };
    case "z": return { dir: new THREE.Vector3(0, 0, 1), up: new THREE.Vector3(0, 1, 0) };
    default: return { dir: new THREE.Vector3(1.0, -1.6, 0.9).normalize(), up: new THREE.Vector3(0, 0, 1) };
  }
}

/** Points the camera at the drawn atoms along the chosen direction (again when the view, the cell or "reset" change). */
function CameraRig({ atoms, lattice, view, ortho, resetKey }: { atoms: DrawAtom[]; lattice: Vec3[]; view: ViewDir; ortho: boolean; resetKey: number }) {
  const { camera, controls, size } = useThree() as unknown as { camera: THREE.Camera; controls: { target: THREE.Vector3; update: () => void } | null; size: { width: number; height: number } };
  const sig = `${atoms.length}:${atoms[0]?.key ?? ""}:${atoms[atoms.length - 1]?.key ?? ""}`;
  useEffect(() => {
    const { centre, radius } = bounds(atoms);
    let { dir, up } = viewVectors(view, lattice);
    if (Math.abs(dir.dot(up)) > 0.98) up = new THREE.Vector3(0, 1, 0);
    const dist = ortho ? radius * 6 : radius / Math.sin((35 / 2) * Math.PI / 180) * 1.08;
    camera.position.copy(centre.clone().add(dir.clone().multiplyScalar(dist)));
    camera.up.copy(up);
    camera.lookAt(centre);
    if (camera instanceof THREE.OrthographicCamera) {
      camera.zoom = Math.min(size.width, size.height) / (2.25 * radius);
      camera.near = -radius * 20;
      camera.far = radius * 40;
      camera.updateProjectionMatrix();
    } else if (camera instanceof THREE.PerspectiveCamera) {
      camera.near = 0.05;
      camera.far = dist * 10 + radius * 10;
      camera.updateProjectionMatrix();
    }
    if (controls) { controls.target.copy(centre); controls.update(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, view, ortho, resetKey, controls, camera]);
  return null;
}

function AtomMesh({ atoms, scale, ghost, onHover }: {
  atoms: DrawAtom[]; scale: number; ghost: boolean; onHover: (a: DrawAtom | null) => void;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D();
    const col = new THREE.Color();
    atoms.forEach((a, n) => {
      o.position.set(...a.pos);
      o.scale.setScalar(Math.max(0.12, a.radius * scale));
      o.updateMatrix();
      m.setMatrixAt(n, o.matrix);
      m.setColorAt(n, col.set(a.color));
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
  }, [atoms, scale]);
  if (!atoms.length) return null;
  return (
    <instancedMesh key={atoms.length} ref={ref} args={[SPHERE, undefined, atoms.length]}
      onPointerMove={(e: ThreeEvent<PointerEvent>) => { e.stopPropagation(); if (e.instanceId != null) onHover(atoms[e.instanceId]); }}
      onPointerOut={() => onHover(null)}>
      <meshStandardMaterial roughness={0.45} metalness={0.05} transparent={ghost} opacity={ghost ? 0.35 : 1} depthWrite={!ghost} />
    </instancedMesh>
  );
}

function BondMesh({ bonds, atoms, radius, half, highlight, dim }: {
  bonds: DrawBond[]; atoms: Map<string, DrawAtom>; radius: number; half: boolean; highlight?: Set<number>; dim: boolean;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const pieces = useMemo(() => {
    const out: { from: THREE.Vector3; to: THREE.Vector3; color: string; r: number; faded: boolean }[] = [];
    for (const b of bonds) {
      const p = new THREE.Vector3(...b.from), q = new THREE.Vector3(...b.to);
      const hi = !!highlight?.has(b.bond);
      const r = radius * (hi ? 1.9 : 1);
      const faded = dim && !!highlight?.size && !hi;
      if (half && !hi) {
        const mid = p.clone().add(q).multiplyScalar(0.5);
        out.push({ from: p, to: mid, color: atoms.get(b.a)?.color ?? "#999", r, faded });
        out.push({ from: mid, to: q, color: atoms.get(b.b)?.color ?? "#999", r, faded });
      } else {
        out.push({ from: p, to: q, color: hi ? "#f2c200" : b.color ?? "#9aa0a6", r, faded });
      }
    }
    return out;
  }, [bonds, atoms, radius, half, highlight, dim]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D();
    const col = new THREE.Color();
    pieces.forEach((s, n) => {
      const d = s.to.clone().sub(s.from);
      o.position.copy(s.from.clone().add(s.to).multiplyScalar(0.5));
      o.quaternion.setFromUnitVectors(UP, d.clone().normalize());
      o.scale.set(s.r, d.length(), s.r);
      o.updateMatrix();
      m.setMatrixAt(n, o.matrix);
      m.setColorAt(n, s.faded ? col.set(s.color).lerp(new THREE.Color("#888888"), 0.75) : col.set(s.color));
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
  }, [pieces]);
  if (!pieces.length) return null;
  return (
    <instancedMesh key={pieces.length} ref={ref} args={[CYL, undefined, pieces.length]} raycast={() => null}>
      <meshStandardMaterial roughness={0.5} />
    </instancedMesh>
  );
}

function CellLines({ lattice, repeat, color }: { lattice: Vec3[]; repeat: Vec3; color: string }) {
  const geo = useMemo(() => {
    const pts: number[] = [];
    const edges = (n: Vec3) => {
      const corner = (i: number, j: number, k: number) => translate(lattice, [i * n[0], j * n[1], k * n[2]]);
      const c = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 1, 1], [1, 1, 1]];
      const pairs = [[0, 1], [0, 2], [0, 3], [1, 4], [1, 5], [2, 4], [2, 6], [3, 5], [3, 6], [4, 7], [5, 7], [6, 7]];
      for (const [x, y] of pairs) pts.push(...corner(c[x][0], c[x][1], c[x][2]), ...corner(c[y][0], c[y][1], c[y][2]));
    };
    edges([1, 1, 1]);
    if (repeat.some((n) => n > 1)) edges(repeat);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return { g };
  }, [lattice, repeat]);
  return (
    <group>
      <lineSegments geometry={geo.g}>
        <lineBasicMaterial color={color} transparent opacity={0.85} />
      </lineSegments>
    </group>
  );
}

function LatticeArrows({ lattice, color, overlay }: { lattice: Vec3[]; color: string; overlay: React.RefObject<HTMLDivElement | null> }) {
  const arrows = useMemo(() => lattice.map((v, i) => {
    const d = new THREE.Vector3(...v);
    const len = d.length();
    const h = new THREE.ArrowHelper(d.clone().normalize(), new THREE.Vector3(), Math.min(len, 6), ["#d23f3f", "#2f9e44", "#2a78d6"][i],
      Math.min(0.5, len * 0.12), Math.min(0.3, len * 0.07));
    return { h, tip: d.clone().normalize().multiplyScalar(Math.min(len, 6) + 0.35), name: "abc"[i] };
  }), [lattice]);
  return (
    <group>
      {arrows.map((a) => (
        <group key={a.name}>
          <primitive object={a.h} />
          <Html portal={overlay as React.RefObject<HTMLElement>} position={a.tip.toArray()} center style={{ pointerEvents: "none" }}>
            <span style={{ font: "italic 600 13px serif", color }}>{a.name}</span>
          </Html>
        </group>
      ))}
    </group>
  );
}

/** Click handling for the whole canvas: an atom under the pointer, else the nearest bond on screen (within 16 px). */
function Picker({ bonds, hovered, onAtomClick, onBondClick }: {
  bonds: DrawBond[]; hovered: React.MutableRefObject<DrawAtom | null>; onAtomClick?: (a: DrawAtom) => void;
  onBondClick?: (b: number | null) => void;
}) {
  const { camera, gl, size } = useThree();
  useEffect(() => {
    const el = gl.domElement;
    let down: [number, number] | null = null;
    const pd = (e: PointerEvent) => { down = [e.clientX, e.clientY]; };
    const pu = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
      down = null;
      if (hovered.current) { onAtomClick?.(hovered.current); return; }
      if (!onBondClick) return;
      const rect = el.getBoundingClientRect();
      const px = e.clientX - rect.left, py = e.clientY - rect.top;
      const proj = (p: Vec3) => {
        const v = new THREE.Vector3(...p).project(camera);
        return [(v.x + 1) / 2 * size.width, (1 - v.y) / 2 * size.height, v.z] as const;
      };
      let best: number | null = null, bestD = 16;
      for (const b of bonds) {
        const A = proj(b.from), B = proj(b.to);
        if (A[2] > 1 || B[2] > 1) continue;
        const dx = B[0] - A[0], dy = B[1] - A[1];
        const t = Math.max(0, Math.min(1, ((px - A[0]) * dx + (py - A[1]) * dy) / (dx * dx + dy * dy || 1)));
        const d = Math.hypot(px - (A[0] + t * dx), py - (A[1] + t * dy));
        if (d < bestD) { bestD = d; best = b.bond; }
      }
      onBondClick(best);
    };
    el.addEventListener("pointerdown", pd);
    el.addEventListener("pointerup", pu);
    return () => { el.removeEventListener("pointerdown", pd); el.removeEventListener("pointerup", pu); };
  }, [bonds, camera, gl, size, hovered, onAtomClick, onBondClick]);
  return null;
}

/** The moments of the atoms that have one: arrows along z (up red, down blue), length by |moment|. */
function MomentArrows({ atoms, scale }: { atoms: DrawAtom[]; scale: number }) {
  const shown = atoms.filter((a) => a.moment);
  if (!shown.length) return null;
  const biggest = Math.max(...shown.map((a) => Math.abs(a.moment!)));
  return (
    <>
      {shown.map((a) => {
        const up = a.moment! > 0;
        const r = Math.max(0.12, a.radius * scale);
        const len = r * (1.2 + 1.3 * Math.abs(a.moment!) / biggest);
        const color = up ? "#e03131" : "#1c7ed6";
        return (
          <group key={a.key} position={a.pos} rotation={[up ? Math.PI / 2 : -Math.PI / 2, 0, 0]}>
            <mesh position={[0, r + len / 2, 0]} raycast={() => null}>
              <cylinderGeometry args={[r * 0.12, r * 0.12, len, 12]} />
              <meshStandardMaterial color={color} roughness={0.4} />
            </mesh>
            <mesh position={[0, r + len + r * 0.25, 0]} raycast={() => null}>
              <coneGeometry args={[r * 0.3, r * 0.5, 16]} />
              <meshStandardMaterial color={color} roughness={0.4} />
            </mesh>
          </group>
        );
      })}
    </>
  );
}

export default function LatticeCanvas(p: LatticeCanvasProps) {
  const dark = useComputedColorScheme("light") === "dark";
  const ink = dark ? "#c9c9cf" : "#3d3d45";
  const [hover, setHover] = useState<DrawAtom | null>(null);
  const hoveredRef = useRef<DrawAtom | null>(null);
  const overlay = useRef<HTMLDivElement | null>(null);      // the labels and the tooltip live here (not in three's own div)
  hoveredRef.current = hover;
  const solid = useMemo(() => p.atoms.filter((a) => !a.ghost), [p.atoms]);
  const ghosts = useMemo(() => p.atoms.filter((a) => a.ghost), [p.atoms]);
  const byKey = useMemo(() => new Map(p.atoms.map((a) => [a.key, a])), [p.atoms]);
  const scale = p.atomScale ?? 0.35;
  const selected = p.selectedAtom ? byKey.get(p.selectedAtom) : undefined;
  const home = p.showLabels ? solid.filter((a) => a.cell.every((c) => c === 0)).slice(0, 80) : [];
  const repeat = p.repeat ?? [1, 1, 1];
  return (
    <div style={{ height: p.height ?? 440, position: "relative", cursor: hover ? "pointer" : "grab", borderRadius: 6,
      background: dark ? "#1d1e22" : "#fbfbfc", border: `1px solid ${dark ? "#36373d" : "#e3e4e8"}` }}>
      <Canvas dpr={[1, 2]} gl={{ preserveDrawingBuffer: true, antialias: true }}
        onCreated={(s) => p.canvasRef?.(s.gl.domElement)} onPointerMissed={() => setHover(null)}>
        {p.ortho ? <OrthographicCamera makeDefault /> : <PerspectiveCamera makeDefault fov={35} />}
        <OrbitControls makeDefault enableDamping={false} />
        <ambientLight intensity={dark ? 0.55 : 0.65} />
        <directionalLight position={[10, -14, 18]} intensity={1.6} />
        <directionalLight position={[-12, 10, -6]} intensity={0.55} />
        <CameraRig atoms={p.atoms} lattice={p.lattice} view={p.view ?? "free"} ortho={!!p.ortho} resetKey={p.resetKey ?? 0} />
        <AtomMesh atoms={solid} scale={scale} ghost={false} onHover={setHover} />
        <AtomMesh atoms={ghosts} scale={scale} ghost onHover={setHover} />
        <MomentArrows atoms={solid} scale={scale} />
        <BondMesh bonds={p.bonds} atoms={byKey} radius={p.bondRadius ?? 0.09} half={!!p.halfBonds} highlight={p.highlightBonds}
          dim={!!p.dimOthers} />
        {p.showCell !== false && <CellLines lattice={p.lattice} repeat={repeat} color={ink} />}
        {p.showAxes !== false && <LatticeArrows lattice={p.lattice} color={ink} overlay={overlay} />}
        {selected && (
          <mesh position={selected.pos} scale={Math.max(0.12, selected.radius * scale) * 1.35}>
            <sphereGeometry args={[1, 24, 16]} />
            <meshBasicMaterial color="#f2c200" transparent opacity={0.35} depthWrite={false} />
          </mesh>
        )}
        {home.map((a) => (
          <Html portal={overlay as React.RefObject<HTMLElement>} key={a.key} position={a.pos} center style={{ pointerEvents: "none" }} zIndexRange={[10, 0]}>
            <span style={{ font: "600 11px sans-serif", color: ink, textShadow: dark ? "0 0 3px #000" : "0 0 3px #fff",
              transform: "translateY(-14px)", display: "inline-block" }}>{a.label}</span>
          </Html>
        ))}
        {hover && p.tooltip && (
          <Html portal={overlay as React.RefObject<HTMLElement>} position={hover.pos} style={{ pointerEvents: "none" }} zIndexRange={[100, 50]}>
            <div style={{ transform: "translate(12px, -50%)", background: dark ? "rgba(30,31,35,0.95)" : "rgba(255,255,255,0.97)",
              color: dark ? "#e4e4e7" : "#222", border: `1px solid ${dark ? "#4a4b52" : "#d0d1d6"}`, borderRadius: 6, padding: "6px 8px",
              font: "12px sans-serif", whiteSpace: "nowrap", boxShadow: "0 2px 8px rgba(0,0,0,0.15)" }}>{p.tooltip(hover)}</div>
          </Html>
        )}
        <Picker bonds={p.bonds} hovered={hoveredRef} onAtomClick={p.onAtomClick} onBondClick={p.onBondClick} />
        {p.showAxes !== false && (
          <GizmoHelper alignment="bottom-left" margin={[52, 52]}>
            <GizmoViewport axisColors={["#d23f3f", "#2f9e44", "#2a78d6"]} labelColor="#fff" />
          </GizmoHelper>
        )}
      </Canvas>
      <div ref={overlay} style={{ position: "absolute", inset: 0, pointerEvents: "none", overflow: "hidden" }} />
    </div>
  );
}
