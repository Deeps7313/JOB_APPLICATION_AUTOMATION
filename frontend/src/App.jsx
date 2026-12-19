import { Route, Routes } from 'react-router-dom'

import MainLayout from './layouts/MainLayout.jsx'
import ApplicationReviewPage from './pages/ApplicationReviewPage.jsx'
import ApplicationTrackerPage from './pages/ApplicationTrackerPage.jsx'
import ApprovalCenterPage from './pages/ApprovalCenterPage.jsx'
import DashboardPage from './pages/DashboardPage.jsx'
import JobDetailsPage from './pages/JobDetailsPage.jsx'
import JobDiscoveryPage from './pages/JobDiscoveryPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import MatchExplanationPage from './pages/MatchExplanationPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'
import ProfilePage from './pages/ProfilePage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import ResumeManagerPage from './pages/ResumeManagerPage.jsx'
import SettingsPage from './pages/SettingsPage.jsx'

// Auth pages sit outside MainLayout: they are the only screens shown to an
// unauthenticated visitor. Every other route assumes a server-side session,
// which the backend enforces. Hiding a route is convenience, never security.
export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route element={<MainLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/resumes" element={<ResumeManagerPage />} />
        <Route path="/jobs" element={<JobDiscoveryPage />} />
        <Route path="/jobs/:jobId" element={<JobDetailsPage />} />
        <Route path="/matches" element={<MatchExplanationPage />} />
        <Route path="/matches/:matchId" element={<MatchExplanationPage />} />
        <Route path="/applications" element={<ApplicationReviewPage />} />
        <Route path="/applications/:applicationId" element={<ApplicationReviewPage />} />
        <Route path="/approvals" element={<ApprovalCenterPage />} />
        <Route path="/tracker" element={<ApplicationTrackerPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
