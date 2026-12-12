import React, { useMemo, useRef, useEffect } from 'react';
import * as THREE from 'three';
import { Canvas, useFrame } from '@react-three/fiber';
import { Html, Line, OrbitControls, Stars } from '@react-three/drei';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { WorkflowNode } from '../../services/workflowAnalyticsClient';

interface Shipment3DGraphProps {
  nodes: WorkflowNode[];
  selectedStageId?: string | null;
  onSelectStage?: (stageId: string) => void;
  throughputScale?: number;
  replayNonce?: number;
  darkMode?: boolean;
}

const STAGE_POSITIONS: Record<string, [number, number, number]> = {
  'STG-1': [-6.0, 0.3, 0.0],
  'STG-2': [-3.0, 1.85, -1.3],
  'STG-3': [-2.6, -1.45, 1.4],
  'STG-4': [0.4, -0.35, 0.9],
  'STG-5': [3.3, 0.9, -0.7],
  'STG-6': [6.2, 0.25, 0.2],
};

function getNodeColor(node: WorkflowNode): string {
  if (node.computedState === 'BLOCKED') return '#ef4444';
  if (node.computedState === 'COMPLETED' || node.computedState === 'READY') return '#22c55e';
  if (node.computedState === 'ACTIVE') return '#f59e0b';
  if (node.isCriticalPath) return '#ef4444';
  return '#64748b';
}

interface StageSphereProps {
  node: WorkflowNode;
  position: [number, number, number];
  radius: number;
  isSelected: boolean;
  onSelect?: (stageId: string) => void;
  darkMode: boolean;
}

const StageSphere: React.FC<StageSphereProps> = ({
  node,
  position,
  radius,
  isSelected,
  onSelect,
  darkMode,
}) => {
  const ringRef = useRef<THREE.Mesh>(null);
  const coreRef = useRef<THREE.Mesh>(null);
  const color = getNodeColor(node);
  const shouldPulse = node.computedState === 'BLOCKED' || node.isCriticalPath;

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (ringRef.current) {
      ringRef.current.rotation.z = t * 0.8;
      ringRef.current.rotation.x = Math.sin(t * 0.5) * 0.35;
      if (shouldPulse) {
        const s = 1 + Math.sin(t * 3.4) * 0.14;
        ringRef.current.scale.set(s, s, s);
      }
    }
    if (coreRef.current && isSelected) {
      const s = 1 + Math.sin(t * 4) * 0.06;
      coreRef.current.scale.set(s, s, s);
    }
  });

  return (
    <group position={position}>
      <mesh
        ref={coreRef}
        onClick={(e) => {
          e.stopPropagation();
          onSelect?.(node.stageId);
        }}
      >
        <sphereGeometry args={[radius, 32, 32]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={shouldPulse ? 0.65 : isSelected ? 0.55 : 0.3}
          roughness={0.28}
          metalness={0.35}
        />
      </mesh>

      {(shouldPulse || isSelected) && (
        <mesh ref={ringRef}>
          <torusGeometry args={[radius * 1.48, 0.045, 16, 48]} />
          <meshBasicMaterial
            color={node.computedState === 'BLOCKED' ? '#ef4444' : isSelected ? '#38bdf8' : '#f97316'}
            wireframe={shouldPulse}
            transparent
            opacity={0.9}
          />
        </mesh>
      )}

      <Html
        position={[0, radius + 0.55, 0]}
        center
        distanceFactor={11}
        style={{ pointerEvents: 'none' }}
      >
        <div
          className={`whitespace-nowrap rounded px-2 py-1 text-[10px] font-medium shadow-md border ${
            darkMode
              ? 'bg-slate-900/90 text-slate-100 border-slate-700'
              : 'bg-white/95 text-slate-900 border-stone-300'
          }`}
        >
          <div className="flex items-center gap-1.5">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: color }}
            />
            <span className="font-semibold">
              {node.stepNumber}. {node.role}
            </span>
          </div>
          <div className="mt-0.5 text-[9px] opacity-80">
            {node.computedState} · Slack {node.slackHours}h
            {node.isCriticalPath ? ' · CPM' : ''}
          </div>
        </div>
      </Html>
    </group>
  );
};

