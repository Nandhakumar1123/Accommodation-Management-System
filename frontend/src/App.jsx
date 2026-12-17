import React from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './contexts/AuthContext.jsx'
import AppLayout from './layouts/AppLayout.jsx'
import ProtectedRoute from './components/ProtectedRoute.jsx'
import { dashboardPathForRole, USER_ROLES } from './auth/roles.js'
import DashboardPage from './pages/DashboardPage.jsx'
import HomePage from './pages/HomePage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import PropertiesPage from './pages/PropertiesPage.jsx'
import PropertyHierarchyPage from './pages/PropertyHierarchyPage.jsx'
import { ResidentsPage, ResidentFormPage, ResidentDetailsPage } from './pages/ResidentsPage.jsx'
import { AllocationsPage, AvailableBedsPage, NewAllocationPage, ResidentAllocationHistoryPage, CheckoutPage, TransferPage } from './pages/AllocationsPage.jsx'
import { MaintenancePage, MaintenanceCreatePage, MaintenanceDetailsPage } from './pages/MaintenancePage.jsx'
import { BillingResidentsPage, RentConfigurationPage } from './pages/BillingPages.jsx'
import { BillingDashboardPage, ChargesManagementPage, AdditionalChargePage, ChargeDetailsPage, PaymentManagementPage, ResidentBillingPage, StaffResidentStatementPage } from './pages/BillingAdvancedPages.jsx'
import SmartBedRecommendationsPage from './pages/SmartBedRecommendationsPage.jsx'
import NaturalLanguageSearchPage from './pages/NaturalLanguageSearchPage.jsx'
import AiOperationsPage from './pages/AiOperationsPage.jsx'
import OccupancyForecastingPage from './pages/OccupancyForecastingPage.jsx'
import ReportsAnalyticsPage from './pages/ReportsAnalyticsPage.jsx'
import AuditLogsPage from './pages/AuditLogsPage.jsx'
import RoomMaintenanceOverviewPage from './pages/RoomMaintenanceOverviewPage.jsx'
import NewEmployeeOnboardingPage from './pages/NewEmployeeOnboardingPage.jsx'
import UserManagementPage from './pages/UserManagementPage.jsx'
import { useAuth } from './hooks/useAuth.js'

function DashboardRedirect() {
  const { user } = useAuth()
  return <Navigate to={dashboardPathForRole(user.role)} replace />
}

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<HomePage />} />
            <Route path="login" element={<LoginPage />} />
            <Route path="register" element={<RegisterPage />} />
            <Route element={<ProtectedRoute />}>
              <Route path="dashboard" element={<DashboardRedirect />} />
              <Route path="properties" element={<PropertiesPage />} />
              <Route path="properties/hierarchy" element={<PropertyHierarchyPage />} />
              <Route path="residents" element={<ResidentsPage />} />
              <Route path="residents/:residentId" element={<ResidentDetailsPage />} />
              <Route path="allocations" element={<AllocationsPage />} />
              <Route path="allocations/resident/:residentId" element={<ResidentAllocationHistoryPage />} />
              <Route path="maintenance" element={<MaintenancePage />} />
              <Route path="maintenance/my-requests" element={<MaintenancePage mine />} />
              <Route path="maintenance/new" element={<MaintenanceCreatePage />} />
              <Route path="maintenance/:requestId" element={<MaintenanceDetailsPage />} />
              <Route path="billing/my" element={<ResidentBillingPage />} />
              <Route path="ai-operations" element={<AiOperationsPage />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.ADMIN, USER_ROLES.MANAGER]} />}>
              <Route path="recommendations/beds" element={<SmartBedRecommendationsPage />} />
              <Route path="search" element={<NaturalLanguageSearchPage />} />
              <Route path="billing" element={<BillingDashboardPage />} />
              <Route path="billing/charges/:chargeId" element={<ChargeDetailsPage />} />
              <Route path="billing/residents/:residentId" element={<StaffResidentStatementPage />} />
              <Route path="occupancy" element={<OccupancyForecastingPage />} />
              <Route path="reports" element={<ReportsAnalyticsPage />} />
              <Route path="audit-logs" element={<AuditLogsPage />} />
              <Route path="maintenance/rooms" element={<RoomMaintenanceOverviewPage />} />
              <Route path="onboarding/recommend-bed" element={<NewEmployeeOnboardingPage />} />
              <Route path="billing/residents" element={<BillingResidentsPage />} />
              <Route path="billing/charges" element={<ChargesManagementPage />} />
              <Route path="residents/new" element={<ResidentFormPage />} />
              <Route path="residents/:residentId/edit" element={<ResidentFormPage />} />
              <Route path="allocations/new" element={<NewAllocationPage />} />
              <Route path="allocations/available-beds" element={<AvailableBedsPage />} />
              <Route path="allocations/:allocationId/checkout" element={<CheckoutPage />} />
              <Route path="allocations/:allocationId/transfer" element={<TransferPage />} />
              <Route path="billing/charges/new" element={<AdditionalChargePage />} />
              <Route path="billing/payments/new" element={<PaymentManagementPage />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.ADMIN]} />}>
              <Route path="admin/users" element={<UserManagementPage />} />
              <Route path="billing/rent-configurations" element={<RentConfigurationPage />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.ADMIN]} />}>
              <Route path="admin" element={<DashboardPage title="Admin dashboard" />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.MANAGER]} />}>
              <Route path="manager" element={<DashboardPage title="Accommodation Manager dashboard" />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.RESIDENT]} />}>
              <Route path="resident" element={<DashboardPage title="Resident dashboard" />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}

export default App
