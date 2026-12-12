import React, { useEffect, useMemo, useState } from 'react';
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  ZoomControl,
  useMap,
} from 'react-leaflet';
import L from 'leaflet';
import { Compass, MapPin } from 'lucide-react';
import { MapMarkerKind, MapMarkerPoint, MapPolylinePath } from '../../data/mapLocations';

interface LogiMapProps {
  title: string;
  subtitle?: string;
  badgeText?: string;
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
  heightClass?: string;
  onSelectRoute?: (routeId: string) => void;
  footerRight?: React.ReactNode;
}

const MARKER_STYLES: Record<
  MapMarkerKind,
  { bg: string; border: string; text: string; short: string; legend: string }
> = {
  pickup: {
    bg: '#1A1A1A',
    border: '#FAF8F5',
    text: '#FAF8F5',
    short: 'PK',
    legend: 'Pickup',
  },
  origin_port: {
    bg: '#D94E28',
    border: '#FFFFFF',
    text: '#FFFFFF',
    short: 'POL',
    legend: 'Origin Port',
  },
  transshipment: {
    bg: '#B77924',
    border: '#FFFFFF',
    text: '#FFFFFF',
    short: 'TS',
    legend: 'Transshipment',
  },
  destination_port: {
    bg: '#28734D',
    border: '#FFFFFF',
    text: '#FFFFFF',
    short: 'POD',
    legend: 'Destination Port',
  },
  delivery: {
    bg: '#1A1A1A',
    border: '#D94E28',
    text: '#FAF8F5',
    short: 'DL',
    legend: 'Final Delivery',
  },
  customs: {
    bg: '#9A3412',
    border: '#FFFFFF',
    text: '#FFFFFF',
    short: 'CUS',
    legend: 'Customs Clearance',
  },
  vehicle: {
    bg: '#D94E28',
    border: '#1A1A1A',
    text: '#FFFFFF',
    short: 'TRK',
    legend: 'Simulated Vehicle',
  },
  vessel: {
    bg: '#D94E28',
    border: '#1A1A1A',
    text: '#FFFFFF',
    short: 'VSL',
    legend: 'Simulated Vessel',
  },
};

function createMarkerIcon(kind: MapMarkerKind): L.DivIcon {
  const st = MARKER_STYLES[kind];
  return L.divIcon({
    className: 'logi-leaflet-marker',
    html: `<div style="display:flex;align-items:center;justify-content:center;min-width:30px;height:24px;padding:0 6px;background:${st.bg};color:${st.text};border:2px solid ${st.border};font-family:JetBrains Mono,monospace;font-size:10px;font-weight:700;letter-spacing:0.04em;box-shadow:0 2px 6px rgba(0,0,0,0.28);">${st.short}</div>`,
    iconSize: [34, 24],
    iconAnchor: [17, 12],
    popupAnchor: [0, -14],
  });
}

const FitBoundsController: React.FC<{
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
}> = ({ markers, paths }) => {
  const map = useMap();

  useEffect(() => {
    const pts: [number, number][] = [];
    markers.forEach((m) => pts.push([m.lat, m.lng]));
    paths.forEach((p) => p.positions.forEach((pos) => pts.push(pos)));
    if (pts.length === 0) return;

    const bounds = L.latLngBounds(pts);
    map.fitBounds(bounds, { padding: [36, 36], maxZoom: 7 });
  }, [map, markers, paths]);

  return null;
};

