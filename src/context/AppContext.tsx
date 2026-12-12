import React, { createContext, useContext, useState, useCallback, useEffect } from 'react';
import {
  analyzeBackendBlockers,
  BackendDocumentResponse,
  checkBackendHealth,
  clearAuthToken,
  createBackendTask,
  DemoLoginResponse,
  ensureBackendShipmentSeeded,
  generateBackendPlan,
  registerApiToastHandler,
  registerBackendOfflineListener,
  reviewBackendDocumentApi,
  runBackendCoordinationCycle,
  uploadAndProcessBackendDocument,
  uploadCorrectedDocumentVersionApi,
  USE_MOCK_DATA,
} from '../services/backendApi';
import { toFrontendRole } from '../lib/roles';
import { triggerDocumentAutomation } from '../services/automationApi';
import {
  createEcosystemShipmentApi,
  fetchEcosystemOverview,
  resolveEmailPersonaOverride,
} from '../services/ecosystemApi';
import {
  ActivityEvent,
  AIPlan,
  BillOfLadingRecord,
  BillOfLadingStatus,
  BlockerAlert,
  BookingRequest,
  ChecklistItem,
  ClearanceRecord,
  ClearanceStatus,
  ContainerAllocation,
  ContainerSizeType,
  DocumentItem,
  DocumentStatus,
  EcosystemOverviewResponse,
  FreightQuotation,
  InvitationStatus,
  LogisticsTask,
  SailingStatus,
  Shipment,
  ShipmentStakeholder,
  ShipmentStatus,
  StakeholderRole,
  TaskStatus,
  ToastMessage,
  TransportAssignment,
  TransportStage,
  UserProfile,
  VesselSailing,
} from '../types';
import {
  AI_PLANS,
  DEMO_PROFILES,
  INITIAL_ACTIVITIES,
  INITIAL_ALERTS,
  INITIAL_CHECKLISTS,
  INITIAL_DOCUMENTS,
  INITIAL_SHIPMENTS,
  INITIAL_STAKEHOLDERS,
  INITIAL_TASKS,
} from '../data/mockData';
import {
  INITIAL_BL_RECORDS,
  INITIAL_BOOKINGS,
  INITIAL_CLEARANCES,
  INITIAL_CONTAINERS,
  INITIAL_QUOTATIONS,
  INITIAL_TRANSPORT_ASSIGNMENTS,
  INITIAL_VESSELS,
} from '../data/roleOperationsData';

interface AppContextValue {
  isAuthenticated: boolean;
  user: UserProfile;
  login: (email: string, role?: StakeholderRole, remember?: boolean) => void;
  loginWithSession: (session: DemoLoginResponse) => void;
  register: (payload: {
    name: string;
    email: string;
    company: string;
    title: string;
    phone: string;
    location: string;
  }) => void;
  logout: () => void;
  switchRole: (role: StakeholderRole) => void;
  updateProfile: (updates: Partial<UserProfile>) => void;

  shipments: Shipment[];
  createShipment: (
    data: Omit<Shipment, 'id' | 'status' | 'lastUpdated' | 'createdAt'>
  ) => Shipment;
  updateShipmentStatus: (shipmentId: string, status: ShipmentStatus) => void;

  stakeholders: ShipmentStakeholder[];
  inviteStakeholder: (payload: {
    shipmentId: string;
    name: string;
    company: string;
    role: StakeholderRole;
    email: string;
    phone: string;
    responsibilities: string;
  }) => void;
  respondToInvitation: (stakeholderId: string, decision: InvitationStatus) => void;

  documents: DocumentItem[];
  checklists: ChecklistItem[];
  uploadDocument: (payload: {
    shipmentId: string;
    name: string;
    type: DocumentItem['type'];
    fileName: string;
    fileSize: string;
    file: File;
  }) => DocumentItem;
  uploadCorrectedDocumentVersion: (docId: string, file: File) => Promise<DocumentItem | null>;
  processDocument: (docId: string) => void;
  updateDocumentFields: (
    docId: string,
    fields: DocumentItem['extractedFields'],
    reviewerNotes?: string
  ) => void;
  updateDocumentStatus: (docId: string, status: DocumentStatus, notes?: string) => void;

  tasks: LogisticsTask[];
  createTask: (
    payload: Omit<LogisticsTask, 'id' | 'createdAt' | 'shipmentRef'>
  ) => void;
  updateTask: (taskId: string, updates: Partial<LogisticsTask>) => void;
  updateTaskStatus: (taskId: string, status: TaskStatus) => void;

  activities: ActivityEvent[];
  aiPlans: Record<string, AIPlan>;
  regeneratePlan: (shipmentId: string) => void;

  alerts: BlockerAlert[];
  toggleAlertResolved: (alertId: string) => void;

  toasts: ToastMessage[];
  addToast: (toast: Omit<ToastMessage, 'id'>) => void;
  dismissToast: (id: string) => void;

  sidebarCollapsed: boolean;
  setSidebarCollapsed: (val: boolean) => void;

  // Transporter state & actions
  transportAssignments: TransportAssignment[];
  respondToTransportAssignment: (
    assignmentId: string,
    decision: 'Accepted' | 'Rejected',
    reason?: string
  ) => void;
  updateTransportStage: (
    assignmentId: string,
    payload: {
      stage: TransportStage;
      timestamp: string;
      location: string;
      remarks: string;
      documentAttached?: string;
    }
  ) => void;
  updateVehicleDriver: (
    assignmentId: string,
    updates: {
      vehicleNumber: string;
      vehicleType: string;
      containerCapacity: string;
      driverName: string;
      driverPhone: string;
    }
  ) => void;

  // Forwarder Quotations
  quotations: FreightQuotation[];
  updateQuotation: (
    quotationId: string,
    updates: Partial<FreightQuotation>
  ) => void;

  // Customs Clearances
  clearances: ClearanceRecord[];
  updateClearanceStatus: (
    clearanceId: string,
    status: ClearanceStatus,
    notes?: string,
    pendingRequirement?: string
  ) => void;

  // Shipping Line Operations
  bookings: BookingRequest[];
  respondToBooking: (
    bookingId: string,
    status: BookingRequest['status'],
    remarks?: string
  ) => void;
  containers: ContainerAllocation[];
  saveContainerAllocation: (payload: {
    id?: string;
    shipmentId: string;
    bookingRef: string;
    containerNumber: string;
    containerType: ContainerSizeType;
    capacity: string;
    gateInStatus: ContainerAllocation['gateInStatus'];
    allocationDate: string;
    gateInDeadline: string;
    remarks: string;
  }) => void;
  vessels: VesselSailing[];
  updateVesselStatus: (vesselId: string, status: SailingStatus) => void;
  billOfLadings: BillOfLadingRecord[];
  updateBillOfLadingStatus: (blId: string, status: BillOfLadingStatus) => void;

  backendStatus: { connected: boolean; backend?: string; version?: string };
  backendOffline: boolean;
  backendOfflineReason: string | null;
  coordinationPhase: string | null;
  syncShipmentWithAgents: (shipmentId: string) => Promise<void>;
  ecosystemOverview: EcosystemOverviewResponse | null;
  refreshEcosystem: () => Promise<void>;
}

const AppContext = createContext<AppContextValue | undefined>(undefined);

