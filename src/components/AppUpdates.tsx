import { useEffect, useRef, useState } from "react";
import { getVersion } from "@tauri-apps/api/app";
import { check, type Update } from "@tauri-apps/plugin-updater";
import { isTauriRuntime } from "../lib/tauri";

export function AppUpdates({ settingsOpen }: { settingsOpen: boolean }) {
  const [version, setVersion] = useState("");
  const [available, setAvailable] = useState<Update | null>(null);
  const [phase, setPhase] = useState<"idle" | "checking" | "installing">("idle");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const pending = useRef<Update | null>(null);
  const [prompt, setPrompt] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const busy = useRef(false);
  const enabled = isTauriRuntime() && /Windows/i.test(navigator.userAgent);

  useEffect(() => {
    let active = true;
    if (!enabled) return;
    void getVersion().then(value => { if (active) setVersion(value); }).catch(() => {});
    // Defer until after the StrictMode mount probe.
    const timer = window.setTimeout(() => void checkUpdate(true, () => active), 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
      void pending.current?.close();
      pending.current = null;
    };
  }, [enabled]);

  useEffect(() => {
    if (prompt && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [prompt]);

  async function checkUpdate(startup = false, active = () => true) {
    if (busy.current) return;
    busy.current = true;
    setPhase("checking");
    setError("");
    setMessage("");
    try {
      await pending.current?.close();
      pending.current = null;
      setAvailable(null);
      const update = await check({ timeout: 15_000 });
      if (!active()) {
        await update?.close();
        return;
      }
      pending.current = update;
      setAvailable(update);
      setPrompt(startup && Boolean(update));
      if (!update && !startup) setMessage("Установлена актуальная версия.");
    } catch (reason) {
      if (active()) setError(`Не удалось проверить обновления. ${String(reason)}`);
    } finally {
      busy.current = false;
      if (active()) setPhase("idle");
    }
  }

  async function installUpdate() {
    const update = pending.current;
    if (!update || busy.current) return;
    busy.current = true;
    setPhase("installing");
    setError("");
    setMessage("Загрузка обновления…");
    let downloaded = 0;
    let total: number | undefined;
    let lastPercent = -1;
    try {
      await update.downloadAndInstall(event => {
        if (event.event === "Started") total = event.data.contentLength;
        else if (event.event === "Progress" && total) {
          downloaded += event.data.chunkLength;
          const percent = Math.min(100, Math.floor(downloaded * 100 / total));
          if (percent !== lastPercent) {
            lastPercent = percent;
            setMessage(`Загрузка обновления… ${percent}%`);
          }
        } else if (event.event === "Finished") setMessage("Установка обновления…");
      });
    } catch (reason) {
      setMessage("");
      setError(`Не удалось установить обновление. ${String(reason)}`);
      busy.current = false;
      setPhase("idle");
    }
  }

  if (!settingsOpen && !prompt) return null;
  const content = <>
    <h3 id="app-update-title" className="text-2xl font-bold">{prompt && available ? `Доступна версия ${available.version}` : "Обновление приложения"}</h3>
    <div className="mt-4 grid gap-3">
      {version && <p>Установлена версия {version}</p>}
      <div className="flex flex-wrap gap-2">
        {!prompt && <button type="button" disabled={!enabled || phase !== "idle"} onClick={() => void checkUpdate()}
          className="rounded-[var(--control-radius)] border border-[var(--scanner-border)] px-4 py-2 enabled:cursor-pointer disabled:opacity-50">
          {phase === "checking" ? "Проверяю…" : "Проверить обновления"}
        </button>}
        {available && <button type="button" disabled={phase !== "idle"} onClick={() => void installUpdate()}
          className="rounded-[var(--control-radius)] bg-[var(--scanner-accent)] px-4 py-2 text-[var(--theme-on-accent,#21190f)] enabled:cursor-pointer disabled:opacity-50">
          Установить {available.version}
        </button>}
        {prompt && <button type="button" disabled={phase === "installing"} onClick={() => setPrompt(false)}
          className="rounded-[var(--control-radius)] border border-[var(--scanner-border)] px-4 py-2 enabled:cursor-pointer disabled:opacity-50">Позже</button>}
      </div>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" className="break-words">{error}</p>}
    </div>
  </>;

  if (prompt) {
    return <dialog
      ref={dialog}
      aria-labelledby="app-update-title"
      onCancel={event => {
        event.preventDefault();
        if (phase !== "installing") setPrompt(false);
      }}
      className="app-update-dialog fixed inset-0 m-auto max-h-[calc(100%-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-[var(--panel-radius)] border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6 text-inherit backdrop:bg-black/60"
    >
      {content}
    </dialog>;
  }

  return <section className="settings-market border">{content}</section>;
}
