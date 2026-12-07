import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Spinner } from "./components/ui";
import Account from "./pages/Account";
import AdminAnalytics from "./pages/admin/Analytics";
import AdminCandidates from "./pages/admin/Candidates";
import AdminEditItem from "./pages/admin/EditItem";
import AdminEmails from "./pages/admin/Emails";
import Brief from "./pages/Brief";
import AdminFind from "./pages/admin/FindItems";
import AdminLayout from "./pages/admin/Layout";
import AdminOverview from "./pages/admin/Overview";
import AdminPeople from "./pages/admin/People";
import AdminRequests from "./pages/admin/Requests";
import AdminReview from "./pages/admin/Review";
import AdminRuns from "./pages/admin/Runs";
import AdminSources from "./pages/admin/Sources";
import Ask from "./pages/Ask";
import Briefing from "./pages/Briefing";
import Calendar from "./pages/Calendar";
import Events from "./pages/Events";
import Item from "./pages/Item";
import Join from "./pages/Join";
import Landing from "./pages/Landing";
import Library from "./pages/Library";
import Marketing from "./pages/Marketing";
import Notifications from "./pages/Notifications";
import Policy from "./pages/Policy";
import Reports from "./pages/Reports";
import Saved from "./pages/Saved";
import SignIn from "./pages/SignIn";
import { Legal, NotFound } from "./pages/Simple";
import { useSession } from "./session";

function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useSession();
  const loc = useLocation();
  if (loading) return <Spinner />;
  if (!me) return <Navigate to="/sign-in" replace state={{ from: loc.pathname + loc.search }} />;
  return <>{children}</>;
}

export default function App() {
  const { loading } = useSession();
  return (
    <Shell>
      {loading ? (
        <Spinner />
      ) : (
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/join" element={<Join />} />
          <Route path="/briefing" element={<RequireAuth><Briefing /></RequireAuth>} />
          <Route path="/item/:id" element={<RequireAuth><Item /></RequireAuth>} />
          <Route path="/policy" element={<RequireAuth><Policy /></RequireAuth>} />
          <Route path="/calendar" element={<RequireAuth><Calendar /></RequireAuth>} />
          <Route path="/library" element={<RequireAuth><Library mode="library" /></RequireAuth>} />
          <Route path="/search" element={<RequireAuth><Library mode="search" /></RequireAuth>} />
          <Route path="/marketing" element={<RequireAuth><Marketing /></RequireAuth>} />
          <Route path="/events" element={<RequireAuth><Events /></RequireAuth>} />
          <Route path="/ask" element={<RequireAuth><Ask /></RequireAuth>} />
          <Route path="/brief" element={<RequireAuth><Brief /></RequireAuth>} />
          <Route path="/reports" element={<RequireAuth><Reports /></RequireAuth>} />
          <Route path="/saved" element={<RequireAuth><Saved /></RequireAuth>} />
          <Route path="/notifications" element={<RequireAuth><Notifications /></RequireAuth>} />
          <Route path="/account" element={<RequireAuth><Account /></RequireAuth>} />
          <Route path="/admin" element={<RequireAuth><AdminLayout /></RequireAuth>}>
            <Route index element={<AdminOverview />} />
            <Route path="review" element={<AdminReview />} />
            <Route path="library" element={<AdminFind />} />
            <Route path="item/:id" element={<AdminEditItem />} />
            <Route path="sources" element={<AdminSources />} />
            <Route path="candidates" element={<AdminCandidates />} />
            <Route path="people" element={<AdminPeople />} />
            <Route path="requests" element={<AdminRequests />} />
            <Route path="analytics" element={<AdminAnalytics />} />
            <Route path="runs" element={<AdminRuns />} />
            <Route path="emails" element={<AdminEmails />} />
          </Route>
          <Route path="/privacy" element={<Legal page="privacy" />} />
          <Route path="/terms" element={<Legal page="terms" />} />
          <Route path="/accessibility" element={<Legal page="accessibility" />} />
          <Route path="/hipaa" element={<Legal page="hipaa" />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      )}
    </Shell>
  );
}