function nowStamp(): { date: string; time: string; full: string } {
  const now = new Date();
  const date = now.toISOString().slice(0, 10);
  const time = now.toTimeString().slice(0, 5);
  return { date, time, full: `${date} ${time}` };
}

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(false);
  const [user, setUser] = useState<UserProfile>(DEMO_PROFILES.exporter);
  const [shipments, setShipments] = useState<Shipment[]>(INITIAL_SHIPMENTS);
  const [stakeholders, setStakeholders] = useState<ShipmentStakeholder[]>(INITIAL_STAKEHOLDERS);
  const [documents, setDocuments] = useState<DocumentItem[]>(INITIAL_DOCUMENTS);
  const [checklists, setChecklists] = useState<ChecklistItem[]>(INITIAL_CHECKLISTS);
  const [tasks, setTasks] = useState<LogisticsTask[]>(INITIAL_TASKS);
  const [activities, setActivities] = useState<ActivityEvent[]>(INITIAL_ACTIVITIES);
  const [aiPlans, setAiPlans] = useState<Record<string, AIPlan>>(AI_PLANS);
  const [alerts, setAlerts] = useState<BlockerAlert[]>(INITIAL_ALERTS);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [transportAssignments, setTransportAssignments] = useState<TransportAssignment[]>(
    INITIAL_TRANSPORT_ASSIGNMENTS
  );
  const [quotations, setQuotations] = useState<FreightQuotation[]>(INITIAL_QUOTATIONS);
  const [clearances, setClearances] = useState<ClearanceRecord[]>(INITIAL_CLEARANCES);
  const [bookings, setBookings] = useState<BookingRequest[]>(INITIAL_BOOKINGS);
  const [containers, setContainers] = useState<ContainerAllocation[]>(INITIAL_CONTAINERS);
  const [vessels, setVessels] = useState<VesselSailing[]>(INITIAL_VESSELS);
  const [billOfLadings, setBillOfLadings] = useState<BillOfLadingRecord[]>(INITIAL_BL_RECORDS);
  const [backendStatus, setBackendStatus] = useState<{
    connected: boolean;
    backend?: string;
    version?: string;
  }>({ connected: false });
  const [backendOffline, setBackendOffline] = useState<boolean>(false);
  const [backendOfflineReason, setBackendOfflineReason] = useState<string | null>(null);
  const [coordinationPhase, setCoordinationPhase] = useState<string | null>(null);
  const [ecosystemOverview, setEcosystemOverview] = useState<EcosystemOverviewResponse | null>(null);

  const refreshEcosystem = useCallback(async () => {
    if (USE_MOCK_DATA) return;
    try {
      const overview = await fetchEcosystemOverview(user.id, user.role);
      setEcosystemOverview(overview);
      setBackendOffline(false);
      setBackendOfflineReason(null);
    } catch (err) {
      setBackendOffline(true);
      setBackendOfflineReason(
        err instanceof Error ? err.message : 'Unable to reach ecosystem backend.'
      );
    }
  }, [user.id, user.role]);

  useEffect(() => {
    if (isAuthenticated) {
      void refreshEcosystem();
    }
  }, [isAuthenticated, refreshEcosystem]);

  useEffect(() => {
    registerBackendOfflineListener((offline, reason) => {
      setBackendOffline(offline);
      setBackendOfflineReason(offline ? (reason ?? null) : null);
      if (offline) {
        setBackendStatus((prev) => ({ ...prev, connected: false }));
      }
    });
    return () => registerBackendOfflineListener(null);
  }, []);

  useEffect(() => {
    let active = true;
    checkBackendHealth().then((health) => {
      if (!active || !health) return;
      setBackendStatus({
        connected: true,
        backend: health.data_backend,
        version: health.version,
      });
      setBackendOffline(false);
    });
    return () => {
      active = false;
    };
  }, []);

  const addToast = useCallback((toast: Omit<ToastMessage, 'id'>) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { ...toast, id }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  useEffect(() => {
    registerApiToastHandler(addToast);
    return () => registerApiToastHandler(null);
  }, [addToast]);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushActivity = useCallback(
    (
      shipmentId: string,
      shipmentRef: string,
      type: ActivityEvent['type'],
      title: string,
      description: string,
      actorOverride?: { name: string; role: ActivityEvent['actorRole']; company: string }
    ) => {
      const { date, time } = nowStamp();
      const newEvent: ActivityEvent = {
        id: `act-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
        shipmentId,
        shipmentRef,
        type,
        title,
        description,
        date,
        time,
        actorName: actorOverride?.name ?? user.name,
        actorRole: actorOverride?.role ?? user.role,
        actorCompany: actorOverride?.company ?? user.company,
      };
      setActivities((prev) => [newEvent, ...prev]);
    },
    [user]
  );

  const login = useCallback(
    (email: string, role?: StakeholderRole) => {
      const targetRole =
        role ??
        (email.includes('freight') || email.includes('nordic') || email.includes('forwarder')
          ? 'freight_forwarder'
          : email.includes('customs') || email.includes('portclear')
            ? 'customs'
            : email.includes('liner') || email.includes('pacific') || email.includes('shippingline')
              ? 'shipping_liner'
              : email.includes('warehouse')
                ? 'warehouse'
                : email.includes('transporter')
                  ? 'transporter'
                  : 'exporter');
      const profile = { ...DEMO_PROFILES[targetRole] };
      if (email.trim()) {
        profile.email = email.trim();
        const override = resolveEmailPersonaOverride(email);
        if (override) {
          profile.id = override.userId;
          profile.company = override.company;
          profile.name = override.name;
          profile.avatarInitials = override.avatarInitials;
        }
      }
      setUser(profile);
      setIsAuthenticated(true);
      addToast({
        title: `Signed in as ${profile.name}`,
        description: `${profile.company} workspace ready.`,
        variant: 'success',
      });
    },
    [addToast]
  );

  const loginWithSession = useCallback(
    (session: DemoLoginResponse) => {
      const mappedRole = toFrontendRole(session.role);
      const baseProfile = DEMO_PROFILES[mappedRole];
      const profile: UserProfile = {
        ...baseProfile,
        id: session.user_id,
        name: session.name,
        email: session.email,
        company: session.company,
        role: mappedRole,
        avatarInitials: session.avatar_initials || baseProfile.avatarInitials,
      };
      setUser(profile);
      setIsAuthenticated(true);
      addToast({
        title: `Signed in as ${profile.name}`,
        description: `${profile.company} workspace ready.`,
        variant: 'success',
      });
    },
    [addToast]
  );

  const register = useCallback(
    (payload: {
      name: string;
      email: string;
      company: string;
      title: string;
      phone: string;
      location: string;
    }) => {
      const initials = payload.name
        .split(' ')
        .map((p) => p[0])
        .join('')
        .toUpperCase()
        .slice(0, 2);
      const newId = `USR-${Date.now()}`;
      setUser({
        ...DEMO_PROFILES.exporter,
        id: newId,
        name: payload.name,
        email: payload.email,
        company: payload.company,
        title: payload.title || 'Operations Lead',
        phone: payload.phone || '+91 44 2800 1000',
        location: payload.location || 'Chennai, India',
        role: 'exporter',
        avatarInitials: initials || 'LC',
      });
      setIsAuthenticated(true);
      addToast({
        title: 'Exporter workspace account created',
        description: `Registered ${payload.company} on LogiConnect.`,
        variant: 'success',
      });
    },
    [addToast]
  );

  const logout = useCallback(() => {
    clearAuthToken();
    setIsAuthenticated(false);
    addToast({
      title: 'Signed out',
      description: 'Your session has been closed.',
      variant: 'info',
    });
  }, [addToast]);

  const switchRole = useCallback(
    (role: StakeholderRole) => {
      setUser(DEMO_PROFILES[role]);
      addToast({
        title: `Switched workspace view`,
        description: `Active persona: ${DEMO_PROFILES[role].name} (${DEMO_PROFILES[role].company})`,
        variant: 'info',
      });
    },
    [addToast]
  );

  const updateProfile = useCallback(
    (updates: Partial<UserProfile>) => {
      setUser((prev) => ({ ...prev, ...updates }));
      addToast({
        title: 'Profile preferences saved',
        variant: 'success',
      });
    },
    [addToast]
  );

  const createShipment = useCallback(
    (data: Omit<Shipment, 'id' | 'status' | 'lastUpdated' | 'createdAt'>) => {
      const { date, full } = nowStamp();
      const newShipment: Shipment = {
        ...data,
        id: `shp-${Date.now().toString().slice(-4)}`,
        status: 'Planning',
        lastUpdated: full,
        createdAt: date,
      };
      setShipments((prev) => [newShipment, ...prev]);

      // Attach creator as first accepted stakeholder
      setStakeholders((prev) => [
        {
          id: `stk-${Date.now()}`,
          shipmentId: newShipment.id,
          name: user.name,
          company: user.company,
          role: user.role,
          email: user.email,
          phone: user.phone,
          invitationStatus: 'Accepted',
          invitedAt: date,
          respondedAt: date,
          responsibilities: 'Shipment initiator and primary commercial contact',
        },
        ...prev,
      ]);

      // Generate baseline checklist
      setChecklists((prev) => [
        {
          id: `chk-${Date.now()}-1`,
          shipmentId: newShipment.id,
          documentType: 'Commercial Invoice',
          requiredBy: 'customs',
          mandatory: true,
          status: 'Missing',
        },
        {
          id: `chk-${Date.now()}-2`,
          shipmentId: newShipment.id,
          documentType: 'Packing List',
          requiredBy: 'freight_forwarder',
          mandatory: true,
          status: 'Missing',
        },
        {
          id: `chk-${Date.now()}-3`,
          shipmentId: newShipment.id,
          documentType: 'Bill of Lading',
          requiredBy: 'shipping_liner',
          mandatory: true,
          status: 'Missing',
        },
        ...prev,
      ]);

      pushActivity(
        newShipment.id,
        newShipment.reference,
        'shipment_created',
        `Shipment ${newShipment.reference} created`,
        `${newShipment.name} registered for ${newShipment.originLocation} -> ${newShipment.destinationLocation}.`
      );

      addToast({
        title: `Shipment ${newShipment.reference} created`,
        description: 'Workspace initialized with document checklist and timeline.',
        variant: 'success',
      });

      if (!USE_MOCK_DATA) {
        void createEcosystemShipmentApi(user.id, user.role, {
          shipment_id: newShipment.reference,
          shipment_name: newShipment.name,
          exporter_name: user.company,
          origin: newShipment.originLocation,
          origin_port: newShipment.originPort,
          destination: newShipment.destinationLocation,
          destination_port: newShipment.destinationPort,
          cargo_name: newShipment.cargoDescription || newShipment.name,
          cargo_type: newShipment.cargoCategory || 'General Cargo',
          hs_code: newShipment.hsCode || '0904.11',
          gross_weight_kg: newShipment.weightKg || 1000,
          container_type: newShipment.packagingType || '20ft Standard',
          required_service_date: newShipment.expectedDeparture || '2026-07-01',
        })
          .then(() => refreshEcosystem())
          .catch((err) => {
            addToast({
              title: 'Ecosystem shipment sync failed',
              description: err instanceof Error ? err.message : 'Unable to persist shipment.',
              variant: 'error',
            });
          });

        generateBackendPlan(newShipment, user.id, user.role)
          .then((plan) => {
            setAiPlans((prev) => ({ ...prev, [newShipment.id]: plan }));
          })
          .catch(() => {
            // Error toast and offline banner already surfaced by apiRequest
          });
      }

      return newShipment;
    },
    [user, pushActivity, addToast, backendStatus.connected]
  );

  const updateShipmentStatus = useCallback(
    (shipmentId: string, status: ShipmentStatus) => {
      const { full } = nowStamp();
      let ref = shipmentId;
      setShipments((prev) =>
        prev.map((s) => {
          if (s.id === shipmentId) {
            ref = s.reference;
            return { ...s, status, lastUpdated: full };
          }
          return s;
        })
      );
      pushActivity(
        shipmentId,
        ref,
        'task_updated',
        `Shipment status updated to ${status}`,
        `Operational status moved to ${status} by ${user.name}.`
      );
      addToast({
        title: `Status updated to ${status}`,
        description: ref,
        variant: 'success',
      });
    },
    [user.name, pushActivity, addToast]
  );

  const inviteStakeholder = useCallback(
    (payload: {
      shipmentId: string;
      name: string;
      company: string;
      role: StakeholderRole;
      email: string;
      phone: string;
      responsibilities: string;
    }) => {
      const { date } = nowStamp();
      const target = shipments.find((s) => s.id === payload.shipmentId);
      const newMember: ShipmentStakeholder = {
        id: `stk-${Date.now()}`,
        shipmentId: payload.shipmentId,
        name: payload.name,
        company: payload.company,
        role: payload.role,
        email: payload.email,
        phone: payload.phone,
        invitationStatus: 'Pending',
        invitedAt: date,
        responsibilities: payload.responsibilities,
      };
      setStakeholders((prev) => [newMember, ...prev]);
      pushActivity(
        payload.shipmentId,
        target?.reference ?? payload.shipmentId,
        'stakeholder_invited',
        `Invited ${payload.company}`,
        `${payload.name} invited as ${payload.role.replace('_', ' ')} for ${target?.reference ?? 'shipment'}.`
      );
      addToast({
        title: 'Collaboration invitation sent',
        description: `${payload.name} (${payload.company}) is now Pending.`,
        variant: 'success',
      });
    },
    [shipments, pushActivity, addToast]
  );

  const respondToInvitation = useCallback(
    (stakeholderId: string, decision: InvitationStatus) => {
      const { date } = nowStamp();
      let target: ShipmentStakeholder | undefined;
      setStakeholders((prev) =>
        prev.map((stk) => {
          if (stk.id === stakeholderId) {
            target = { ...stk, invitationStatus: decision, respondedAt: date };
            return target;
          }
          return stk;
        })
      );
      if (target) {
        const shp = shipments.find((s) => s.id === target!.shipmentId);
        pushActivity(
          target.shipmentId,
          shp?.reference ?? target.shipmentId,
          'collaboration_response',
          `Invitation ${decision.toLowerCase()} by ${target.company}`,
          `${target.name} marked collaboration status as ${decision}.`
        );
      }
      addToast({
        title: `Invitation ${decision}`,
        variant: decision === 'Accepted' ? 'success' : 'warning',
      });
    },
    [shipments, pushActivity, addToast]
  );

  const applyBackendDocResult = useCallback(
    (doc: DocumentItem, res: BackendDocumentResponse): DocumentItem => {
      const backendMissing = res.validation?.missing_fields ?? [];
      const backendIssues = [
        ...(res.validation?.issues ?? []).map((i) => i.message),
        ...(res.validation?.mismatches ?? []),
        ...(res.metadata.last_error ? [res.metadata.last_error] : []),
      ];
      const passed =
        res.metadata.validation_status.toLowerCase() === 'passed' &&
        backendMissing.length === 0 &&
        backendIssues.length === 0;
      const procLower = res.metadata.processing_status.toLowerCase();
      const reviewStatus: DocumentStatus =
        procLower === 'quarantined' || procLower === 'processing_failed'
          ? 'Rejected'
          : passed
            ? 'Validated'
            : 'Needs Review';

      const backendFields = res.extraction?.fields
        ? Object.entries(res.extraction.fields).map(([key, item]) => {
            const valStr =
              item.value === null || item.value === undefined
                ? ''
                : Array.isArray(item.value)
                  ? item.value.join(', ')
                  : String(item.value);
            return {
              key,
              label: key
                .replace(/_/g, ' ')
                .replace(/\b\w/g, (c) => c.toUpperCase()),
              value: valStr,
              confidence: Math.round((item.confidence ?? 0) * 100),
              status: !valStr
                ? ('missing' as const)
                : item.review_required
                  ? ('warning' as const)
                  : ('matched' as const),
            };
          })
        : doc.extractedFields;

      return {
        ...doc,
        backendDocumentId: res.metadata.document_id,
        version: res.metadata.version ?? doc.version ?? 1,
        versionGroupId: res.metadata.version_group_id ?? res.metadata.document_id,
        previousVersionId: res.metadata.previous_version_id ?? doc.previousVersionId,
        processingStatus: passed ? 'Completed' : 'Flagged',
        validationStatus: passed ? 'Passed' : 'Issues Found',
        reviewStatus,
        missingFields: backendMissing,
        errors: backendIssues,
        extractedFields: backendFields,
      };
    },
    []
  );

  const uploadDocument = useCallback(
    (payload: {
      shipmentId: string;
      name: string;
      type: DocumentItem['type'];
      fileName: string;
      fileSize: string;
      file: File;
    }) => {
      const { date } = nowStamp();
      const shp = shipments.find((s) => s.id === payload.shipmentId);
      const newDoc: DocumentItem = {
        id: `doc-${Date.now().toString().slice(-4)}`,
        shipmentId: payload.shipmentId,
        shipmentRef: shp?.reference ?? 'EXP-NEW',
        name: payload.name,
        type: payload.type,
        fileName: payload.fileName,
        fileSize: payload.fileSize,
        uploadDate: date,
        uploadedBy: user.name,
        uploadedByRole: user.role,
        version: 1,
        processingStatus: 'Queued',
        validationStatus: 'Pending',
        reviewStatus: 'Uploaded',
        missingFields: [],
        errors: [],
        extractedFields: [
          { key: 'shipmentRef', label: 'Shipment Reference', value: shp?.reference ?? '—', confidence: 97, status: 'matched' },
          { key: 'cargoCategory', label: 'Cargo Category', value: shp?.cargoCategory ?? 'General Cargo', confidence: 92, status: 'matched' },
          { key: 'grossWeight', label: 'Declared Weight', value: shp ? `${shp.weightKg.toLocaleString()} kg` : 'Pending extraction', confidence: 88, status: 'matched' },
        ],
      };

      setDocuments((prev) => [newDoc, ...prev]);
      setChecklists((prev) =>
        prev.map((item) =>
          item.shipmentId === payload.shipmentId && item.documentType === payload.type
            ? { ...item, status: 'Uploaded', documentId: newDoc.id }
            : item
        )
      );
      pushActivity(
        payload.shipmentId,
        newDoc.shipmentRef,
        'document_uploaded',
        `${payload.type} uploaded`,
        `${payload.fileName} (${payload.fileSize}) added to Document Centre.`
      );
      addToast({
        title: 'Document uploaded',
        description: `${payload.fileName} is queued for processing.`,
        variant: 'info',
      });

      if (!USE_MOCK_DATA && shp) {
        ensureBackendShipmentSeeded(shp, user.id, user.role)
          .then(() =>
            uploadAndProcessBackendDocument(
              shp.reference,
              payload.file,
              user.id,
              user.role
            )
          )
          .then((res) => {
            const updated = applyBackendDocResult(newDoc, res);
            setDocuments((prev) =>
              prev.map((d) => (d.id === newDoc.id ? updated : d))
            );
            const issueCount = updated.errors.length + updated.missingFields.length;
            addToast({
              title:
                updated.validationStatus === 'Passed'
                  ? `Validation passed: ${payload.fileName}`
                  : `Validation flagged ${issueCount} issue(s): ${payload.fileName}`,
              description:
                issueCount > 0
                  ? [...updated.errors, ...updated.missingFields].slice(0, 2).join(' · ')
                  : 'Document processed and validated cleanly.',
              variant: updated.validationStatus === 'Passed' ? 'success' : 'warning',
            });
            triggerDocumentAutomation(
              res.metadata.document_id,
              ['in_app'],
              user.id,
              user.role
            );
          })
          .catch(() => {
            // Error toast and offline banner already surfaced by apiRequest
          });
      }

      return newDoc;
    },
    [shipments, user, pushActivity, addToast, applyBackendDocResult]
  );

  const uploadCorrectedDocumentVersion = useCallback(
    async (docId: string, file: File): Promise<DocumentItem | null> => {
      const existing = documents.find((d) => d.id === docId);
      if (!existing) return null;
      const { date } = nowStamp();
      const kb = Math.max(1, Math.round(file.size / 1024));
      const fileSize = kb > 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`;
      const nextVerNum = (existing.version ?? 1) + 1;

      if (!USE_MOCK_DATA && existing.backendDocumentId) {
        try {
          const res = await uploadCorrectedDocumentVersionApi(
            existing.backendDocumentId,
            file,
            user.id,
            user.role,
            existing.shipmentRef
          );
          const nextDocBase: DocumentItem = {
            ...existing,
            id: `doc-${Date.now().toString().slice(-4)}`,
            fileName: file.name,
            fileSize,
            uploadDate: date,
            uploadedBy: user.name,
            uploadedByRole: user.role,
            version: res.metadata.version ?? nextVerNum,
            versionGroupId:
              res.metadata.version_group_id ?? existing.versionGroupId ?? existing.backendDocumentId,
            previousVersionId: existing.backendDocumentId,
          };
          const updated = applyBackendDocResult(nextDocBase, res);
          setDocuments((prev) => [updated, ...prev]);
          pushActivity(
            existing.shipmentId,
            existing.shipmentRef,
            'document_uploaded',
            `${existing.type} v${updated.version} uploaded`,
            `Corrected file ${file.name} (${fileSize}) uploaded and validated.`
          );
          addToast({
            title: `Corrected version v${updated.version} uploaded`,
            description:
              updated.validationStatus === 'Passed'
                ? 'Backend validation passed.'
                : `${updated.errors.length + updated.missingFields.length} issue(s) remain.`,
            variant: updated.validationStatus === 'Passed' ? 'success' : 'warning',
          });
          return updated;
        } catch {
          return null;
        }
      }

      const localNext: DocumentItem = {
        ...existing,
        id: `doc-${Date.now().toString().slice(-4)}`,
        fileName: file.name,
        fileSize,
        uploadDate: date,
        uploadedBy: user.name,
        uploadedByRole: user.role,
        version: nextVerNum,
        versionGroupId: existing.versionGroupId ?? existing.id,
        previousVersionId: existing.id,
        processingStatus: 'Completed',
        validationStatus: 'Passed',
        reviewStatus: 'Validated',
        missingFields: [],
        errors: [],
      };
      setDocuments((prev) => [localNext, ...prev]);
      addToast({
        title: `Corrected version v${nextVerNum} uploaded`,
        description: `${file.name} added to version history.`,
        variant: 'success',
      });
      return localNext;
    },
    [documents, user, applyBackendDocResult, pushActivity, addToast]
  );

  const processDocument = useCallback(
    (docId: string) => {
      let target: DocumentItem | undefined;
      setDocuments((prev) =>
        prev.map((doc) => {
          if (doc.id !== docId) return doc;
          const hasMissing = doc.missingFields.length > 0 || doc.errors.length > 0;
          target = {
            ...doc,
            processingStatus: hasMissing ? 'Flagged' : 'Completed',
            validationStatus: hasMissing ? 'Issues Found' : 'Passed',
            reviewStatus: hasMissing ? 'Needs Review' : 'Validated',
          };
          return target;
        })
      );
      if (target) {
        pushActivity(
          target.shipmentId,
          target.shipmentRef,
          'document_processed',
          `${target.type} processed`,
          `Extraction completed with status: ${target.reviewStatus}.`,
          { name: 'Document Verification Engine', role: 'ai_planner', company: 'LogiConnect Verification' }
        );
        addToast({
          title: `Document processed: ${target.reviewStatus}`,
          description: target.name,
          variant: target.reviewStatus === 'Validated' ? 'success' : 'warning',
        });
      }
    },
    [pushActivity, addToast]
  );

  const updateDocumentFields = useCallback(
    (docId: string, fields: DocumentItem['extractedFields'], reviewerNotes?: string) => {
      const targetDoc = documents.find((d) => d.id === docId);
      const missing = fields.filter((f) => !f.value.trim()).map((f) => f.label);
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === docId
            ? {
                ...doc,
                extractedFields: fields.map((f) =>
                  f.value.trim()
                    ? { ...f, status: f.status === 'missing' ? 'matched' : f.status }
                    : { ...f, status: 'missing' }
                ),
                missingFields: missing,
                errors: missing.length === 0 ? [] : doc.errors,
                validationStatus: missing.length === 0 ? 'Passed' : 'Issues Found',
                reviewStatus: missing.length === 0 ? 'Validated' : 'Needs Review',
                reviewerNotes: reviewerNotes ?? doc.reviewerNotes,
              }
            : doc
        )
      );

      if (!USE_MOCK_DATA && targetDoc?.backendDocumentId) {
        const decisions = fields
          .filter((f) => f.value.trim())
          .map((f) => ({
            field_name: f.key,
            action: 'corrected' as const,
            corrected_value: f.value,
          }));
        if (decisions.length > 0) {
          void reviewBackendDocumentApi(
            targetDoc.backendDocumentId,
            {
              decisions,
              review_note: reviewerNotes,
            },
            user.id,
            user.role
          )
            .then((res) => {
              setDocuments((prev) =>
                prev.map((d) => (d.id === docId ? applyBackendDocResult(d, res) : d))
              );
            })
            .catch(() => {
              // Error toast surfaced by apiRequest
            });
        }
      }

      addToast({
        title: 'Document details updated',
        description:
          missing.length === 0
            ? 'All required fields populated and validated.'
            : `${missing.length} field(s) still require values.`,
        variant: missing.length === 0 ? 'success' : 'warning',
      });
    },
    [documents, user.id, user.role, applyBackendDocResult, addToast]
  );

  const updateDocumentStatus = useCallback(
    (docId: string, status: DocumentStatus, notes?: string) => {
      let target: DocumentItem | undefined;
      setDocuments((prev) =>
        prev.map((doc) => {
          if (doc.id !== docId) return doc;
          target = {
            ...doc,
            reviewStatus: status,
            processingStatus: status === 'Processing' ? 'Queued' : status === 'Rejected' ? 'Flagged' : 'Completed',
            validationStatus:
              status === 'Approved' || status === 'Validated'
                ? 'Passed'
                : status === 'Rejected' || status === 'Needs Review'
                  ? 'Issues Found'
                  : doc.validationStatus,
            reviewerNotes: notes ?? doc.reviewerNotes,
          };
          return target;
        })
      );
      if (target) {
        if (
          !USE_MOCK_DATA &&
          target.backendDocumentId &&
          (status === 'Approved' || status === 'Rejected')
        ) {
          void reviewBackendDocumentApi(
            target.backendDocumentId,
            {
              overall_approval: status === 'Approved' ? 'approved' : 'rejected',
              review_note: notes,
            },
            user.id,
            user.role
          )
            .then((res) => {
              setDocuments((prev) =>
                prev.map((d) => (d.id === docId ? applyBackendDocResult(d, res) : d))
              );
            })
            .catch(() => {
              // Error toast surfaced by apiRequest
            });
        }
        if (status === 'Approved' || status === 'Validated') {
          setChecklists((prev) =>
            prev.map((c) =>
              c.documentId === docId ||
              (c.shipmentId === target!.shipmentId && c.documentType === target!.type)
                ? { ...c, status: 'Verified', documentId: docId }
                : c
            )
          );
        }
        pushActivity(
          target.shipmentId,
          target.shipmentRef,
          'document_processed',
          `${target.type} marked ${status}`,
          notes ? `${notes}` : `Review status updated to ${status} by ${user.name}.`
        );
        addToast({
          title: `Document ${status}`,
          description: target.name,
          variant: status === 'Rejected' ? 'error' : 'success',
        });
      }
    },
    [user.id, user.name, user.role, applyBackendDocResult, pushActivity, addToast]
  );

  const createTask = useCallback(
    (payload: Omit<LogisticsTask, 'id' | 'createdAt' | 'shipmentRef'>) => {
      const { date } = nowStamp();
      const shp = shipments.find((s) => s.id === payload.shipmentId);
      const newTask: LogisticsTask = {
        ...payload,
        id: `tsk-${Date.now().toString().slice(-4)}`,
        shipmentRef: shp?.reference ?? 'EXP-GEN',
        createdAt: date,
      };
      setTasks((prev) => [newTask, ...prev]);
      pushActivity(
        payload.shipmentId,
        newTask.shipmentRef,
        'task_created',
        `Task created: ${payload.title}`,
        `Assigned to ${payload.assignedStakeholder} (Due ${payload.dueDate}).`
      );
      addToast({
        title: 'Task created',
        description: newTask.title,
        variant: 'success',
      });

      if (!USE_MOCK_DATA && shp) {
        ensureBackendShipmentSeeded(shp, user.id, user.role)
          .then(() =>
            createBackendTask(
              shp.reference,
              payload.title,
              payload.description,
              payload.dueDate,
              payload.priority,
              user.id,
              user.role
            )
          )
          .catch(() => {
            // Error toast and offline banner already surfaced by apiRequest
          });
      }
    },
    [shipments, user.id, user.role, pushActivity, addToast, backendStatus.connected]
  );

  const updateTask = useCallback(
    (taskId: string, updates: Partial<LogisticsTask>) => {
      setTasks((prev) =>
        prev.map((t) => {
          if (t.id !== taskId) return t;
          const shp = updates.shipmentId
            ? shipments.find((s) => s.id === updates.shipmentId)
            : undefined;
          return {
            ...t,
            ...updates,
            shipmentRef: shp?.reference ?? t.shipmentRef,
          };
        })
      );
      addToast({
        title: 'Task updated',
        variant: 'success',
      });
    },
    [shipments, addToast]
  );

  const updateTaskStatus = useCallback(
    (taskId: string, status: TaskStatus) => {
      let target: LogisticsTask | undefined;
      setTasks((prev) =>
        prev.map((t) => {
          if (t.id === taskId) {
            target = { ...t, status };
            return target;
          }
          return t;
        })
      );
      if (target) {
        pushActivity(
          target.shipmentId,
          target.shipmentRef,
          'task_updated',
          `Task moved to ${status}`,
          `${target.title} marked as ${status}.`
        );
        addToast({
          title: `Task ${status}`,
          description: target.title,
          variant: status === 'Completed' ? 'success' : 'info',
        });
      }
    },
    [pushActivity, addToast]
  );

  const regeneratePlan = useCallback(
    (shipmentId: string) => {
      const shp = shipments.find((s) => s.id === shipmentId);
      if (!shp) return;
      const { full } = nowStamp();
      setAiPlans((prev) => {
        const existing = prev[shipmentId] ?? {
          shipmentId,
          generatedAt: full,
          cargoAnalysis: {
            summary: `${shp.weightKg.toLocaleString()} kg / ${shp.volumeCbm} m³ (${shp.cargoCategory}) configured for ${shp.packagingType}.`,
            handlingClassification: `${shp.cargoCategory} — ${shp.specialRequirements.join(', ') || 'Standard dry cargo'}`,
            containerRecommendation: shp.packagingType || '20ft Dry Container',
            planningConsiderations: [
              `Maintain compliance with ${shp.incoterms} handoff milestones.`,
              `Verify HS ${shp.hsCode} tariff classification prior to export customs filing.`,
            ],
          },
          ports: [
            {
              id: `prt-${shipmentId}-1`,
              name: shp.originPort || `${shp.originLocation} Terminal`,
              code: 'ORG',
              country: shp.originCountry,
              role: 'Origin',
              congestionLevel: 'Low',
              avgDwellHours: 30,
              customsDigitization: 'Electronic EDI Active',
              recommended: true,
              rationale: `Primary export gateway for ${shp.originLocation}.`,
            },
            {
              id: `prt-${shipmentId}-2`,
              name: shp.destinationPort || `${shp.destinationLocation} Gateway`,
              code: 'DST',
              country: shp.destinationCountry,
              role: 'Destination',
              congestionLevel: 'Low',
              avgDwellHours: 28,
              customsDigitization: 'Automated Pre-Clearance',
              recommended: true,
              rationale: `Optimal inland distance to ${shp.destinationLocation}.`,
            },
          ],
          routes: [
            {
              id: `rte-${shipmentId}-1`,
              name: `Primary ${shp.transportMode} Corridor`,
              mode: shp.transportMode,
              corridor: `${shp.originPort} → ${shp.destinationPort}`,
              transitDays: shp.transportMode === 'Air Freight' ? 2 : 24,
              reliabilityScore: 94,
              estimatedCostIndex: shp.transportMode === 'Air Freight' ? '$6,400' : '$3,100',
              transshipmentStops: 0,
              co2EstimateTons: shp.transportMode === 'Air Freight' ? 5.2 : 1.35,
              recommended: true,
              highlights: 'Direct corridor minimizing intermediate re-handling.',
              waypoints: [shp.originLocation, shp.originPort, shp.destinationPort, shp.destinationLocation],
            },
            {
              id: `rte-${shipmentId}-2`,
              name: `Secondary Hub Consolidation Route`,
              mode: 'Multimodal',
              corridor: `${shp.originPort} → Hub Transfer → ${shp.destinationPort}`,
              transitDays: shp.transportMode === 'Air Freight' ? 4 : 29,
              reliabilityScore: 87,
              estimatedCostIndex: shp.transportMode === 'Air Freight' ? '$5,200' : '$2,780',
              transshipmentStops: 1,
              co2EstimateTons: shp.transportMode === 'Air Freight' ? 4.8 : 1.49,
              recommended: false,
              highlights: 'Lower freight cost with +5 days buffer.',
              waypoints: [shp.originLocation, shp.originPort, 'Regional Hub', shp.destinationPort, shp.destinationLocation],
            },
          ],
          partners: [
            {
              id: `ptr-${shipmentId}-1`,
              company: 'NordicBridge Freight Partners',
              role: 'freight_forwarder',
              headquarters: 'Hamburg, Germany',
              corridorExperience: 'Cross-border freight & customs coordination',
              onTimeRate: '96.1%',
              activeCapacity: 'Confirmed allocation',
              recommended: true,
              rationale: 'Strong reliability score on this destination corridor.',
            },
          ],
          planningSummary: {
            headline: `Direct ${shp.transportMode} dispatch via ${shp.originPort} provides the strongest schedule reliability.`,
            recommendedStrategy: `Confirm carrier space ahead of ${shp.expectedDeparture} departure and finalize mandatory export documents 72h prior.`,
            warnings: ['Ensure all mandatory documents are validated before terminal cut-off.'],
            considerations: [`Incoterm ${shp.incoterms} governs risk transfer at ${shp.destinationPort}.`],
          },
        };
        return {
          ...prev,
          [shipmentId]: {
            ...existing,
            generatedAt: full,
          },
        };
      });
      pushActivity(
        shipmentId,
        shp.reference,
        'planning_generated',
        `AI logistics plan refreshed for ${shp.reference}`,
        `Port, route, and partner recommendations updated using latest cargo specs.`,
        { name: 'AI Route Planner', role: 'ai_planner', company: 'LogiConnect Planning' }
      );
      addToast({
        title: 'AI logistics plan updated',
        description: `Recommendations refreshed for ${shp.reference}.`,
        variant: 'success',
      });

      if (!USE_MOCK_DATA) {
        generateBackendPlan(shp, user.id, user.role)
          .then((backendPlan) => {
            setAiPlans((prev) => {
              const existing = prev[shipmentId];
              return {
                ...prev,
                [shipmentId]: {
                  ...backendPlan,
                  ports: backendPlan.ports.length > 0 ? backendPlan.ports : (existing?.ports ?? []),
                  routes: backendPlan.routes.length > 0 ? backendPlan.routes : (existing?.routes ?? []),
                  partners:
                    backendPlan.partners.length > 0
                      ? backendPlan.partners
                      : (existing?.partners ?? []),
                },
              };
            });
          })
          .catch(() => {
            // Error toast and offline banner already surfaced by apiRequest
          });
      }
    },
    [shipments, user.id, user.role, pushActivity, addToast, backendStatus.connected]
  );

  const syncShipmentWithAgents = useCallback(
    async (shipmentId: string) => {
      const shp = shipments.find((s) => s.id === shipmentId);
      if (!shp) return;

      if (USE_MOCK_DATA) {
        addToast({
          title: 'Mock mode enabled',
          description: 'VITE_USE_MOCK=true is active; skipping live 5-agent backend sync.',
          variant: 'info',
        });
        return;
      }

      setCoordinationPhase(`Seeding ${shp.reference}...`);
      try {
        await ensureBackendShipmentSeeded(shp, user.id, user.role);
        setCoordinationPhase('Running Blocker & Coordinator Agents...');
        const [backendBlockers, coordResult] = await Promise.all([
          analyzeBackendBlockers(shp.reference, shp.id, user.id, user.role),
          runBackendCoordinationCycle(shp.reference, user.id, user.role),
        ]);

        if (backendBlockers.length > 0) {
          setAlerts((prev) => {
            const existingIds = new Set(prev.map((a) => a.id));
            const fresh = backendBlockers.filter((b) => !existingIds.has(b.id));
            return [...fresh, ...prev];
          });
        }

        if (coordResult.updates.length > 0) {
          setActivities((prev) => {
            const existingIds = new Set(prev.map((a) => a.id));
            const fresh: ActivityEvent[] = coordResult.updates
              .filter((u) => !existingIds.has(u.update_id))
              .map((u) => ({
                id: u.update_id,
                shipmentId: shp.id,
                shipmentRef: shp.reference,
                type: 'planning_generated',
                title: u.title,
                description: u.message,
                date: u.created_at.slice(0, 10),
                time: u.created_at.slice(11, 16),
                actorName: 'Coordinator & Update Agents',
                actorRole: 'ai_planner',
                actorCompany: 'LogiConnect Multi-Agent Bus',
              }));
            return [...fresh, ...prev];
          });
        }

        addToast({
          title: `5-Agent Coordination Completed`,
          description: `${coordResult.cycle.rounds_executed} round(s), ${backendBlockers.length} blocker(s) checked, ${coordResult.updates.length} update(s).`,
          variant: 'success',
        });
      } catch {
        // Error toast and offline banner already surfaced by apiRequest
      } finally {
        setCoordinationPhase(null);
      }
    },
    [shipments, backendStatus.connected, user.id, user.role, addToast]
  );

  const toggleAlertResolved = useCallback(
    (alertId: string) => {
      setAlerts((prev) =>
        prev.map((a) => (a.id === alertId ? { ...a, resolved: !a.resolved } : a))
      );
      addToast({
        title: 'Alert status updated',
        variant: 'info',
      });
    },
    [addToast]
  );

  const respondToTransportAssignment = useCallback(
    (assignmentId: string, decision: 'Accepted' | 'Rejected', reason?: string) => {
      let targetRef = '';
      let targetShpId = '';
      setTransportAssignments((prev) =>
        prev.map((a) => {
          if (a.id !== assignmentId) return a;
          targetRef = a.shipmentRef;
          targetShpId = a.shipmentId;
          const nextStage: TransportStage =
            decision === 'Accepted' ? 'Assignment Accepted' : a.stage;
          return {
            ...a,
            decision,
            rejectionReason: reason,
            stage: nextStage,
            updates: [
              {
                id: `tu-${Date.now()}`,
                stage: nextStage,
                timestamp: nowStamp().full,
                location: a.pickupLocation,
                remarks:
                  decision === 'Accepted'
                    ? 'Transporter accepted haulage assignment.'
                    : `Assignment rejected: ${reason || 'Capacity unavailable'}`,
              },
              ...a.updates,
            ],
          };
        })
      );
      if (targetShpId) {
        pushActivity(
          targetShpId,
          targetRef,
          'transport_updated',
          `Transport assignment ${decision.toLowerCase()} (${targetRef})`,
          reason ? `Reason: ${reason}` : 'Vehicle dispatch preparation active.'
        );
      }
      addToast({
        title: `Assignment ${decision}`,
        description: targetRef,
        variant: decision === 'Accepted' ? 'success' : 'warning',
      });
    },
    [pushActivity, addToast]
  );

  const updateTransportStage = useCallback(
    (
      assignmentId: string,
      payload: {
        stage: TransportStage;
        timestamp: string;
        location: string;
        remarks: string;
        documentAttached?: string;
      }
    ) => {
      let targetRef = '';
      let targetShpId = '';
      setTransportAssignments((prev) =>
        prev.map((a) => {
          if (a.id !== assignmentId) return a;
          targetRef = a.shipmentRef;
          targetShpId = a.shipmentId;
          return {
            ...a,
            stage: payload.stage,
            updates: [
              {
                id: `tu-${Date.now()}`,
                ...payload,
              },
              ...a.updates,
            ],
          };
        })
      );
      if (targetShpId) {
        pushActivity(
          targetShpId,
          targetRef,
          'transport_updated',
          `Transport stage updated: ${payload.stage}`,
          `${payload.location} — ${payload.remarks}`
        );
      }
      addToast({
        title: `Transport updated to ${payload.stage}`,
        description: `${targetRef} · ${payload.location}`,
        variant: 'success',
      });
    },
    [pushActivity, addToast]
  );

  const updateVehicleDriver = useCallback(
    (
      assignmentId: string,
      updates: {
        vehicleNumber: string;
        vehicleType: string;
        containerCapacity: string;
        driverName: string;
        driverPhone: string;
      }
    ) => {
      setTransportAssignments((prev) =>
        prev.map((a) => (a.id === assignmentId ? { ...a, ...updates } : a))
      );
      addToast({
        title: 'Vehicle & driver details saved',
        description: `${updates.vehicleNumber} · ${updates.driverName}`,
        variant: 'success',
      });
    },
    [addToast]
  );

  const updateQuotation = useCallback(
    (quotationId: string, updates: Partial<FreightQuotation>) => {
      let targetRef = '';
      let targetShpId = '';
      setQuotations((prev) =>
        prev.map((q) => {
          if (q.id !== quotationId) return q;
          targetRef = q.shipmentRef;
          targetShpId = q.shipmentId;
          return { ...q, ...updates };
        })
      );
      if (targetShpId && updates.status === 'Sent') {
        pushActivity(
          targetShpId,
          targetRef,
          'planning_generated',
          `Freight quotation sent for ${targetRef}`,
          `Estimated freight ${updates.estimatedCost ?? ''} forwarded to exporter.`
        );
      }
      addToast({
        title: updates.status === 'Sent' ? 'Quotation sent to exporter' : 'Quotation updated',
        description: targetRef,
        variant: 'success',
      });
    },
    [pushActivity, addToast]
  );

  const updateClearanceStatus = useCallback(
    (
      clearanceId: string,
      status: ClearanceStatus,
      notes?: string,
      pendingRequirement?: string
    ) => {
      let targetRef = '';
      let targetShpId = '';
      setClearances((prev) =>
        prev.map((c) => {
          if (c.id !== clearanceId) return c;
          targetRef = c.shipmentRef;
          targetShpId = c.shipmentId;
          return {
            ...c,
            status,
            notes: notes ?? c.notes,
            pendingRequirement:
              pendingRequirement ?? (status === 'Clearance Approved' ? 'None' : c.pendingRequirement),
            clearanceDate: status === 'Clearance Approved' ? nowStamp().date : c.clearanceDate,
          };
        })
      );
      if (targetShpId) {
        if (status === 'Clearance Approved') {
          setShipments((prev) =>
            prev.map((s) => (s.id === targetShpId ? { ...s, status: 'Cleared' } : s))
          );
        }
        pushActivity(
          targetShpId,
          targetRef,
          'clearance_updated',
          `Customs status updated: ${status}`,
          notes ?? `Clearance stage changed for ${targetRef}.`
        );
      }
      addToast({
        title: `Clearance status: ${status}`,
        description: targetRef,
        variant: status === 'ClearanceRejected' as never || status === 'Clearance Rejected' ? 'warning' : 'success',
      });
    },
    [pushActivity, addToast]
  );

  const respondToBooking = useCallback(
    (bookingId: string, status: BookingRequest['status'], remarks?: string) => {
      let targetRef = '';
      let targetShpId = '';
      let bookingRef = '';
      setBookings((prev) =>
        prev.map((b) => {
          if (b.id !== bookingId) return b;
          targetRef = b.shipmentRef;
          targetShpId = b.shipmentId;
          bookingRef = b.bookingRef;
          return { ...b, status, remarks: remarks ?? b.remarks };
        })
      );
      if (targetShpId) {
        if (status === 'Confirmed') {
          setShipments((prev) =>
            prev.map((s) =>
              s.id === targetShpId ? { ...s, status: 'Booking Confirmed', bookingReference: bookingRef } : s
            )
          );
        }
        pushActivity(
          targetShpId,
          targetRef,
          'booking_updated',
          `Booking ${bookingRef} ${status.toLowerCase()}`,
          remarks ?? `Shipping line marked booking request ${status}.`
        );
      }
      addToast({
        title: `Booking ${status}`,
        description: `${bookingRef} · ${targetRef}`,
        variant: status === 'Rejected' ? 'warning' : 'success',
      });
    },
    [pushActivity, addToast]
  );

  const saveContainerAllocation = useCallback(
    (payload: {
      id?: string;
      shipmentId: string;
      bookingRef: string;
      containerNumber: string;
      containerType: ContainerSizeType;
      capacity: string;
      gateInStatus: ContainerAllocation['gateInStatus'];
      allocationDate: string;
      gateInDeadline: string;
      remarks: string;
    }) => {
      const shp = shipments.find((s) => s.id === payload.shipmentId);
      const shpRef = shp?.reference ?? payload.shipmentId;
      if (payload.id) {
        setContainers((prev) =>
          prev.map((c) =>
            c.id === payload.id
              ? { ...c, ...payload, shipmentRef: shpRef, allocationStatus: 'Allocated' }
              : c
          )
        );
      } else {
        const newAlloc: ContainerAllocation = {
          id: `cnt-${Date.now()}`,
          shipmentId: payload.shipmentId,
          shipmentRef: shpRef,
          bookingRef: payload.bookingRef,
          containerNumber: payload.containerNumber,
          containerType: payload.containerType,
          capacity: payload.capacity,
          allocationStatus: 'Allocated',
          gateInStatus: payload.gateInStatus,
          allocationDate: payload.allocationDate,
          gateInDeadline: payload.gateInDeadline,
          remarks: payload.remarks,
        };
        setContainers((prev) => [newAlloc, ...prev]);
      }
      if (shp) {
        setShipments((prev) =>
          prev.map((s) =>
            s.id === shp.id
              ? { ...s, containerAllocation: `${payload.containerNumber} (${payload.containerType})` }
              : s
          )
        );
      }
      pushActivity(
        payload.shipmentId,
        shpRef,
        'container_allocated',
        `Container ${payload.containerNumber} allocated`,
        `${payload.containerType} assigned (${payload.gateInStatus}).`
      );
      addToast({
        title: `Container ${payload.containerNumber} saved`,
        description: `${shpRef} · ${payload.containerType}`,
        variant: 'success',
      });
    },
    [shipments, pushActivity, addToast]
  );

  const updateVesselStatus = useCallback(
    (vesselId: string, status: SailingStatus) => {
      let vesselName = '';
      setVessels((prev) =>
        prev.map((v) => {
          if (v.id !== vesselId) return v;
          vesselName = v.vesselName;
          return {
            ...v,
            status,
            atd: status === 'Departed' && v.atd === '—' ? nowStamp().date : v.atd,
            ata: status === 'Arrived' && v.ata === '—' ? nowStamp().date : v.ata,
          };
        })
      );
      addToast({
        title: `${vesselName} status updated`,
        description: status,
        variant: status === 'Delayed' ? 'warning' : 'success',
      });
    },
    [addToast]
  );

  const updateBillOfLadingStatus = useCallback(
    (blId: string, status: BillOfLadingStatus) => {
      const target = billOfLadings.find((b) => b.id === blId);
      if (!target) return;
      if (status === 'Final B/L Issued') {
        const booking = bookings.find((b) => b.shipmentId === target.shipmentId);
        const container = containers.find((c) => c.shipmentId === target.shipmentId);
        if (booking?.status !== 'Confirmed' || container?.allocationStatus !== 'Allocated') {
          addToast({
            title: 'Cannot issue Final B/L yet',
            description: 'Booking confirmation and container allocation must be completed first.',
            variant: 'error',
          });
          return;
        }
      }
      setBillOfLadings((prev) =>
        prev.map((b) =>
          b.id === blId
            ? {
                ...b,
                status,
                issueDate: status === 'Final B/L Issued' ? nowStamp().date : b.issueDate,
              }
            : b
        )
      );
      pushActivity(
        target.shipmentId,
        target.shipmentRef,
        'bl_updated',
        `Bill of Lading ${target.blNumber}: ${status}`,
        `Vessel ${target.vesselName} (${target.voyageNumber}).`
      );
      addToast({
        title: `Bill of Lading: ${status}`,
        description: target.blNumber,
        variant: 'success',
      });
    },
    [billOfLadings, bookings, containers, pushActivity, addToast]
  );

  return (
    <AppContext.Provider
      value={{
        isAuthenticated,
        user,
        login,
        loginWithSession,
        register,
        logout,
        switchRole,
        updateProfile,
        shipments,
        createShipment,
        updateShipmentStatus,
        stakeholders,
        inviteStakeholder,
        respondToInvitation,
        documents,
        checklists,
        uploadDocument,
        uploadCorrectedDocumentVersion,
        processDocument,
        updateDocumentFields,
        updateDocumentStatus,
        tasks,
        createTask,
        updateTask,
        updateTaskStatus,
        activities,
        aiPlans,
        regeneratePlan,
        alerts,
        toggleAlertResolved,
        toasts,
        addToast,
        dismissToast,
        sidebarCollapsed,
        setSidebarCollapsed,
        transportAssignments,
        respondToTransportAssignment,
        updateTransportStage,
        updateVehicleDriver,
        quotations,
        updateQuotation,
        clearances,
        updateClearanceStatus,
        bookings,
        respondToBooking,
        containers,
        saveContainerAllocation,
        vessels,
        updateVesselStatus,
        billOfLadings,
        updateBillOfLadingStatus,
        backendStatus,
        backendOffline,
        backendOfflineReason,
        coordinationPhase,
        syncShipmentWithAgents,
        ecosystemOverview,
        refreshEcosystem,
      }}
    >
      {children}
    </AppContext.Provider>
  );
};

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
