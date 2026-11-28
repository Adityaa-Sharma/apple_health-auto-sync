// Hosted step queue for Apple Health. One pending total per phone.
//
//   POST /phones/<name>/steps            Authorization: Bearer <admin token>. Body: a whole number.
//   GET  /phones/<name>/<token>/pending  that phone's pending total.
//   POST /phones/<name>/<token>/done     clears what the last GET handed out.
//
// A phone's token is HMAC-SHA256(admin token, "phone:<name>"), so there is no
// list of phones to store. cloud.py derives the same value.
import { DurableObject } from "cloudflare:workers";

const MAX_STEPS = 100_000; // per push; catches typos
const NAME = /^[a-z0-9-]{1,32}$/;
const encoder = new TextEncoder();

// One per phone name. Cloudflare runs a single copy of each and these methods
// never wait on anything, so a read-then-write cannot interleave with another call.
export class Phone extends DurableObject {
  get(key) {
    return this.ctx.storage.kv.get(key) ?? 0;
  }

  add(steps) {
    const pending = this.get("pending") + steps;
    this.ctx.storage.kv.put("pending", pending);
    return pending;
  }

  offer() {
    const pending = this.get("pending");
    this.ctx.storage.kv.put("offered", pending);
    return pending;
  }

  // Subtract only what was handed out, so steps pushed mid-sync survive.
  done() {
    const left = Math.max(0, this.get("pending") - this.get("offered"));
    this.ctx.storage.kv.put("pending", left);
    this.ctx.storage.kv.put("offered", 0);
    return left;
  }
}

function reply(status, body = "") {
  return new Response(body, { status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
}

// Compares in constant time so the reply's timing doesn't reveal how much of a guess was right.
function same(a, b) {
  const x = encoder.encode(a);
  const y = encoder.encode(b);
  return x.byteLength === y.byteLength && crypto.subtle.timingSafeEqual(x, y);
}

async function phoneToken(admin, name) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(admin), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, encoder.encode(`phone:${name}`)));
  return btoa(String.fromCharCode(...mac)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

export default {
  async fetch(request, env) {
    // Without the secret, an empty token would pass every check below.
    if (!env.ADMIN_TOKEN) return reply(500, "ADMIN_TOKEN is not set");

    // Tokens must not travel unencrypted. Only this machine is excused, for local testing.
    const url = new URL(request.url);
    if (url.protocol !== "https:" && url.hostname !== "127.0.0.1") return reply(400, "use https");

    const parts = url.pathname.split("/").slice(1);
    const [root, name] = parts;
    if (root !== "phones" || !NAME.test(name ?? "")) return reply(404);
    const phone = () => env.PHONE.get(env.PHONE.idFromName(name));

    if (parts.length === 3 && parts[2] === "steps" && request.method === "POST") {
      if (!same(request.headers.get("Authorization") ?? "", `Bearer ${env.ADMIN_TOKEN}`)) {
        return reply(401, "admin token required");
      }
      const body = (await request.text()).trim();
      const steps = /^\d{1,6}$/.test(body) ? Number(body) : 0;
      if (steps < 1 || steps > MAX_STEPS) return reply(400, `send a whole number from 1 to ${MAX_STEPS}`);
      return reply(200, String(await phone().add(steps)));
    }

    if (parts.length === 4) {
      const action = `${request.method} ${parts[3]}`;
      if (action !== "GET pending" && action !== "POST done") return reply(404);
      if (!same(parts[2], await phoneToken(env.ADMIN_TOKEN, name))) return reply(401, "wrong phone token");
      return reply(200, String(action === "GET pending" ? await phone().offer() : await phone().done()));
    }

    return reply(404);
  },
};
