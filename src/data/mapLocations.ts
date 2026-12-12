import {
  AIPlan,
  ContainerAllocation,
  RouteOption,
  SailingStatus,
  Shipment,
  TransportAssignment,
  TransportStage,
  VesselSailing,
} from '../types';

export type MapMarkerKind =
  | 'pickup'
  | 'origin_port'
  | 'transshipment'
  | 'destination_port'
  | 'delivery'
  | 'customs'
  | 'vehicle'
  | 'vessel';

export interface MapMarkerPoint {
  id: string;
  label: string;
  code?: string;
  lat: number;
  lng: number;
  kind: MapMarkerKind;
  subtitle?: string;
  details?: string[];
}

export interface MapPolylinePath {
  id: string;
  label: string;
  positions: [number, number][];
  variant: 'primary' | 'alternative' | 'completed' | 'upcoming';
  meta?: string;
  selectableRouteId?: string;
}

interface Coord {
  lat: number;
  lng: number;
  label: string;
  code?: string;
}

const PORT_COORDS: Record<string, Coord> = {
  INMAA: { lat: 13.0844, lng: 80.2923, label: 'Chennai Port', code: 'INMAA' },
  INNSA: { lat: 18.9499, lng: 72.9512, label: 'Nhava Sheva / JNPT', code: 'INNSA' },
  INTUT: { lat: 8.755, lng: 78.1986, label: 'Tuticorin Port', code: 'INTUT' },
  INCOK: { lat: 9.9674, lng: 76.2674, label: 'Cochin Port', code: 'INCOK' },
  HYD: { lat: 17.2403, lng: 78.4294, label: 'Hyderabad Air Cargo', code: 'HYD' },
  NLRTM: { lat: 51.9244, lng: 4.4777, label: 'Port of Rotterdam', code: 'NLRTM' },
  DEHAM: { lat: 53.5413, lng: 9.9658, label: 'Port of Hamburg', code: 'DEHAM' },
  LHR: { lat: 51.47, lng: -0.4543, label: 'London Heathrow Cargo', code: 'LHR' },
  ESBCN: { lat: 41.3462, lng: 2.1642, label: 'Port of Barcelona', code: 'ESBCN' },
  AEJEA: { lat: 24.9857, lng: 55.0273, label: 'Jebel Ali Port', code: 'AEJEA' },
  BEANR: { lat: 51.26, lng: 4.35, label: 'Port of Antwerp', code: 'BEANR' },
  SGSIN: { lat: 1.2644, lng: 103.822, label: 'Port of Singapore', code: 'SGSIN' },
  LKCMB: { lat: 6.952, lng: 79.845, label: 'Port of Colombo', code: 'LKCMB' },
  EGPSD: { lat: 31.2653, lng: 32.3019, label: 'Suez / Port Said', code: 'EGPSD' },
  ESALG: { lat: 36.1275, lng: -5.4394, label: 'Port of Algeciras', code: 'ESALG' },
};

const CITY_COORDS: Record<string, Coord> = {
  coimbatore: { lat: 11.0168, lng: 76.9558, label: 'Coimbatore, Tamil Nadu' },
  pune: { lat: 18.758, lng: 73.8065, label: 'Chakan Industrial Park, Pune' },
  hyderabad: { lat: 17.6416, lng: 78.5738, label: 'Genome Valley, Hyderabad' },
  tiruppur: { lat: 11.1085, lng: 77.3411, label: 'Tiruppur, Tamil Nadu' },
  bengaluru: { lat: 12.9716, lng: 77.5946, label: 'Bengaluru, Karnataka' },
  utrecht: { lat: 52.0907, lng: 5.1214, label: 'Utrecht Distribution Hub' },
  stuttgart: { lat: 48.7758, lng: 9.1829, label: 'Stuttgart Assembly Plant' },
  cambridge: { lat: 52.2053, lng: 0.1218, label: 'Cambridge Science Park' },
  zaragoza: { lat: 41.6488, lng: -0.8891, label: 'Zaragoza Logistics Park' },
  'jebel ali': { lat: 24.9857, lng: 55.0273, label: 'Jebel Ali Free Zone' },
  frankfurt: { lat: 50.0379, lng: 8.5622, label: 'Frankfurt Airport Hub' },
  rotterdam: { lat: 51.9244, lng: 4.4777, label: 'Rotterdam Customs Zone' },
  hamburg: { lat: 53.5413, lng: 9.9658, label: 'Hamburg Customs Zone' },
  chennai: { lat: 13.0827, lng: 80.2707, label: 'Chennai, India' },
};

