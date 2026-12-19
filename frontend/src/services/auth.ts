import { UserManager, WebStorageStateStore } from "oidc-client-ts";

const env = import.meta.env;
const issuer = env.VITE_COGNITO_ISSUER;
const client = env.VITE_COGNITO_CLIENT_ID;
const domain = env.VITE_COGNITO_DOMAIN?.replace(/\/$/, "");
const callback = location.origin + "/auth/callback";
let manager: UserManager;

function auth() {
  if (!issuer || !client || !domain || !env.VITE_API_BASE_URL)
    throw new Error("Missing API or Cognito settings. Check frontend/.env.local and restart Vite.");
  if (![issuer,domain,env.VITE_API_BASE_URL].every(url => new URL(url).protocol === "https:"))
    throw new Error("Use full HTTPS URLs for the API, issuer and Cognito domain.");
  return manager ??= new UserManager({
    authority: issuer, client_id: client, redirect_uri: callback,
    response_type: "code", scope: "openid", disablePKCE: false,
    automaticSilentRenew: false,
    userStore: new WebStorageStateStore({store: sessionStorage}),
    metadata: {
      issuer, authorization_endpoint: domain + "/oauth2/authorize",
      token_endpoint: domain + "/oauth2/token"
    }
  });
}

export async function session() {
  const service = auth();
  if (location.pathname === "/auth/callback") {
    try {
      const user = await service.signinRedirectCallback();
      const eventId = (user.state as {eventId?: string})?.eventId;
      return {subject:user.profile.sub, eventId};
    } finally {
      history.replaceState(null,"","/");
    }
  }
  const user = await service.getUser();
  return {subject: user && !user.expired ? user.profile.sub : "", eventId: undefined};
}

export async function signIn(eventId:string) {
  await auth().signinRedirect({state:{eventId}});
}

export async function signOut() {
  await auth().removeUser();
  location.replace(domain + "/logout?" + new URLSearchParams({client_id:client,logout_uri:location.origin + "/"}));
}

export async function token() {
  const user = await auth().getUser();
  if (!user?.access_token || user.expired) throw new Error("Session expired. Sign in again.");
  return user.access_token;
}