interface AnimatedEdgeProps {
  from: [number, number, number];
  to: [number, number, number];
  critical: boolean;
  blocked: boolean;
  replayNonce: number;
  index: number;
}

const AnimatedEdge: React.FC<AnimatedEdgeProps> = ({
  from,
  to,
  critical,
  blocked,
  replayNonce,
  index,
}) => {
  const pulseRef = useRef<THREE.Mesh>(null);

  const { curve, points, tubeGeo } = useMemo(() => {
    const start = new THREE.Vector3(...from);
    const end = new THREE.Vector3(...to);
    const mid = start.clone().lerp(end, 0.5);
    mid.y += 0.45;
    const c = new THREE.CatmullRomCurve3([start, mid, end]);
    const pts = c.getPoints(32).map((p) => [p.x, p.y, p.z] as [number, number, number]);
    const geo = new THREE.TubeGeometry(c, 28, critical ? 0.055 : 0.032, 8, false);
    return { curve: c, points: pts, tubeGeo: geo };
  }, [from, to, critical]);

  useEffect(() => {
    return () => {
      tubeGeo.dispose();
    };
  }, [tubeGeo]);

  useFrame(({ clock }) => {
    if (!pulseRef.current) return;
    const speed = replayNonce > 0 ? 0.55 : 0.28;
    const t = ((clock.getElapsedTime() * speed + index * 0.17) % 1 + 1) % 1;
    const pos = curve.getPointAt(t);
    pulseRef.current.position.copy(pos);
  });

  const edgeColor = blocked ? '#ef4444' : critical ? '#f97316' : '#38bdf8';

  return (
    <group>
      <mesh geometry={tubeGeo}>
        <meshStandardMaterial
          color={edgeColor}
          emissive={edgeColor}
          emissiveIntensity={critical ? 0.5 : 0.2}
          transparent
          opacity={critical ? 0.82 : 0.45}
        />
      </mesh>
      <Line points={points} color={edgeColor} lineWidth={1.2} transparent opacity={0.6} />
      <mesh ref={pulseRef}>
        <sphereGeometry args={[critical ? 0.13 : 0.095, 16, 16]} />
        <meshBasicMaterial color={blocked ? '#fca5a5' : '#fef08a'} />
      </mesh>
    </group>
  );
};

interface SceneContentProps {
  nodes: WorkflowNode[];
  selectedStageId?: string | null;
  onSelectStage?: (stageId: string) => void;
  throughputScale: number;
  replayNonce: number;
  darkMode: boolean;
}