function findPortCoord(portText: string, fallbackKey = 'INMAA'): Coord {
  const upper = portText.toUpperCase();
  for (const [code, coord] of Object.entries(PORT_COORDS)) {
    if (upper.includes(code) || upper.includes(coord.label.toUpperCase())) {
      return coord;
    }
  }
  return PORT_COORDS[fallbackKey];
}

function findCityCoord(locationText: string, fallback: Coord): Coord {
  const lower = locationText.toLowerCase();
  for (const [key, coord] of Object.entries(CITY_COORDS)) {
    if (lower.includes(key)) {
      return coord;
    }
  }
  return { ...fallback, label: locationText || fallback.label };
}

function buildSeaWaypoints(origin: Coord, dest: Coord, transshipment?: Coord): [number, number][] {
  if (transshipment) {
    return [
      [origin.lat, origin.lng],
      [transshipment.lat, transshipment.lng],
      ...(dest.lng < 20 && transshipment.lng > 50
        ? ([[12.6, 43.3], [PORT_COORDS.EGPSD.lat, PORT_COORDS.EGPSD.lng], [36.0, -5.6]] as [number, number][])
        : []),
      [dest.lat, dest.lng],
    ];
  }

  // India -> Europe maritime corridor via Suez & Gibraltar
  if (origin.lng > 65 && dest.lng < 20 && origin.code !== 'HYD') {
    const waypoints: [number, number][] = [
      [origin.lat, origin.lng],
      [8.2, 73.0],
      [12.6, 43.3], // Bab-el-Mandeb
      [PORT_COORDS.EGPSD.lat, PORT_COORDS.EGPSD.lng], // Suez
      [35.9, 14.5], // Malta
      [36.0, -5.6], // Gibraltar
    ];
    if (dest.lat > 46) {
      waypoints.push([48.5, -5.0]); // English Channel approach
    }
    waypoints.push([dest.lat, dest.lng]);
    return waypoints;
  }

  // India -> Middle East (Jebel Ali)
  if (origin.lng > 65 && dest.code === 'AEJEA') {
    return [
      [origin.lat, origin.lng],
      [15.2, 68.5],
      [25.6, 56.8], // Strait of Hormuz
      [dest.lat, dest.lng],
    ];
  }

  return [
    [origin.lat, origin.lng],
    [dest.lat, dest.lng],
  ];
}

function interpolateAlongPath(positions: [number, number][], ratio: number): [number, number] {
  if (positions.length === 0) return [13.08, 80.29];
  if (positions.length === 1 || ratio <= 0) return positions[0];
  if (ratio >= 1) return positions[positions.length - 1];

  const totalSegments = positions.length - 1;
  const scaled = ratio * totalSegments;
  const idx = Math.min(totalSegments - 1, Math.floor(scaled));
  const frac = scaled - idx;
  const [lat1, lng1] = positions[idx];
  const [lat2, lng2] = positions[idx + 1];
  return [lat1 + (lat2 - lat1) * frac, lng1 + (lng2 - lng1) * frac];
}

