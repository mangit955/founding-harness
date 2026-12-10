import { type User, UserManager, WebStorageStateStore } from "oidc-client-ts";

import { request } from "../api/http";

type AuthConfig = { issuer: string; client_id: string };

let manager: Promise<UserManager> | null = null;
let callback: Promise<User> | null = null;

export function userManager(): Promise<UserManager> {
  manager ??= request<AuthConfig>("GET", "/public/auth-config").then(
    (config) =>
      new UserManager({
        authority: config.issuer,
        client_id: config.client_id,
        redirect_uri: `${window.location.origin}/admin/callback`,
        post_logout_redirect_uri: `${window.location.origin}/admin`,
        scope: "openid profile",
        automaticSilentRenew: true,
        userStore: new WebStorageStateStore({ store: window.sessionStorage }),
      }),
  );
  return manager;
}

export async function signedInUser(): Promise<User | null> {
  const user = await (await userManager()).getUser();
  return user && !user.expired ? user : null;
}

export async function signIn(): Promise<void> {
  await (await userManager()).signinRedirect();
}

export async function signOut(): Promise<void> {
  await (await userManager()).signoutRedirect();
}

export function completeSignIn(): Promise<User> {
  callback ??= userManager().then((m) => m.signinRedirectCallback());
  return callback;
}
