export type StakeholderId =
  | 'exporter'
  | 'forwarder'
  | 'transporter'
  | 'customs'
  | 'shipping_line'
  | 'warehouse'
  | 'airline'
  | 'ground_handler'
  | 'destination_agent'
  | 'importer';

export interface Stakeholder {
  id: StakeholderId;
  index: string;
  name: string;
  shortName: string;
  company: string;
  city: string;
  accentColor: string;
  roleSummary: string;
  handoffFrom: string;
  handoffTo: string;
  primaryMilestone: string;
  ownedDocuments: string[];
  keyActions: string[];
  portalVisibility: string;
}

export interface MilestoneStep {
  id: string;
  code: string;
  day: string;
  title: string;
  stakeholderId: StakeholderId;
  stakeholderName: string;
  location: string;
  status: 'completed' | 'active' | 'locked';
  unlockedDocs: string[];
  handoffNote: string;
  timestamp: string;
}

export interface ShipmentDocument {
  id: string;
  name: string;
  code: string;
  owner: StakeholderId;
  ownerLabel: string;
  unlockGate: string;
  status: 'Verified' | 'Unlocked' | 'Locked';
  version: string;
  updatedAt: string;
}

export interface ShipmentTask {
  id: string;
  title: string;
  owner: StakeholderId;
  ownerCompany: string;
  sla: string;
  status: 'Done' | 'In Progress' | 'Awaiting Handoff';
  dependency: string;
}

export interface ShipmentAlert {
  id: string;
  severity: 'High' | 'Medium' | 'Resolved';
  title: string;
  corridorNode: string;
  impactedParty: string;
  detail: string;
  actionLabel: string;
  timestamp: string;
}

export interface ActivityEvent {
  id: string;
  time: string;
  actor: string;
  stakeholderId: StakeholderId;
  action: string;
  artifact: string;
}

export const SHIPMENT_META = {
  id: 'LC-8492-RTM',
  containerNo: 'MSCU-482910-4',
  sealNo: 'SEAL-CN99412',
  equipment: '1 × 40ft High Cube',
  commodity: 'Precision Industrial CNC Assemblies',
  weight: '22,480 kg',
  incoterm: 'CIF Rotterdam',
  origin: 'Shanghai Port (CNSHA)',
  destination: 'Rotterdam Maasvlakte II (NLRTM)',
  vessel: 'MV NORDIC HORIZON',
  voyage: 'V.048W',
  eta: '24 Dec 2026 • 06:30 UTC',
};