export function buildShipmentJourneyMapData(shipment: Shipment): {
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
  progressPercent: number;
} {
  const originPort = findPortCoord(shipment.originPort, 'INMAA');
  const destPort = findPortCoord(shipment.destinationPort, 'NLRTM');
  const pickup = findCityCoord(shipment.originLocation, originPort);
  const delivery = findCityCoord(shipment.destinationLocation, destPort);

  const progressMap: Record<Shipment['status'], number> = {
    Draft: 10,
    Planning: 20,
    Documentation: 35,
    'Customs Review': 50,
    'Booking Confirmed': 62,
    'In Transit': 78,
    Cleared: 92,
    'Action Required': 45,
  };
  const progressPercent = progressMap[shipment.status] ?? 40;

  const seaPath = buildSeaWaypoints(originPort, destPort);

  const markers: MapMarkerPoint[] = [
    {
      id: 'pickup',
      label: pickup.label,
      lat: pickup.lat,
      lng: pickup.lng,
      kind: 'pickup',
      subtitle: 'Pickup Location',
      details: [`Exporter Origin: ${shipment.originLocation}`, `Cargo: ${shipment.quantity}`],
    },
    {
      id: 'origin_port',
      label: originPort.label,
      code: originPort.code,
      lat: originPort.lat,
      lng: originPort.lng,
      kind: 'origin_port',
      subtitle: 'Origin Port',
      details: [`ETD: ${shipment.expectedDeparture}`, `Mode: ${shipment.transportMode}`],
    },
    {
      id: 'dest_port',
      label: destPort.label,
      code: destPort.code,
      lat: destPort.lat,
      lng: destPort.lng,
      kind: 'destination_port',
      subtitle: 'Destination Port',
      details: [`ETA: ${shipment.expectedArrival}`, `Incoterms: ${shipment.incoterms}`],
    },
    {
      id: 'delivery',
      label: delivery.label,
      lat: delivery.lat,
      lng: delivery.lng,
      kind: 'delivery',
      subtitle: 'Final Delivery Destination',
      details: [`Consignee Destination: ${shipment.destinationLocation}`, `Status: ${shipment.status}`],
    },
  ];

  const inlandCompleted = progressPercent >= 35;
  const seaCompleted = progressPercent >= 85;

  const paths: MapPolylinePath[] = [
    {
      id: 'inland-origin',
      label: 'Inland Origin Pickup Leg',
      positions: [
        [pickup.lat, pickup.lng],
        [originPort.lat, originPort.lng],
      ],
      variant: inlandCompleted ? 'completed' : 'primary',
    },
    {
      id: 'main-corridor',
      label: `${originPort.code ?? 'POL'} → ${destPort.code ?? 'POD'}`,
      positions: seaPath,
      variant: seaCompleted ? 'completed' : 'primary',
      meta: `${shipment.transportMode} · ${progressPercent}% milestone progress`,
    },
    {
      id: 'inland-dest',
      label: 'Destination Final Delivery Leg',
      positions: [
        [destPort.lat, destPort.lng],
        [delivery.lat, delivery.lng],
      ],
      variant: 'upcoming',
    },
  ];

  return { markers, paths, progressPercent };
}

export function buildPlanningRouteMapData(
  shipment: Shipment,
  plan: AIPlan,
  selectedRouteId?: string
): {
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
} {
  const originPort = findPortCoord(shipment.originPort, 'INMAA');
  const destPort = findPortCoord(shipment.destinationPort, 'NLRTM');
  const activeRouteId =
    selectedRouteId ?? plan.routes.find((r) => r.recommended)?.id ?? plan.routes[0]?.id;

  const markers: MapMarkerPoint[] = [
    {
      id: 'plan-origin',
      label: originPort.label,
      code: originPort.code,
      lat: originPort.lat,
      lng: originPort.lng,
      kind: 'origin_port',
      subtitle: 'Origin Port',
      details: [`Consignment: ${shipment.reference}`, `ETD: ${shipment.expectedDeparture}`],
    },
    {
      id: 'plan-dest',
      label: destPort.label,
      code: destPort.code,
      lat: destPort.lat,
      lng: destPort.lng,
      kind: 'destination_port',
      subtitle: 'Destination Port',
      details: [`ETA Target: ${shipment.expectedArrival}`, `Incoterms: ${shipment.incoterms}`],
    },
  ];

  // Add transshipment / port recommendations
  const seenCodes = new Set([originPort.code, destPort.code]);
  plan.ports.forEach((p) => {
    const coord = findPortCoord(`${p.name} ${p.code}`, originPort.code ?? 'INMAA');
    if (!seenCodes.has(coord.code) && p.role === 'Transshipment') {
      seenCodes.add(coord.code);
      markers.push({
        id: `port-${p.id}`,
        label: p.name,
        code: p.code,
        lat: coord.lat,
        lng: coord.lng,
        kind: 'transshipment',
        subtitle: `Transshipment Port (${p.congestionLevel} Congestion)`,
        details: [`Avg Dwell: ${p.avgDwellHours}h`, p.rationale],
      });
    }
  });

  // Ensure transshipment waypoints referenced in route corridors are marked
  plan.routes.forEach((r: RouteOption) => {
    const corridorUpper = `${r.name} ${r.corridor} ${r.waypoints.join(' ')}`.toUpperCase();
    for (const hubKey of ['LKCMB', 'SGSIN', 'AEJEA', 'ESALG']) {
      const hub = PORT_COORDS[hubKey];
      if (
        (corridorUpper.includes(hubKey) || corridorUpper.includes(hub.label.replace('Port of ', '').toUpperCase())) &&
        !seenCodes.has(hub.code)
      ) {
        seenCodes.add(hub.code);
        markers.push({
          id: `hub-${hub.code}`,
          label: hub.label,
          code: hub.code,
          lat: hub.lat,
          lng: hub.lng,
          kind: 'transshipment',
          subtitle: 'Alternative Transshipment Hub',
          details: [`Used by: ${r.name}`],
        });
      }
    }
  });

  const paths: MapPolylinePath[] = plan.routes.map((route) => {
    const upper = `${route.name} ${route.corridor} ${route.waypoints.join(' ')}`.toUpperCase();
    let transship: Coord | undefined;
    if (upper.includes('SINGAPORE') || upper.includes('SGSIN')) transship = PORT_COORDS.SGSIN;
    else if (upper.includes('COLOMBO') || upper.includes('LKCMB')) transship = PORT_COORDS.LKCMB;
    else if (upper.includes('JEBEL') || upper.includes('AEJEA')) transship = PORT_COORDS.AEJEA;
    else if (upper.includes('ALGECIRAS') || upper.includes('ESALG')) transship = PORT_COORDS.ESALG;

    const isSelected = route.id === activeRouteId;
    return {
      id: route.id,
      label: route.name,
      positions: buildSeaWaypoints(originPort, destPort, transship),
      variant: isSelected ? 'primary' : 'alternative',
      meta: `${route.transitDays} days · ${route.estimatedCostIndex} · ${
        route.transshipmentStops === 0 ? 'Direct' : `${route.transshipmentStops} stop`
      }`,
      selectableRouteId: route.id,
    };
  });

  return { markers, paths };
}

