import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router";

import { AdminCallback, AdminPage } from "./admin/AdminPage";
import { ChatPage } from "./chat/ChatPage";
import { glassButton } from "./design/Glass";
import { Mark } from "./design/icons";
import "./index.css";

function Home() {
  return (
    <div className="grid min-h-dvh place-items-center bg-canvas text-ink">
      <main className="rise w-full max-w-md px-6">
        <span className="mb-6 grid size-11 place-items-center rounded-[13px] bg-ink">
          <Mark inverted size={22} />
        </span>
        <h1 className="display text-[32px] leading-tight font-semibold">
          Founding Harness
          <span className="block text-ink-4">One runtime, many Agents.</span>
        </h1>
        <p className="mt-4 text-ink-2">
          Each Agent has a public chat page at <code className="font-mono text-[13px]">/chat/&lt;org&gt;/&lt;agent&gt;</code>.
        </p>
        <div className="mt-7 flex flex-wrap gap-2">
          <Link className={`${glassButton} glass-ink`} to="/chat/fluxgate/sdr">
            Open the Fluxgate assistant
          </Link>
          <Link className={glassButton} to="/admin">
            Admin sign-in
          </Link>
        </div>
      </main>
    </div>
  );
}

function NotFound() {
  return <main className="grid min-h-dvh place-items-center bg-canvas text-ink-2">Page not found.</main>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/chat/:org/:agent" element={<ChatPage />} />
        <Route path="/admin/*" element={<AdminPage />} />
        <Route path="/admin/callback" element={<AdminCallback />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