export const STAKEHOLDERS: Stakeholder[] = [
  {
    id: 'exporter',
    index: '01',
    name: 'Exporter',
    shortName: 'EXPORTER',
    company: 'Shenzhen Precision Robotics Co.',
    city: 'Suzhou / Shanghai, CN',
    accentColor: '#B62925',
    roleSummary:
      'Initializes cargo readiness, container stuffing, verified gross mass (VGM), and commercial export documentation inside the shared shipment room.',
    handoffFrom: 'Factory Floor',
    handoffTo: 'Freight Forwarder',
    primaryMilestone: 'Cargo Stuffed & VGM Certified',
    ownedDocuments: ['Commercial Invoice v2.1', 'Packing List', 'Certificate of Origin', 'VGM Declaration'],
    keyActions: [
      'Confirm container seal & packing completion',
      'Upload signed commercial invoice & HS codes',
      'Trigger Freight Forwarder pickup release',
    ],
    portalVisibility: 'Sees export docs, carrier booking confirmation, customs clearance & final POD.',
  },
  {
    id: 'forwarder',
    index: '02',
    name: 'Freight Forwarder',
    shortName: 'FREIGHT FORWARDER',
    company: 'Vanguard Global Multimodal',
    city: 'Shanghai, CN',
    accentColor: '#0052CC',
    roleSummary:
      'Orchestrates booking allocation, coordinates drayage dispatch, validates document compliance, and manages cross-border exceptions across all legs.',
    handoffFrom: 'Exporter',
    handoffTo: 'Transporter & Customs',
    primaryMilestone: 'Booking & Master B/L Draft Approved',
    ownedDocuments: ['House Bill of Lading (HBL)', 'Booking Confirmation', 'Routing & SOP Brief'],
    keyActions: [
      'Allocate 40ft HC space on MV Nordic Horizon',
      'Dispatch inland drayage order to Transporter',
      'Unlock customs pre-filing pack on gate-in',
    ],
    portalVisibility: 'Full corridor oversight, SLA escalation controls, and cost/demurrage guardrails.',
  },
  {
    id: 'transporter',
    index: '03',
    name: 'Transporter',
    shortName: 'TRANSPORTER',
    company: 'Yangtze Heavy Haulage Ltd.',
    city: 'Yangshan Terminal Corridor',
    accentColor: '#1E293B',
    roleSummary:
      'Executes port drayage from factory gate to marine terminal with live container seal validation, gate-in slot compliance, and GPS milestone pings.',
    handoffFrom: 'Freight Forwarder',
    handoffTo: 'Port Terminal / Shipping Line',
    primaryMilestone: 'Terminal Gate-In Confirmed',
    ownedDocuments: ['e-Drayage Waybill', 'Terminal Gate-In Receipt (EIR)', 'Seal Verification Photo'],
    keyActions: [
      'Scan container MSCU-482910-4 at factory pickup',
      'Stream GPS ETA to Yangshan Phase IV gate',
      'Auto-upload EIR to unlock Customs inspection',
    ],
    portalVisibility: 'Scoped view: pickup/drop-off slots, container specs, gate codes & customs hold flags.',
  },
  {
    id: 'customs',
    index: '04',
    name: 'Customs Broker',
    shortName: 'CUSTOMS BROKER',
    company: 'EuroGate Trade & Tariff Partners',
    city: 'Rotterdam, NL',
    accentColor: '#0F4C81',
    roleSummary:
      'Receives milestone-unlocked commercial & transport packs automatically, files import/export declarations ahead of vessel arrival, and clears duties without email chasing.',
    handoffFrom: 'Exporter & Forwarder',
    handoffTo: 'Shipping Line & Importer Release',
    primaryMilestone: 'Pre-Arrival Customs Cleared',
    ownedDocuments: ['Export Declaration (EX-1)', 'EU Import Entry (SAD)', 'Duty & VAT Assessment'],
    keyActions: [
      'Auto-ingest verified Commercial Invoice + HBL',
      'Submit pre-arrival manifest 72h prior to ETA',
      'Issue digital Customs Release Token',
    ],
    portalVisibility: 'Scoped view: HS codes, valuation docs, origin certificates, and live vessel ETA.',
  },
  {
    id: 'shipping_line',
    index: '05',
    name: 'Shipping Line',
    shortName: 'SHIPPING LINE',
    company: 'Nordic Maritime Lines',
    city: 'Global Ocean Carrier',
    accentColor: '#0052CC',
    roleSummary:
      'Loads container onto ocean vessel, publishes AIS vessel telemetry, issues Master Bill of Lading, and unlocks final terminal release upon customs & freight clearance.',
    handoffFrom: 'Transporter & Customs',
    handoffTo: 'Destination Port / Consignee',
    primaryMilestone: 'Vessel Loaded & On-Water Telemetry',
    ownedDocuments: ['Master Bill of Lading (MBL)', 'Stowage & Bay Plan', 'Arrival Notice (AN)'],
    keyActions: [
      'Confirm crane load onto Bay 24 Row 04 Tier 82',
      'Issue electronic MBL upon departure',
      'Sync berth & discharge updates to all 5 parties',
    ],
    portalVisibility: 'Scoped view: stowage instructions, VGM, dangerous goods status & customs release.',
  },
  {
    id: 'warehouse',
    index: '06',
    name: 'Warehouse Provider',
    shortName: 'WAREHOUSE',
    company: 'Ennore CFS & Temperature-Controlled Warehouse',
    city: 'Chennai Ennore Port Corridor',
    accentColor: '#D94E28',
    roleSummary:
      'Manages bonded/CFS cargo receiving, humidity-controlled storage bays, container stuffing tally records, and authorized cargo release.',
    handoffFrom: 'Transporter & Exporter',
    handoffTo: 'Customs & Shipping Line',
    primaryMilestone: 'Port / CFS Cargo Received & Released',
    ownedDocuments: ['Warehouse Tally Receipt', 'Gate-in Receipt', 'Cargo Release Order'],
    keyActions: [
      'Confirm cargo receiving and humidity telemetry',
      'Allocate bonded CFS bay before vessel cut-off',
      'Issue verified cargo release for vessel loading',
    ],
    portalVisibility: 'Scoped view: warehouse bay allocation, storage conditions, and cargo release milestones.',
  },
  {
    id: 'airline',
    index: '07',
    name: 'Airline Carrier',
    shortName: 'AIRLINE',
    company: 'Emirates SkyCargo (Demo Carrier)',
    city: 'Chennai (MAA) -> Dubai (DXB)',
    accentColor: '#D94E28',
    roleSummary:
      'Operates international freighter & widebody air capacity, confirms flight allocations, issues Master Air Waybills (MAWB), and records flight departures/arrivals.',
    handoffFrom: 'Freight Forwarder & Ground Handler',
    handoffTo: 'Destination Agent & Customs',
    primaryMilestone: 'MAWB Issued & Flight Departed',
    ownedDocuments: ['Master Air Waybill (MAWB)', 'Flight Booking Confirmation', 'Cargo Loading Confirmation'],
    keyActions: [
      'Confirm aircraft hold space and assign flight number',
      'Issue MAWB upon cargo acceptance for carriage',
      'Record manual departure & arrival updates cleanly',
    ],
    portalVisibility: 'Scoped view: air bookings, ULD load plans, AWB/MAWB, and flight schedule updates.',
  },
  {
    id: 'ground_handler',
    index: '08',
    name: 'Air Cargo Terminal / GHA',
    shortName: 'GROUND HANDLER',
    company: 'AAICLAS Air Cargo Terminal',
    city: 'Chennai Airport Cargo (MAA)',
    accentColor: '#1E293B',
    roleSummary:
      'Receives export air cargo at airport sheds, performs X-Ray/ETD security screening, builds ULD pallets, and logs tarmac loading onto aircraft.',
    handoffFrom: 'Transporter & Exporter',
    handoffTo: 'Airline & Customs',
    primaryMilestone: 'Security Screening & Loaded on Aircraft',
    ownedDocuments: ['Air Cargo Acceptance Receipt', 'Security Screening Certificate', 'Cargo Loading Confirmation'],
    keyActions: [
      'Record physical piece count & terminal receipt at MAA',
      'Complete SPX security screening & release to customs/airline',
      'Confirm ULD aircraft loading prior to departure',
    ],
    portalVisibility: 'Scoped view: terminal acceptance, security screening holds/passes, and tarmac loading.',
  },
  {
    id: 'destination_agent',
    index: '09',
    name: 'Destination Agent',
    shortName: 'DEST AGENT',
    company: 'Al Maktoum Air Cargo Agents',
    city: 'Dubai International Cargo (DXB)',
    accentColor: '#0F4C81',
    roleSummary:
      'Handles destination airport cargo break-bulk, Arrival Notice distribution, import release verification, and final consignee Proof of Delivery.',
    handoffFrom: 'Airline & Import Customs',
    handoffTo: 'Importer / Consignee',
    primaryMilestone: 'Destination Cargo Received & Released',
    ownedDocuments: ['Arrival Notice', 'Delivery Order', 'Proof of Delivery'],
    keyActions: [
      'Log aircraft arrival cargo receiving at DXB',
      'Verify import customs release before handoff',
      'Record final delivery and upload POD',
    ],
    portalVisibility: 'Scoped view: arrival flight manifests, import release, and last-mile delivery.',
  },
  {
    id: 'importer',
    index: '10',
    name: 'Importer / Consignee',
    shortName: 'CONSIGNEE',
    company: 'Emirates Botanicals & Diagnostics LLC',
    city: 'Dubai, UAE',
    accentColor: '#28734D',
    roleSummary:
      'Authorized receiver tracking shipment arrivals, reviewing Commercial Invoice / Arrival Notice / Delivery Order, and confirming receipt.',
    handoffFrom: 'Destination Agent & Customs',
    handoffTo: 'Shipment Closed',
    primaryMilestone: 'Delivered & Consignee Signed',
    ownedDocuments: ['Purchase Order', 'Proof of Delivery'],
    keyActions: [
      'Review flight ETA and Arrival Notice',
      'Monitor import customs clearance status',
      'Confirm consignee receipt on delivery',
    ],
    portalVisibility: 'Scoped view: arrival updates, commercial invoice, and release documents.',
  },
];