export function buildTransporterMapData(assignment: TransportAssignment): {
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
  progressRatio: number;
} {
  const pickup = findCityCoord(assignment.pickupLocation, CITY_COORDS.coimbatore);
  const dest = findCityCoord(assignment.deliveryLocation, findPortCoord(assignment.deliveryLocation, 'INMAA'));

  const stageRatio: Record<TransportStage, number> = {
    'Assignment Received': 0.05,
    'Assignment Accepted': 0.12,
    'Vehicle Dispatched': 0.25,
    'Cargo Picked Up': 0.42,
    'In Transit': 0.68,
    'Reached Port': 0.92,
    'Cargo Delivered': 1.0,
  };
  const ratio = stageRatio[assignment.stage] ?? 0.5;

  const routePositions: [number, number][] = [
    [pickup.lat, pickup.lng],
    [
      (pickup.lat + dest.lat) / 2 + 0.14,
      (pickup.lng + dest.lng) / 2 - 0.12,
    ],
    [dest.lat, dest.lng],
  ];
  const vehiclePos = interpolateAlongPath(routePositions, ratio);

  const markers: MapMarkerPoint[] = [
    {
      id: 'trn-pickup',
      label: assignment.pickupLocation,
      lat: pickup.lat,
      lng: pickup.lng,
      kind: 'pickup',
      subtitle: 'Pickup Location',
      details: [`Exporter: ${assignment.exporter}`, `Scheduled: ${assignment.pickupDate}`],
    },
    {
      id: 'trn-vehicle',
      label: `Vehicle ${assignment.vehicleNumber} (Demo GPS)`,
      lat: vehiclePos[0],
      lng: vehiclePos[1],
      kind: 'vehicle',
      subtitle: `Simulated Position · ${assignment.stage}`,
      details: [
        `Driver: ${assignment.driverName} (${assignment.driverPhone})`,
        `Type: ${assignment.vehicleType}`,
        `Target Arrival: ${assignment.deliveryDeadline}`,
      ],
    },
    {
      id: 'trn-dest',
      label: assignment.deliveryLocation,
      lat: dest.lat,
      lng: dest.lng,
      kind: 'destination_port',
      subtitle: 'Delivery Destination',
      details: [`Deadline: ${assignment.deliveryDeadline}`, `Assignment: ${assignment.assignmentCode}`],
    },
  ];

  const paths: MapPolylinePath[] = [
    {
      id: 'trn-route',
      label: `${assignment.pickupLocation} → ${assignment.deliveryLocation}`,
      positions: routePositions,
      variant: 'primary',
      meta: `Simulated GPS · ${Math.round(ratio * 100)}% complete`,
    },
  ];

  return { markers, paths, progressRatio: ratio };
}