export const LogiMap: React.FC<LogiMapProps> = ({
  title,
  subtitle,
  badgeText,
  markers,
  paths,
  heightClass = 'h-[300px]',
  onSelectRoute,
  footerRight,
}) => {
  const [tilesUnavailable, setTilesUnavailable] = useState(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );
  const [tileErrors, setTileErrors] = useState(0);

  const legendKinds = useMemo(
    () => Array.from(new Set(markers.map((m) => m.kind))),
    [markers]
  );

  const initialCenter = useMemo<[number, number]>(() => {
    if (markers.length === 0) return [24, 42];
    const lat = markers.reduce((s, m) => s + m.lat, 0) / markers.length;
    const lng = markers.reduce((s, m) => s + m.lng, 0) / markers.length;
    return [lat, lng];
  }, [markers]);

  const showFallback = tilesUnavailable || tileErrors >= 4;

  return (
    <section className="border border-[#DDD8D0] bg-white overflow-hidden">
      {/* Map Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DDD8D0] px-5 py-3.5 bg-[#FAF8F5]">
        <div className="flex items-start gap-2.5">
          <Compass className="h-4 w-4 text-[#D94E28] mt-0.5 shrink-0" />
          <div>
            <h3 className="font-serif text-base font-semibold text-[#1A1A1A] leading-tight">
              {title}
            </h3>
            {subtitle && (
              <p className="text-xs text-[#77736D] mt-0.5">{subtitle}</p>
            )}
          </div>
        </div>
        {badgeText && (
          <span className="border border-[#E7D39F] bg-[#FEF9EC] px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#92400E]">
            {badgeText}
          </span>
        )}
      </div>

      {/* Interactive Map Canvas / Graceful Offline Fallback */}
      <div className={`relative w-full ${heightClass} bg-[#F0EDE7]`}>
        {showFallback ? (
          <FallbackCorridorView markers={markers} paths={paths} onSelectRoute={onSelectRoute} />
        ) : (
          <MapContainer
            center={initialCenter}
            zoom={3}
            zoomControl={false}
            scrollWheelZoom={false}
            className="w-full h-full z-10"
          >
            <TileLayer
              attribution="&copy; OpenStreetMap contributors"
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              eventHandlers={{
                tileerror: () => setTileErrors((c) => c + 1),
                tileload: () => {
                  if (tileErrors > 0) setTileErrors(0);
                  if (tilesUnavailable) setTilesUnavailable(false);
                },
              }}
            />
            <ZoomControl position="topright" />
            <FitBoundsController markers={markers} paths={paths} />

            {paths.map((path) => {
              const isPrimary = path.variant === 'primary';
              const isCompleted = path.variant === 'completed';
              const color = isCompleted
                ? '#28734D'
                : isPrimary
                  ? '#D94E28'
                  : '#77746E';

              return (
                <Polyline
                  key={path.id}
                  positions={path.positions}
                  pathOptions={{
                    color,
                    weight: isPrimary || isCompleted ? 3.5 : 2,
                    opacity: isPrimary || isCompleted ? 0.92 : 0.65,
                    dashArray:
                      path.variant === 'alternative' || path.variant === 'upcoming'
                        ? '6 6'
                        : undefined,
                  }}
                  eventHandlers={
                    path.selectableRouteId && onSelectRoute
                      ? {
                          click: () => onSelectRoute(path.selectableRouteId!),
                        }
                      : undefined
                  }
                >
                  <Tooltip sticky>
                    <div className="text-xs font-medium text-[#1A1A1A]">
                      {path.label}
                      {path.meta && (
                        <div className="text-[11px] text-[#77736D]">{path.meta}</div>
                      )}
                    </div>
                  </Tooltip>
                </Polyline>
              );
            })}

            {markers.map((marker) => (
              <Marker
                key={marker.id}
                position={[marker.lat, marker.lng]}
                icon={createMarkerIcon(marker.kind)}
              >
                <Tooltip direction="top" offset={[0, -10]}>
                  <span className="text-[11px] font-medium text-[#1A1A1A]">
                    {marker.label}
                  </span>
                </Tooltip>
                <Popup>
                  <div className="min-w-[190px] space-y-1 text-xs text-[#1A1A1A]">
                    {marker.subtitle && (
                      <p className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#D94E28]">
                        {marker.subtitle}
                      </p>
                    )}
                    <p className="font-semibold text-sm">
                      {marker.label} {marker.code ? `(${marker.code})` : ''}
                    </p>
                    {marker.details?.map((d) => (
                      <p key={d} className="text-[11px] text-[#57534E]">
                        {d}
                      </p>
                    ))}
                    <p className="font-mono text-[10px] text-[#77736D] pt-1">
                      {marker.lat.toFixed(2)}°, {marker.lng.toFixed(2)}°
                    </p>
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>
        )}
      </div>

      {/* Legend & Footer Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#DDD8D0] bg-[#FAF8F5] px-4 py-2.5 text-[11px] text-[#57534E]">
        <div className="flex flex-wrap items-center gap-3.5">
          {legendKinds.map((kind) => {
            const st = MARKER_STYLES[kind];
            return (
              <span key={kind} className="inline-flex items-center gap-1.5">
                <span
                  className="inline-block h-2.5 w-2.5 border border-[#1A1A1A]/20"
                  style={{ backgroundColor: st.bg }}
                />
                <span>{st.legend}</span>
              </span>
            );
          })}
        </div>
        {footerRight && <div className="text-xs font-medium text-[#1A1A1A]">{footerRight}</div>}
      </div>
    </section>
  );
};

/* Graceful fallback schematic when OpenStreetMap tiles cannot be fetched */
const FallbackCorridorView: React.FC<{
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
  onSelectRoute?: (routeId: string) => void;
}> = ({ markers, paths, onSelectRoute }) => {
  const lats = markers.map((m) => m.lat);
  const lngs = markers.map((m) => m.lng);
  const minLat = Math.min(...lats, 0) - 5;
  const maxLat = Math.max(...lats, 55) + 5;
  const minLng = Math.min(...lngs, -10) - 8;
  const maxLng = Math.max(...lngs, 105) + 8;

  const project = (lat: number, lng: number): [number, number] => {
    const x = 60 + ((lng - minLng) / Math.max(1, maxLng - minLng)) * 680;
    const y = 260 - ((lat - minLat) / Math.max(1, maxLat - minLat)) * 220;
    return [x, y];
  };

  return (
    <div className="w-full h-full flex flex-col justify-between bg-[#F0EDE7] p-4 relative overflow-hidden">
      <div className="flex items-center justify-between z-10">
        <span className="inline-flex items-center gap-1.5 border border-[#DDD8D0] bg-white px-2.5 py-1 text-[11px] text-[#57534E]">
          <MapPin className="h-3.5 w-3.5 text-[#D94E28]" />
          Corridor Schematic Fallback (OpenStreetMap tiles unavailable)
        </span>
      </div>

      <svg viewBox="0 0 800 300" className="w-full h-full max-h-[230px]">
        {/* Subtle coordinate grid */}
        {[60, 120, 180, 240].map((y) => (
          <line key={`g-y-${y}`} x1="20" y1={y} x2="780" y2={y} stroke="#DDD8D0" strokeWidth="1" />
        ))}
        {[140, 280, 420, 560, 700].map((x) => (
          <line key={`g-x-${x}`} x1={x} y1="20" x2={x} y2="280" stroke="#DDD8D0" strokeWidth="1" />
        ))}

        {paths.map((p) => {
          const pts = p.positions
            .map(([lat, lng]) => project(lat, lng).join(','))
            .join(' ');
          const stroke =
            p.variant === 'completed'
              ? '#28734D'
              : p.variant === 'primary'
                ? '#D94E28'
                : '#77746E';
          return (
            <polyline
              key={p.id}
              points={pts}
              fill="none"
              stroke={stroke}
              strokeWidth={p.variant === 'primary' || p.variant === 'completed' ? 3 : 1.75}
              strokeDasharray={p.variant === 'alternative' || p.variant === 'upcoming' ? '6 5' : undefined}
              className={p.selectableRouteId && onSelectRoute ? 'cursor-pointer' : undefined}
              onClick={() => {
                if (p.selectableRouteId && onSelectRoute) {
                  onSelectRoute(p.selectableRouteId);
                }
              }}
            />
          );
        })}

        {markers.map((m) => {
          const [cx, cy] = project(m.lat, m.lng);
          const st = MARKER_STYLES[m.kind];
          return (
            <g key={m.id}>
              <circle cx={cx} cy={cy} r="7" fill={st.bg} stroke={st.border} strokeWidth="2" />
              <text
                x={cx + 10}
                y={cy + 4}
                fill="#1A1A1A"
                fontSize="10"
                fontWeight="600"
                fontFamily="Inter, sans-serif"
              >
                {m.code ?? m.label.split(',')[0]}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