export const WORKFLOW_MILESTONES: MilestoneStep[] = [
  {
    id: 'm1',
    code: 'MS-01',
    day: 'DAY 01',
    title: 'Factory Stuffing & Seal Lock',
    stakeholderId: 'exporter',
    stakeholderName: 'Exporter',
    location: 'Suzhou Industrial Park',
    status: 'completed',
    unlockedDocs: ['Commercial Invoice v2.1', 'Packing List', 'VGM Declaration'],
    handoffNote: 'Exporter verified 22,480 kg VGM and sealed container SEAL-CN99412.',
    timestamp: '02 Dec • 09:14 UTC',
  },
  {
    id: 'm2',
    code: 'MS-02',
    day: 'DAY 02',
    title: 'Multimodal Booking & Dispatch',
    stakeholderId: 'forwarder',
    stakeholderName: 'Freight Forwarder',
    location: 'Shanghai Operations Hub',
    status: 'completed',
    unlockedDocs: ['Booking Confirmation #NML-882', 'e-Drayage Dispatch Order'],
    handoffNote: 'Forwarder validated HS codes and dispatched truck slot to Yangtze Haulage.',
    timestamp: '03 Dec • 14:40 UTC',
  },
  {
    id: 'm3',
    code: 'MS-03',
    day: 'DAY 03',
    title: 'Port Drayage & Terminal Gate-In',
    stakeholderId: 'transporter',
    stakeholderName: 'Transporter',
    location: 'Yangshan Deepwater Terminal',
    status: 'completed',
    unlockedDocs: ['Equipment Interchange Receipt (EIR)', 'Gate-In Timestamp'],
    handoffNote: 'Container passed optical OCR gate without seal discrepancy.',
    timestamp: '04 Dec • 05:22 UTC',
  },
  {
    id: 'm4',
    code: 'MS-04',
    day: 'DAY 05',
    title: 'Pre-Arrival Customs Clearance',
    stakeholderId: 'customs',
    stakeholderName: 'Customs Broker',
    location: 'Rotterdam EU Pre-Filing',
    status: 'active',
    unlockedDocs: ['Export Declaration EX-1', 'EU Pre-Arrival Entry (Pending Final MBL)'],
    handoffNote: 'Automated document gate unlocked commercial pack upon EIR confirmation.',
    timestamp: '06 Dec • 11:05 UTC',
  },
  {
    id: 'm5',
    code: 'MS-05',
    day: 'DAY 06–24',
    title: 'Ocean Transit & Berth Discharge',
    stakeholderId: 'shipping_line',
    stakeholderName: 'Shipping Line',
    location: 'South China Sea → North Sea',
    status: 'locked',
    unlockedDocs: ['Master Bill of Lading (MBL)', 'Destination Release Pin'],
    handoffNote: 'Unlocks automatically upon vessel departure confirmation & customs token.',
    timestamp: 'ETA 24 Dec • 06:30 UTC',
  },
];

