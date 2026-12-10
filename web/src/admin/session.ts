import { createContext, useContext } from "react";

import type { Me } from "../api/org";

export type AdminSession = { token: string; me: Me };

export const AdminSessionContext = createContext<AdminSession | null>(null);

export function useAdminSession(): AdminSession {
  const session = useContext(AdminSessionContext);
  if (!session) throw new Error("useAdminSession is used outside the admin shell");
  return session;
}
