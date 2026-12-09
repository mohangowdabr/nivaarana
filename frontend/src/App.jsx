import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import {
  API_BASE_URL,
  getHealth,
  setUseMock as setApiUseMock,
  subscribeApiMode,
  USE_MOCK,
} from "./api";
import { I18nProvider } from "./i18n";
import {
  clearAuth,
  getSavedAuth,
  getSavedFontScale,
  getSavedPatientProfile,
  saveAuth,
  saveFontScale,
  savePatientProfile,
} from "./storage";
import Navbar from "./components/Navbar";
import Disclaimer from "./components/Disclaimer";
import SosFloatingButton from "./components/SosFloatingButton";
import FunnyChatbot from "./components/FunnyChatbot";
import CustomCursor from "./components/CustomCursor";
import RouteTransition from "./components/RouteTransition";
import Login from "./pages/Login";
import Setup from "./pages/Setup";
import Upload from "./pages/Upload";
import Today from "./pages/Today";
import Dashboard from "./pages/Dashboard";
import Refills from "./pages/Refills";

const FONT_PX = {
  normal: "18px",
  large: "20px",
  xl: "22px",
};

function AppShell() {
  const [auth, setAuth] = useState(() => getSavedAuth());
  const [patientProfile, setPatientProfile] = useState(() =>
    getSavedPatientProfile()
  );
  const [useMock, setUseMockState] = useState(USE_MOCK);
  const [modeNotice, setModeNotice] = useState("");
  const [fontScale, setFontScale] = useState(() => getSavedFontScale());

  useEffect(() => {
    document.documentElement.style.fontSize = FONT_PX[fontScale] || "18px";
    saveFontScale(fontScale);
  }, [fontScale]);

  useEffect(() => {
    const unsubscribe = subscribeApiMode((nextMock) => {
      setUseMockState(nextMock);
    });
    getHealth();
    return unsubscribe;
  }, []);

  function handleAuthSuccess(authData) {
    setAuth(authData);
    saveAuth(authData);
  }

  function handleLogout() {
    setAuth(null);
    clearAuth();
  }

  function handlePatientSet(profileOrId, maybeName = "") {
    const nextProfile =
      profileOrId && typeof profileOrId === "object"
        ? profileOrId
        : profileOrId
        ? {
            patient_id: Number(profileOrId),
            name: maybeName,
            phone: "",
            language: "hi",
            keypad_only: true,
          }
        : null;

    setPatientProfile(nextProfile);
    savePatientProfile(nextProfile);
  }

  function handleCycleFontScale() {
    setFontScale((prev) =>
      prev === "normal" ? "large" : prev === "large" ? "xl" : "normal"
    );
  }

  async function handleToggleMock() {
    setModeNotice("");
    if (useMock) {
      const health = await getHealth();
      if (!health.reachable) {
        setApiUseMock(true);
        setModeNotice(
          `Backend unreachable at ${API_BASE_URL} — staying in Mock Mode.`
        );
      }
    } else {
      setApiUseMock(true);
    }
  }

  if (!auth?.token) {
    return (
      <>
        <CustomCursor />
        <Login onAuthSuccess={handleAuthSuccess} />
      </>
    );
  }

  const patientId = patientProfile?.patient_id || null;

  return (
    <BrowserRouter>
      <CustomCursor />
      <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
        <Navbar
          patientProfile={patientProfile}
          useMock={useMock}
          onToggleMock={handleToggleMock}
          fontScale={fontScale}
          onCycleFontScale={handleCycleFontScale}
          authUser={auth.user}
          onLogout={handleLogout}
        />

        {useMock && (
          <div className="bg-amber-100 border-b border-amber-300 text-amber-950 text-sm text-center py-1.5 px-4 font-semibold">
            {modeNotice ||
              "Running on built-in mock data (backend unreachable or mock mode active)."}
          </div>
        )}

        <main className="flex-1 w-full max-w-5xl mx-auto px-4 pt-6 pb-28 sm:pb-20">
          <RouteTransition>
            <Routes>
              <Route path="/" element={<Navigate to="/today" replace />} />
              <Route path="/login" element={<Navigate to="/today" replace />} />
              <Route
                path="/setup"
                element={
                  <Setup
                    patientProfile={patientProfile}
                    onPatientSet={handlePatientSet}
                  />
                }
              />
              <Route
                path="/upload"
                element={
                  <Upload
                    patientId={patientId}
                    onPatientSet={handlePatientSet}
                  />
                }
              />
              <Route
                path="/today"
                element={
                  <Today
                    patientProfile={patientProfile}
                    onPatientSet={handlePatientSet}
                  />
                }
              />
              <Route
                path="/dashboard"
                element={
                  <Dashboard
                    patientProfile={patientProfile}
                    useMock={useMock}
                    onPatientSet={handlePatientSet}
                  />
                }
              />
              <Route
                path="/refills"
                element={
                  <Refills
                    patientProfile={patientProfile}
                    onPatientSet={handlePatientSet}
                  />
                }
              />
              <Route path="/savings" element={<Navigate to="/refills" replace />} />
            </Routes>
          </RouteTransition>
        </main>
        <div className="pb-16 sm:pb-0">
          <Disclaimer />
        </div>
        <SosFloatingButton patientProfile={patientProfile} />
        <FunnyChatbot patientProfile={patientProfile} />
      </div>
    </BrowserRouter>
  );
}

export default function App() {
  return (
    <I18nProvider>
      <AppShell />
    </I18nProvider>
  );
}