export const SHIPMENT_DOCUMENTS: ShipmentDocument[] = [
  {
    id: 'doc-1',
    name: 'Commercial Invoice & Packing List',
    code: 'INV-2026-8492',
    owner: 'exporter',
    ownerLabel: 'Exporter',
    unlockGate: 'MS-01 Cargo Ready',
    status: 'Verified',
    version: 'v2.1',
    updatedAt: '02 Dec 09:14',
  },
  {
    id: 'doc-2',
    name: 'Terminal Gate-In Receipt (EIR)',
    code: 'EIR-CNSHA-9041',
    owner: 'transporter',
    ownerLabel: 'Transporter',
    unlockGate: 'MS-03 Gate-In',
    status: 'Verified',
    version: 'v1.0',
    updatedAt: '04 Dec 05:22',
  },
  {
    id: 'doc-3',
    name: 'House Bill of Lading (Draft)',
    code: 'HBL-VGM-8492',
    owner: 'forwarder',
    ownerLabel: 'Forwarder',
    unlockGate: 'MS-03 Gate-In',
    status: 'Unlocked',
    version: 'v1.4',
    updatedAt: '04 Dec 08:10',
  },
  {
    id: 'doc-4',
    name: 'EU Import Customs Entry (SAD)',
    code: 'SAD-NLRTM-3310',
    owner: 'customs',
    ownerLabel: 'Customs Broker',
    unlockGate: 'MS-04 Pre-Filing',
    status: 'Unlocked',
    version: 'v1.1',
    updatedAt: '06 Dec 11:05',
  },
  {
    id: 'doc-5',
    name: 'Master Bill of Lading (Electronic)',
    code: 'MBL-NML-048W',
    owner: 'shipping_line',
    ownerLabel: 'Shipping Line',
    unlockGate: 'MS-05 Vessel Sailed',
    status: 'Locked',
    version: 'Pending',
    updatedAt: 'Unlocks on ATD',
  },
];

