import React, { useEffect, useCallback } from 'react';
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import Lenis from 'lenis';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useApp } from '../context/AppContext';
import { AppShell } from '../components/layout/AppShell';
import { Navbar } from '../components/Navbar';
import { ScrollProgress } from '../components/ScrollProgress';
import { LogisticsJourney } from '../components/LogisticsJourney';
import { LoginPage as IntroLoginPage } from '../components/LoginPage';
import { RegisterPage } from '../pages/auth/RegisterPage';
import { ExporterDashboard } from '../pages/dashboard/ExporterDashboard';
import { ForwarderDashboard } from '../pages/dashboard/ForwarderDashboard';
import { TransporterDashboard } from '../pages/dashboard/TransporterDashboard';
import { CustomsDashboard } from '../pages/dashboard/CustomsDashboard';
import { LinerDashboard } from '../pages/dashboard/LinerDashboard';
import { WarehouseDashboard } from '../pages/warehouse/WarehouseDashboard';
import { WarehouseOperationsPage } from '../pages/warehouse/WarehouseOperationsPage';
import { AirlineDashboard } from '../pages/air/AirlineDashboard';
import { AirlineBookingsPage } from '../pages/air/AirlineBookingsPage';
import { GroundHandlerDashboard } from '../pages/air/GroundHandlerDashboard';
import { GroundHandlingOpsPage } from '../pages/air/GroundHandlingOpsPage';
import { DestinationConsigneeDashboard } from '../pages/air/DestinationConsigneeDashboard';
import { ServiceProviderDirectoryPage } from '../pages/directory/ServiceProviderDirectoryPage';
import { ServiceRequestsPage } from '../pages/marketplace/ServiceRequestsPage';
import { QuotationComparisonPage } from '../pages/marketplace/QuotationComparisonPage';
import { AllShipmentsPage } from '../pages/shipments/AllShipmentsPage';
import { CreateShipmentPage } from '../pages/shipments/CreateShipmentPage';
import { ShipmentWorkspacePage } from '../pages/shipments/ShipmentWorkspacePage';
import { AIPlanningPage } from '../pages/planning/AIPlanningPage';
import { PartnerManagementPage } from '../pages/forwarder/PartnerManagementPage';
import { MyAssignmentsPage } from '../pages/transporter/MyAssignmentsPage';
import { TransportUpdatesPage } from '../pages/transporter/TransportUpdatesPage';
import { ClearanceManagementPage } from '../pages/customs/ClearanceManagementPage';
import { BookingRequestsPage } from '../pages/shipping-line/BookingRequestsPage';
import { ContainerManagementPage } from '../pages/shipping-line/ContainerManagementPage';
import { VesselManagementPage } from '../pages/shipping-line/VesselManagementPage';
import { DocumentCentrePage } from '../pages/documents/DocumentCentrePage';
import { DocumentReviewPage } from '../pages/documents/DocumentReviewPage';
import { TasksPage } from '../pages/tasks/TasksPage';
import { CollaborationPage } from '../pages/collaboration/CollaborationPage';
import { MessagesPage } from '../pages/messages/MessagesPage';
import { TimelinePage } from '../pages/monitoring/TimelinePage';
import { AlertsCentrePage } from '../pages/monitoring/AlertsCentrePage';
import { AnalyticsDashboardPage } from '../pages/analytics/AnalyticsDashboardPage';
import { SettingsPage } from '../pages/settings/SettingsPage';
import { VehicleTrackingPage } from '../pages/tracking/VehicleTrackingPage';
import { AdminVerificationPage } from '../pages/admin/AdminVerificationPage';
import { StakeholderRole } from '../types';

gsap.registerPlugin(ScrollTrigger);

const ROLE_DASHBOARD_PATHS: Record<StakeholderRole, string> = {
  exporter: '/dashboard/exporter',
  freight_forwarder: '/dashboard/forwarder',
  transporter: '/dashboard/transporter',
  customs: '/dashboard/customs',
  shipping_liner: '/dashboard/liner',
  warehouse: '/dashboard/warehouse',
  airline: '/dashboard/airline',
  ground_handler: '/dashboard/ground-handler',
  destination_agent: '/dashboard/destination',
  importer: '/dashboard/destination',
  admin: '/admin/verification',
};