export function buildCustomsPortMapData(shipment: Shipment): {
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
} {
  const originPort = findPortCoord(shipment.originPort, 'INMAA');
  const destPort = findPortCoord(shipment.destinationPort, 'NLRTM');
  const customsZone = findCityCoord(shipment.destinationPort, destPort);

  const markers: MapMarkerPoint[] = [
    {
      id: 'cus-origin',
      label: originPort.label,
      code: originPort.code,
      lat: originPort.lat,
      lng: originPort.lng,
      kind: 'origin_port',
      subtitle: 'Origin Export Port',
      details: [`Shipment: ${shipment.reference}`, `HS Code: ${shipment.hsCode}`],
    },
    {
      id: 'cus-dest',
      label: destPort.label,
      code: destPort.code,
      lat: destPort.lat,
      lng: destPort.lng,
      kind: 'customs',
      subtitle: 'Customs Clearance Port',
      details: [
        `Declaration: ${shipment.customsDeclarationNo ?? 'Pre-Filing Active'}`,
        `Clearance Location: ${customsZone.label}`,
      ],
    },
  ];

  const paths: MapPolylinePath[] = [
    {
      id: 'cus-corridor',
      label: `${originPort.code ?? 'POL'} → ${destPort.code ?? 'POD'}`,
      positions: buildSeaWaypoints(originPort, destPort),
      variant: 'primary',
    },
  ];

  return { markers, paths };
}

export function buildVesselTrackingMapData(
  vessel: VesselSailing,
  container?: ContainerAllocation
): {
  markers: MapMarkerPoint[];
  paths: MapPolylinePath[];
} {
  const originPort = findPortCoord(vessel.originPort, 'INMAA');
  const destPort = findPortCoord(vessel.destinationPort, 'NLRTM');
  const transship = PORT_COORDS.EGPSD; // Suez corridor node
  const seaPath = buildSeaWaypoints(originPort, destPort);

  const sailingRatio: Record<SailingStatus, number> = {
    Scheduled: 0.03,
    'Booking Open': 0.05,
    'Booking Confirmed': 0.08,
    Departed: 0.25,
    'In Transit': 0.56,
    Arrived: 1.0,
    Delayed: 0.42,
  };
  const ratio = sailingRatio[vessel.status] ?? 0.3;
  const vesselPos = interpolateAlongPath(seaPath, ratio);

  const markers: MapMarkerPoint[] = [
    {
      id: 'vsl-pol',
      label: originPort.label,
      code: originPort.code,
      lat: originPort.lat,
      lng: originPort.lng,
      kind: 'origin_port',
      subtitle: 'Port of Loading (POL)',
      details: [`ETD: ${vessel.etd}`, `Shipments: ${vessel.shipmentRefs.join(', ')}`],
    },
    ...(destPort.lng < 20
      ? [
          {
            id: 'vsl-trans',
            label: transship.label,
            code: transship.code,
            lat: transship.lat,
            lng: transship.lng,
            kind: 'transshipment' as MapMarkerKind,
            subtitle: 'Canal / Transshipment Waypoint',
            details: ['Suez Transit Corridor'],
          },
        ]
      : []),
    {
      id: 'vsl-live',
      label: `${vessel.vesselName} (${vessel.voyageNumber})`,
      lat: vesselPos[0],
      lng: vesselPos[1],
      kind: 'vessel',
      subtitle: `Simulated Vessel Position · ${vessel.status}`,
      details: [
        `ETA: ${vessel.eta}`,
        container ? `Container: ${container.containerNumber}` : `Voyage: ${vessel.voyageNumber}`,
      ],
    },
    {
      id: 'vsl-pod',
      label: destPort.label,
      code: destPort.code,
      lat: destPort.lat,
      lng: destPort.lng,
      kind: 'destination_port',
      subtitle: 'Port of Discharge (POD)',
      details: [`Estimated Arrival: ${vessel.eta}`],
    },
  ];

  const paths: MapPolylinePath[] = [
    {
      id: 'vsl-route',
      label: `${vessel.vesselName} Sailing Corridor`,
      positions: seaPath,
      variant: 'primary',
      meta: `Simulated Vessel Telemetry · ETA ${vessel.eta}`,
    },
  ];

  return { markers, paths };
}
