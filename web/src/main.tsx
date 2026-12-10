import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router";

import { AdminCallback, AdminPage } from "./admin/AdminPage";
import { ChatPage } from "./chat/ChatPage";
import "./index.css";

function Home() {
  return (
    <main className="mx-auto max-w-xl px-4 py-16 text-slate-700">
      <h1 className="text-xl font-semibold text-slate-900">Founding Harness</h1>
      <p className="mt-2">
        Each Agent has a public chat page at <code>/chat/&lt;org&gt;/&lt;agent&gt;</code>.
      </p>
      <Link className="mt-4 inline-block text-indigo-600 underline" to="/chat/fluxgate/sdr">
        Open the Fluxgate demo assistant
      </Link>
      <Link className="mt-2 block text-indigo-600 underline" to="/admin">
        Admin sign-in
      </Link>
    </main>
  );
}

function NotFound() {
  return <main className="px-4 py-16 text-center text-slate-600">Page not found.</main>;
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
