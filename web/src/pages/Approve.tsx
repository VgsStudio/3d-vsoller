import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { approve, enroll, fetchJob, sha256, type Job } from "../utils/approval";
import { formatDuration, formatGrams } from "../utils/format";

const STATUS: Record<string, string> = {
  uploading: "Recebendo o arquivo.",
  ready: "O Raspberry está tirando a foto da mesa.",
  heat_requested: "Ok recebido. O Raspberry vai aquecer o bico.",
  heating: "O bico sobe, vai para o meio da mesa e aquece. Leva de 3 a 5 minutos. Não ponha a mão ainda.",
  confirmed: "Ok recebido. O Raspberry está conferindo.",
  starting: "Começando a impressão.",
  started: "Imprimindo.",
  cancelled: "Pedido cancelado.",
};

const message = (e: unknown) =>
  e instanceof DOMException ? "O ok não foi assinado. Nada foi enviado." : e instanceof Error ? e.message : String(e);

export function Approve() {
  const { id = "" } = useParams();
  const token = useSearchParams()[0].get("t") ?? "";
  const [job, setJob] = useState<Job>();
  const [photo, setPhoto] = useState<{ key: string; src: string; sha: string }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState<string[]>([]);
  const [bedY, setBedY] = useState(110);

  useEffect(() => {
    document.title = "Ok para imprimir, 3D Vitor Soller";
    let live = true;
    const load = () => fetchJob(id, token).then((j) => live && setJob(j), (e) => live && setError(message(e)));
    load();
    const timer = setInterval(load, 5000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [id, token]);

  // The hash is of the very bytes on screen, so the ok is for the photo that was seen.
  const { bedKey, bedPhotoUrl, nonce } = job ?? {};
  useEffect(() => {
    setChecked([]);
    if (!bedKey || !bedPhotoUrl) return;
    let live = true;
    fetch(bedPhotoUrl)
      .then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error("A foto da mesa não carregou."))))
      .then(async (data) => {
        const sha = await sha256(data);
        if (live) setPhoto({ key: bedKey, sha, src: URL.createObjectURL(new Blob([data], { type: "image/jpeg" })) });
      })
      .catch((e) => live && setError(message(e)));
    return () => {
      live = false;
    };
    // bedPhotoUrl is signed again on every read; only a new photo or question matters
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bedKey, nonce]);

  if (!job) return <p className="empty">{error || "Carregando."}</p>;

  const hot = job.status === "heated";
  const waiting = hot || job.status === "awaiting_confirmation";
  const seen = photo?.key === bedKey ? photo : undefined;
  const checks = ["Vejo a mesa inteira, e ela está vazia", `O ${job.material} ${job.color} está carregado`, "Ninguém está mexendo na impressora"];
  const away = checked.includes(checks[2]);

  const send = async (action: string) => {
    if (!seen) return;
    setBusy(true);
    setError("");
    try {
      setJob(await approve(job, token, seen.sha, action));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="detail approve">
      {seen ? <img src={seen.src} alt="Foto da mesa da impressora" /> : <p>Ainda sem foto da mesa.</p>}
      <div className="info">
        <h1>{job.title}</h1>
        <p>{job.description}</p>
        <dl>
          <div><dt>Filamento</dt><dd>{job.material} {job.color}, {formatGrams(job.filamentGrams)}</dd></div>
          <div>
            <dt>Tempo</dt>
            <dd>{formatDuration((job.estimatedSeconds ?? 0) * 1.2)} a {formatDuration((job.estimatedSeconds ?? 0) * 2)}</dd>
          </div>
        </dl>
        {waiting && !job.nonce && <p role="status">O Raspberry ainda não tem a versão que confere o ok por aqui.</p>}
        {!waiting && <p role="status">{job.status === "failed" ? `Não deu certo: ${job.error}` : STATUS[job.status]}</p>}
        {waiting && job.nonce && seen && (
          <>
            {hot && <p role="status">O bico está quente. Coloque o filamento e só então dê o ok. Sem ok em 15 minutos, ele desliga.</p>}
            <fieldset disabled={busy}>
              {checks.map((c) => (
                <label key={c}>
                  <input
                    type="checkbox"
                    checked={checked.includes(c)}
                    onChange={(e) => setChecked(e.target.checked ? [...checked, c] : checked.filter((x) => x !== c))}
                  />
                  {c}
                </label>
              ))}
              <button className="main" disabled={checked.length < checks.length} onClick={() => send("imprimir")}>Imprimir</button>
              {!hot && <button disabled={!away} onClick={() => send("aquecer")}>Aquecer o bico para carregar o filamento</button>}
              {!hot && (
                <div className="move">
                  <button disabled={!away || !(bedY >= 0 && bedY <= 220)} onClick={() => send(`mesa:${bedY}`)}>
                    Mover a mesa e tirar outra foto
                  </button>
                  <label>
                    até Y <input type="number" inputMode="numeric" min={0} max={220} value={bedY} onChange={(e) => setBedY(Math.round(Number(e.target.value)))} />
                  </label>
                </div>
              )}
            </fieldset>
          </>
        )}
        {error && <p className="bad" role="alert">{error}</p>}
      </div>
    </div>
  );
}

export function Enroll() {
  const [made, setMade] = useState<{ key: string; code: string }>();
  const [error, setError] = useState("");
  useEffect(() => {
    document.title = "Cadastrar celular, 3D Vitor Soller";
  }, []);
  return (
    <div className="info approve">
      <h1>Cadastrar este celular</h1>
      <p>O ok para imprimir é assinado com o Face ID deste aparelho. Só vale depois que a chave abaixo entrar no Raspberry.</p>
      <fieldset>
        <button className="main" onClick={() => enroll().then(setMade, (e) => setError(message(e)))}>Criar a chave</button>
      </fieldset>
      {made && (
        <>
          <p>Código para conferir na instalação: <b>{made.code}</b></p>
          <textarea readOnly rows={4} value={made.key} aria-label="Chave pública" onFocus={(e) => e.target.select()} />
          <p>Esta chave é pública: pode mandar para o Claude.</p>
        </>
      )}
      {error && <p className="bad" role="alert">{error}</p>}
    </div>
  );
}
