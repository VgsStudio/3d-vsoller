/** Passkey (Face ID) approvals. The Raspberry checks them, see scripts/approval.py: keep `challenge` the same in both. */
export interface Job {
  id: string;
  status: string;
  title: string;
  description?: string;
  material?: string;
  color?: string;
  filamentGrams?: number;
  estimatedSeconds?: number;
  error?: string;
  gcodeMd5: string;
  bedKey?: string;
  bedPhotoUrl?: string;
  photoAt?: number;
  nonce?: string;
}

const base64 = (buf: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const hex = (buf: ArrayBuffer) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
export const sha256 = async (data: BufferSource) => hex(await crypto.subtle.digest("SHA-256", data));

const url = (id: string, token: string) =>
  `${import.meta.env.VITE_API_BASE}/approvals/${encodeURIComponent(id)}?t=${encodeURIComponent(token)}`;

async function read(res: Response): Promise<Job> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(res.status === 404 ? "Este link não vale mais." : `O pedido foi recusado: ${body.error ?? res.status}`);
  return body as Job;
}

export const fetchJob = async (id: string, token: string) => read(await fetch(url(id, token), { cache: "no-store" }));

/** Signs exactly this action, file and photo, once: the nonce came from the Raspberry with this photo. */
export async function approve(job: Job, token: string, photoSha: string, action: string): Promise<Job> {
  const text = ["v1", action, job.id, job.gcodeMd5, photoSha, job.nonce].join("|");
  const challenge = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  const cred = (await navigator.credentials.get({
    publicKey: { challenge, rpId: location.hostname, userVerification: "required" },
  })) as PublicKeyCredential;
  const r = cred.response as AuthenticatorAssertionResponse;
  return read(
    await fetch(url(job.id, token), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        bedKey: job.bedKey,
        authenticatorData: base64(r.authenticatorData),
        clientDataJSON: base64(r.clientDataJSON),
        signature: base64(r.signature),
      }),
    }),
  );
}

/** Creates the passkey and returns its public key, which is no secret. */
export async function enroll(): Promise<{ key: string; code: string }> {
  const cred = (await navigator.credentials.create({
    publicKey: {
      challenge: crypto.getRandomValues(new Uint8Array(32)),
      rp: { id: location.hostname, name: "Vitor Soller 3D" },
      user: { id: crypto.getRandomValues(new Uint8Array(16)), name: "ok da impressora", displayName: "Ok da impressora" },
      pubKeyCredParams: [{ type: "public-key", alg: -7 }],
      authenticatorSelection: { residentKey: "required", userVerification: "required" },
    },
  })) as PublicKeyCredential;
  const key = (cred.response as AuthenticatorAttestationResponse).getPublicKey();
  if (!key) throw new Error("Este navegador não mostrou a chave pública.");
  return { key: base64(key), code: (await sha256(key)).slice(0, 8) };
}