export const SHIPMENT_TASKS: ShipmentTask[] = [
  {
    id: 't1',
    title: 'Confirm VGM weight certificate & container seal lock',
    owner: 'exporter',
    ownerCompany: 'Shenzhen Precision Robotics',
    sla: 'Completed 2h early',
    status: 'Done',
    dependency: 'None',
  },
  {
    id: 't2',
    title: 'Deliver container to Yangshan Phase IV Gate B3',
    owner: 'transporter',
    ownerCompany: 'Yangtze Heavy Haulage',
    sla: 'Completed on time',
    status: 'Done',
    dependency: 'Requires MS-01',
  },
  {
    id: 't3',
    title: 'Verify HS 8457.10 classification & submit EU ENS',
    owner: 'customs',
    ownerCompany: 'EuroGate Trade Partners',
    sla: 'Due in 04h 18m',
    status: 'In Progress',
    dependency: 'Unlocked by EIR',
  },
  {
    id: 't4',
    title: 'Countersign Master B/L & release electronic TELEX',
    owner: 'shipping_line',
    ownerCompany: 'Nordic Maritime Lines',
    sla: 'Scheduled on ATD',
    status: 'Awaiting Handoff',
    dependency: 'Requires MS-04',
  },
];

export const SHIPMENT_ALERTS: ShipmentAlert[] = [
  {
    id: 'al-1',
    severity: 'High',
    title: 'Rotterdam Berth Window Shift (+14h)',
    corridorNode: 'NLRTM Maasvlakte II',
    impactedParty: 'Transporter & Customs Broker',
    detail:
      'Vessel MV Nordic Horizon berth slot adjusted by +14h due to North Sea swell. Inland drayage appointment automatically rescheduled.',
    actionLabel: 'Accept Rescheduled Slot',
    timestamp: '18 mins ago',
  },
  {
    id: 'al-2',
    severity: 'Medium',
    title: 'Certificate of Origin Stamp Check',
    corridorNode: 'Customs Pre-Filing',
    impactedParty: 'Exporter → Customs Broker',
    detail:
      'EUR.1 / Form A chamber endorsement requested before final EU tariff reduction applies.',
    actionLabel: 'Request Exporter Re-Upload',
    timestamp: '2 hrs ago',
  },
  {
    id: 'al-3',
    severity: 'Resolved',
    title: 'VGM Discrepancy Cleared (+120 kg Tare)',
    corridorNode: 'CNSHA Yangshan Gate',
    impactedParty: 'Exporter → Shipping Line',
    detail:
      'Updated tare weight synced from terminal weighbridge directly to Shipping Line stowage plan.',
    actionLabel: 'View Audit Trail',
    timestamp: '04 Dec • 05:25 UTC',
  },
];

export const ACTIVITY_TIMELINE: ActivityEvent[] = [
  {
    id: 'ev-1',
    time: '11:05 UTC',
    actor: 'EuroGate Trade Partners',
    stakeholderId: 'customs',
    action: 'Submitted EU Pre-Arrival Entry (SAD-NLRTM-3310)',
    artifact: 'Customs Gate',
  },
  {
    id: 'ev-2',
    time: '08:10 UTC',
    actor: 'Vanguard Global Multimodal',
    stakeholderId: 'forwarder',
    action: 'Approved House B/L v1.4 and unlocked Customs Pack',
    artifact: 'HBL-VGM-8492',
  },
  {
    id: 'ev-3',
    time: '05:22 UTC',
    actor: 'Yangtze Heavy Haulage',
    stakeholderId: 'transporter',
    action: 'Completed Terminal Gate-In & uploaded EIR receipt',
    artifact: 'EIR-CNSHA-9041',
  },
  {
    id: 'ev-4',
    time: '02 Dec 09:14',
    actor: 'Shenzhen Precision Robotics',
    stakeholderId: 'exporter',
    action: 'Certified VGM (22,480 kg) & sealed container MSCU-482910-4',
    artifact: 'INV-2026-8492',
  },
];