const ConstellationScene: React.FC<SceneContentProps> = ({
  nodes,
  selectedStageId,
  onSelectStage,
  throughputScale,
  replayNonce,
  darkMode,
}) => {
  const controlsRef = useRef<OrbitControlsImpl>(null);
  const desiredTarget = useRef(new THREE.Vector3(0, 0.15, 0));
  const replayStartRef = useRef<number>(0);

  useEffect(() => {
    if (selectedStageId && STAGE_POSITIONS[selectedStageId]) {
      const [x, y, z] = STAGE_POSITIONS[selectedStageId];
      desiredTarget.current.set(x * 0.55, y * 0.4, z * 0.55);
    } else {
      desiredTarget.current.set(0, 0.15, 0);
    }
  }, [selectedStageId]);

  useEffect(() => {
    if (replayNonce > 0) {
      replayStartRef.current = performance.now();
    }
  }, [replayNonce]);

  useFrame(({ camera }) => {
    if (!controlsRef.current) return;
    if (replayNonce > 0) {
      const elapsedSec = (performance.now() - replayStartRef.current) / 1000;
      if (elapsedSec < 4.5) {
        const progress = elapsedSec / 4.5;
        const targetX = -5.5 + progress * 11.0;
        desiredTarget.current.set(targetX * 0.65, 0.2, 0);
        camera.position.lerp(new THREE.Vector3(targetX * 0.4, 3.6, 11.2), 0.045);
      }
    }
    controlsRef.current.target.lerp(desiredTarget.current, 0.08);
    controlsRef.current.update();
  });

  const edges = useMemo(() => {
    const out: Array<{
      id: string;
      from: [number, number, number];
      to: [number, number, number];
      critical: boolean;
      blocked: boolean;
    }> = [];
    const byId = new Map(nodes.map((n) => [n.stageId, n]));
    for (const node of nodes) {
      for (const predId of node.predecessors) {
        const pred = byId.get(predId);
        const from = STAGE_POSITIONS[predId];
        const to = STAGE_POSITIONS[node.stageId];
        if (!from || !to) continue;
        out.push({
          id: `${predId}->${node.stageId}`,
          from,
          to,
          critical: Boolean(node.isCriticalPath && pred?.isCriticalPath),
          blocked: node.computedState === 'BLOCKED' || pred?.computedState === 'BLOCKED',
        });
      }
    }
    return out;
  }, [nodes]);

  return (
    <>
      <ambientLight intensity={darkMode ? 0.55 : 0.85} />
      <pointLight position={[8, 9, 8]} intensity={1.4} color="#fff7ed" />
      <pointLight position={[-8, -5, -6]} intensity={0.75} color="#38bdf8" />
      {darkMode && <Stars radius={45} depth={20} count={900} factor={2.5} fade speed={0.5} />}

      <gridHelper
        args={[22, 22, darkMode ? '#1e293b' : '#d6d3cd', darkMode ? '#0f172a' : '#e7e5e0']}
        position={[0, -2.5, 0]}
      />

      {edges.map((e, idx) => (
        <AnimatedEdge
          key={e.id}
          from={e.from}
          to={e.to}
          critical={e.critical}
          blocked={e.blocked}
          replayNonce={replayNonce}
          index={idx}
        />
      ))}

      {nodes.map((node) => {
        const pos = STAGE_POSITIONS[node.stageId] ?? [0, 0, 0];
        const baseRadius = 0.42 + (node.durationHours / 30) * 0.14;
        const scaledRadius = Math.min(0.82, Math.max(0.38, baseRadius * throughputScale));
        return (
          <StageSphere
            key={node.stageId}
            node={node}
            position={pos}
            radius={scaledRadius}
            isSelected={selectedStageId === node.stageId}
            onSelect={onSelectStage}
            darkMode={darkMode}
          />
        );
      })}

      <OrbitControls
        ref={controlsRef}
        enableDamping
        dampingFactor={0.08}
        minDistance={6}
        maxDistance={22}
      />
    </>
  );
};

class CanvasErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full items-center justify-center p-6 text-center text-xs text-slate-400">
          3D WebGL context unavailable on this device. Switch to 2D analytics view above.
        </div>
      );
    }
    return this.props.children;
  }
}

export const Shipment3DGraph: React.FC<Shipment3DGraphProps> = ({
  nodes,
  selectedStageId,
  onSelectStage,
  throughputScale = 1,
  replayNonce = 0,
  darkMode = true,
}) => {
  return (
    <div
      className={`relative h-[380px] w-full overflow-hidden rounded border ${
        darkMode
          ? 'border-slate-800 bg-[#070B14]'
          : 'border-[#DDD8D0] bg-[#F2EFE9]'
      }`}
    >
      <CanvasErrorBoundary>
        <Canvas camera={{ position: [0, 3.2, 12.2], fov: 46 }}>
          <ConstellationScene
            nodes={nodes}
            selectedStageId={selectedStageId}
            onSelectStage={onSelectStage}
            throughputScale={throughputScale}
            replayNonce={replayNonce}
            darkMode={darkMode}
          />
        </Canvas>
      </CanvasErrorBoundary>

      {/* Legend Overlay */}
      <div
        className={`pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-3 rounded px-3 py-1.5 text-[11px] border backdrop-blur-sm ${
          darkMode
            ? 'border-slate-700/80 bg-slate-950/75 text-slate-200'
            : 'border-stone-300 bg-white/85 text-stone-800'
        }`}
      >
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#22c55e]" /> Approved / Ready
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#f59e0b]" /> Active
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#ef4444]" /> Blocked / Critical Path
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#64748b]" /> Locked
        </span>
      </div>
    </div>
  );
};