const IntroJourneyRoute: React.FC = () => {
  const { isAuthenticated, user } = useApp();
  const navigate = useNavigate();

  useEffect(() => {
    if (isAuthenticated) return;
    window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });

    const lenis = new Lenis({
      duration: 1.1,
      easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      smoothWheel: true,
    });

    lenis.on('scroll', ScrollTrigger.update);

    const tick = (time: number) => {
      lenis.raf(time * 1000);
    };

    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, [isAuthenticated]);

  const handleGoToLogin = useCallback(() => {
    navigate('/login');
  }, [navigate]);

  const handleReplay = useCallback(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  if (isAuthenticated) {
    return <Navigate to={ROLE_DASHBOARD_PATHS[user.role]} replace />;
  }

  return (
    <div className="min-h-screen bg-[#F5F4F0] text-[#050A14]">
      <Navbar
        mode="intro"
        onGoToLogin={handleGoToLogin}
        onReplayIntro={handleReplay}
      />
      <ScrollProgress />
      <main>
        <LogisticsJourney onShipComplete={handleGoToLogin} />
      </main>
    </div>
  );
};

const LoginRoute: React.FC = () => {
  const { isAuthenticated, user } = useApp();
  const navigate = useNavigate();

  if (isAuthenticated) {
    return <Navigate to={ROLE_DASHBOARD_PATHS[user.role]} replace />;
  }

  const handleLoginSuccess = (role: StakeholderRole) => {
    navigate(ROLE_DASHBOARD_PATHS[role], { replace: true });
  };

  return (
    <IntroLoginPage
      onLoginSuccess={handleLoginSuccess}
      onReplayIntro={() => navigate('/')}
    />
  );
};

const ProtectedShell: React.FC = () => {
  const { isAuthenticated } = useApp();
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return <AppShell />;
};

const RoleDashboardRedirect: React.FC = () => {
  const { user } = useApp();
  return <Navigate to={ROLE_DASHBOARD_PATHS[user.role]} replace />;
};

const RoleGuard: React.FC<{
  allowedRoles: StakeholderRole[];
  children: React.ReactNode;
}> = ({ allowedRoles, children }) => {
  const { user } = useApp();
  if (!allowedRoles.includes(user.role)) {
    return <Navigate to={ROLE_DASHBOARD_PATHS[user.role]} replace />;
  }
  return <>{children}</>;
};

