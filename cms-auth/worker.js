/**
 * GitHub OAuth proxy for the Decap CMS editor.
 *
 * GitHub Pages cannot hold the OAuth client secret. This worker exchanges
 * the one-time code for a token and hands that token to the editor window.
 * Deploy steps are in README.md. Do not put the client secret in this file,
 * and do not attach herconviction.com to this worker.
 */

const ALLOWED_SCOPES = new Set(["repo", "public_repo"]);

export default {
  async fetch(request, env) {
    if (request.method !== "GET") {
      return text("Method not allowed", 405);
    }

    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (path === "/") {
      return text("Her Conviction editor login is running.", 200);
    }
    if (path === "/auth") {
      return startLogin(url, env);
    }
    if (path === "/callback") {
      return finishLogin(url, request, env);
    }
    return text("Not found", 404);
  },
};

function startLogin(url, env) {
  if (!env.GITHUB_CLIENT_ID || !env.GITHUB_CLIENT_SECRET) {
    return text("The login proxy is missing its GitHub OAuth secrets. See README.md.", 500);
  }

  const requested = url.searchParams.get("scope") || "public_repo";
  const scope = ALLOWED_SCOPES.has(requested) ? requested : "public_repo";
  const state = crypto.randomUUID();
  const authorize = new URL("https://github.com/login/oauth/authorize");
  authorize.searchParams.set("client_id", env.GITHUB_CLIENT_ID);
  authorize.searchParams.set("redirect_uri", `${url.origin}/callback`);
  authorize.searchParams.set("scope", scope);
  authorize.searchParams.set("state", state);

  return new Response(null, {
    status: 302,
    headers: {
      location: authorize.toString(),
      "set-cookie": `oauth_state=${state}; HttpOnly; Secure; Path=/; Max-Age=600; SameSite=Lax`,
      "cache-control": "no-store",
    },
  });
}

async function finishLogin(url, request, env) {
  const denied = url.searchParams.get("error");
  if (denied) {
    return popup(errorScript("GitHub did not complete login."));
  }

  const state = url.searchParams.get("state") || "";
  const cookie = readCookie(request.headers.get("cookie") || "", "oauth_state");
  if (!state || !cookie || !safeEqual(state, cookie)) {
    return text("Login could not be checked. Allow cookies for this login window and try again.", 400);
  }

  const code = url.searchParams.get("code");
  if (!code) {
    return popup(errorScript("GitHub did not return a login code."));
  }

  const tokenResponse = await fetch("https://github.com/login/oauth/access_token", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      accept: "application/json",
    },
    body: JSON.stringify({
      client_id: env.GITHUB_CLIENT_ID,
      client_secret: env.GITHUB_CLIENT_SECRET,
      code,
      redirect_uri: `${url.origin}/callback`,
    }),
  });
  const data = await tokenResponse.json();
  if (!data.access_token) {
    return popup(errorScript("GitHub did not return a token."));
  }

  const success = `authorization:github:success:${JSON.stringify({
    token: data.access_token,
    provider: "github",
  })}`;
  const script = `
    var successMsg = ${jsString(success)};
    if (!window.opener) {
      document.body.textContent = "Open this window from the editor login button.";
    } else {
      var receive = function (event) {
        window.opener.postMessage(successMsg, event.origin);
        window.removeEventListener("message", receive, false);
      };
      window.addEventListener("message", receive, false);
      window.opener.postMessage("authorizing:github", "*");
    }
  `;
  return popup(script);
}

function errorScript(message) {
  const payload = `authorization:github:error:${JSON.stringify({ message })}`;
  return `
    var errorMsg = ${jsString(payload)};
    if (window.opener) {
      window.opener.postMessage("authorizing:github", "*");
      window.opener.postMessage(errorMsg, "*");
    }
    document.body.textContent = ${jsString(message)};
  `;
}

function popup(script) {
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Signing in</title>
</head>
<body>
  <p>Finishing sign-in.</p>
  <script>${script}</script>
</body>
</html>`;
  return new Response(html, {
    status: 200,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    },
  });
}

function text(message, status) {
  return new Response(message, {
    status,
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function readCookie(header, name) {
  for (const part of header.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) {
      return rest.join("=");
    }
  }
  return "";
}

function safeEqual(left, right) {
  if (left.length !== right.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < left.length; i += 1) {
    diff |= left.charCodeAt(i) ^ right.charCodeAt(i);
  }
  return diff === 0;
}

function jsString(value) {
  return JSON.stringify(value).replace(/</g, "\\u003c");
}
