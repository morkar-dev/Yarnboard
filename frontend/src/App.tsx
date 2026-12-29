import { lazy, Suspense } from "react";
import { Container, Spinner } from "react-bootstrap";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Footer from "./components/Footer";
import NavBar from "./components/NavBar";
import ProtectedRoute from "./components/ProtectedRoute";
import UpdateBanner from "./components/UpdateBanner";
import HomePage from "./pages/HomePage";

// Every page but the landing page is its own chunk, so a first visit only
// downloads what the home page needs (the speed audit's "unused JavaScript").
const AccountPage = lazy(() => import("./pages/AccountPage"));
const AdminNewsletterPage = lazy(() => import("./pages/AdminNewsletterPage"));
const AdminStatusPage = lazy(() => import("./pages/AdminStatusPage"));
const EditPatternPage = lazy(() => import("./pages/EditPatternPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const NotificationSettingsPage = lazy(
  () => import("./pages/NotificationSettingsPage"),
);
const PatternsPage = lazy(() => import("./pages/PatternsPage"));
const PatternDetailPage = lazy(() => import("./pages/PatternDetailPage"));
const PrivacyPage = lazy(() => import("./pages/PrivacyPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const ReviewPatternPage = lazy(() => import("./pages/ReviewPatternPage"));
const StitchFiddlePage = lazy(() => import("./pages/StitchFiddlePage"));
const SubmitPatternPage = lazy(() => import("./pages/SubmitPatternPage"));
const TermsPage = lazy(() => import("./pages/TermsPage"));
const UnsubscribePage = lazy(() => import("./pages/UnsubscribePage"));
const UpdatesPage = lazy(() => import("./pages/UpdatesPage"));
const VerifyEmailPage = lazy(() => import("./pages/VerifyEmailPage"));

/** The old list pages (Community, My Uploads, My Saved, Shared with Me)
 * are now filters on the one Patterns page; their URLs -- bookmarks,
 * emails, links already shared -- land there, keeping any search. */
function ToPatterns({ show }: { show?: string }) {
  const params = new URLSearchParams(useLocation().search);
  if (show) params.set("show", show);
  const search = params.toString();
  return <Navigate to={`/patterns${search ? `?${search}` : ""}`} replace />;
}

export default function App() {
  return (
    <>
      <NavBar />
      <UpdateBanner />
      <Container as="main" className="py-4">
        <Suspense
          fallback={
            <div className="d-flex justify-content-center py-5">
              <Spinner animation="border" variant="primary" />
            </div>
          }
        >
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/verify-email" element={<VerifyEmailPage />} />
            <Route path="/patterns" element={<PatternsPage />} />
            <Route path="/community" element={<ToPatterns />} />
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="/pattern/:id" element={<PatternDetailPage />} />
            <Route
              path="/pattern/:id/edit"
              element={
                <ProtectedRoute>
                  <EditPatternPage />
                </ProtectedRoute>
              }
            />
            <Route path="/submit" element={<SubmitPatternPage />} />
            <Route
              path="/submit/review"
              element={
                <ProtectedRoute>
                  <ReviewPatternPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/mine"
              element={
                <ProtectedRoute>
                  <ToPatterns show="mine" />
                </ProtectedRoute>
              }
            />
            <Route
              path="/saved"
              element={
                <ProtectedRoute>
                  <ToPatterns show="saved" />
                </ProtectedRoute>
              }
            />
            <Route
              path="/shared-with-me"
              element={
                <ProtectedRoute>
                  <ToPatterns show="shared" />
                </ProtectedRoute>
              }
            />
            <Route
              path="/stitch-fiddle"
              element={
                <ProtectedRoute>
                  <StitchFiddlePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/settings/notifications"
              element={
                <ProtectedRoute>
                  <NotificationSettingsPage />
                </ProtectedRoute>
              }
            />
            {/* Not in ProtectedRoute: see AccountPage. */}
            <Route path="/settings/account" element={<AccountPage />} />
            <Route
              path="/admin/newsletter"
              element={
                <ProtectedRoute>
                  <AdminNewsletterPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/status"
              element={
                <ProtectedRoute>
                  <AdminStatusPage />
                </ProtectedRoute>
              }
            />
            <Route path="/unsubscribe" element={<UnsubscribePage />} />
            <Route path="/updates" element={<UpdatesPage />} />
          </Routes>
        </Suspense>
      </Container>
      <Footer />
    </>
  );
}