export const AppRoutes: React.FC = () => {
  return (
    <Routes>
      {/* Opening Intro Journey -> Ship Arrival -> Partner Login */}
      <Route path="/" element={<IntroJourneyRoute />} />
      <Route path="/login" element={<LoginRoute />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* Protected Workspace Shell */}
      <Route element={<ProtectedShell />}>
        <Route path="/dashboard" element={<RoleDashboardRedirect />} />

        {/* 5 Role-Based Dashboards (strictly isolated) */}
        <Route
          path="/dashboard/exporter"
          element={
            <RoleGuard allowedRoles={['exporter']}>
              <ExporterDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/forwarder"
          element={
            <RoleGuard allowedRoles={['freight_forwarder']}>
              <ForwarderDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/transporter"
          element={
            <RoleGuard allowedRoles={['transporter']}>
              <TransporterDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/customs"
          element={
            <RoleGuard allowedRoles={['customs']}>
              <CustomsDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/liner"
          element={
            <RoleGuard allowedRoles={['shipping_liner']}>
              <LinerDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/warehouse"
          element={
            <RoleGuard allowedRoles={['warehouse']}>
              <WarehouseDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/warehouse/operations"
          element={
            <RoleGuard allowedRoles={['warehouse']}>
              <WarehouseOperationsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/airline"
          element={
            <RoleGuard allowedRoles={['airline']}>
              <AirlineDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/airline/bookings"
          element={
            <RoleGuard allowedRoles={['airline', 'freight_forwarder']}>
              <AirlineBookingsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/ground-handler"
          element={
            <RoleGuard allowedRoles={['ground_handler']}>
              <GroundHandlerDashboard />
            </RoleGuard>
          }
        />
        <Route
          path="/ground-handling/operations"
          element={
            <RoleGuard allowedRoles={['ground_handler', 'airline', 'destination_agent']}>
              <GroundHandlingOpsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/dashboard/destination"
          element={
            <RoleGuard allowedRoles={['destination_agent', 'importer']}>
              <DestinationConsigneeDashboard />
            </RoleGuard>
          }
        />

        {/* Multi-Provider Discovery, Requests & Quotation Comparison */}
        <Route path="/providers" element={<ServiceProviderDirectoryPage />} />
        <Route path="/directory" element={<ServiceProviderDirectoryPage />} />
        <Route path="/service-requests" element={<ServiceRequestsPage />} />
        <Route
          path="/quotations"
          element={
            <RoleGuard allowedRoles={['exporter', 'freight_forwarder']}>
              <QuotationComparisonPage />
            </RoleGuard>
          }
        />

        {/* Exporter & Forwarder Shipments */}
        <Route path="/shipments" element={<AllShipmentsPage />} />
        <Route
          path="/shipments/new"
          element={
            <RoleGuard allowedRoles={['exporter']}>
              <CreateShipmentPage />
            </RoleGuard>
          }
        />
        <Route path="/shipments/:id" element={<ShipmentWorkspacePage />} />

        {/* Forwarder Planning & Partners */}
        <Route
          path="/planning"
          element={
            <RoleGuard allowedRoles={['freight_forwarder']}>
              <AIPlanningPage />
            </RoleGuard>
          }
        />
        <Route
          path="/shipments/:id/planning"
          element={
            <RoleGuard allowedRoles={['freight_forwarder', 'exporter']}>
              <AIPlanningPage />
            </RoleGuard>
          }
        />
        <Route
          path="/partners"
          element={
            <RoleGuard allowedRoles={['freight_forwarder']}>
              <PartnerManagementPage />
            </RoleGuard>
          }
        />

        {/* Transporter Operations */}
        <Route
          path="/assignments"
          element={
            <RoleGuard allowedRoles={['transporter']}>
              <MyAssignmentsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/transport-updates"
          element={
            <RoleGuard allowedRoles={['transporter']}>
              <TransportUpdatesPage />
            </RoleGuard>
          }
        />

        {/* Customs Operations */}
        <Route
          path="/clearance"
          element={
            <RoleGuard allowedRoles={['customs']}>
              <ClearanceManagementPage />
            </RoleGuard>
          }
        />

        {/* Shipping Line Operations */}
        <Route
          path="/bookings"
          element={
            <RoleGuard allowedRoles={['shipping_liner']}>
              <BookingRequestsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/containers"
          element={
            <RoleGuard allowedRoles={['shipping_liner']}>
              <ContainerManagementPage />
            </RoleGuard>
          }
        />
        <Route
          path="/vessels"
          element={
            <RoleGuard allowedRoles={['shipping_liner']}>
              <VesselManagementPage />
            </RoleGuard>
          }
        />

        {/* Shared Operational Pages */}
        <Route path="/documents" element={<DocumentCentrePage />} />
        <Route path="/documents/:docId" element={<DocumentReviewPage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/messages" element={<MessagesPage />} />
        <Route path="/collaboration" element={<CollaborationPage />} />
        <Route path="/timeline" element={<TimelinePage />} />
        <Route path="/alerts" element={<AlertsCentrePage />} />
        <Route path="/analytics" element={<AnalyticsDashboardPage />} />
        <Route
          path="/admin/verification"
          element={
            <RoleGuard allowedRoles={['admin']}>
              <AdminVerificationPage />
            </RoleGuard>
          }
        />
        <Route path="/tracking/vehicle/:vehicleNumber" element={<VehicleTrackingPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};
