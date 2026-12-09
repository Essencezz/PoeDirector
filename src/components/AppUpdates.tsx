import { useEffect, useRef, useState } from "react";
import { getVersion } from "@tauri-apps/api/app";
import { check, type Update } from "@tauri-apps/plugin-updater";
import { isTauriRuntime } from "../lib/tauri";

export function AppUpdates() {
  const [version, setVersion] = useState("");
  const [available, setAvailable] = useState<Update | null>(null);
  const [phase, setPhase] = useState<"idle" | "checking" | "installing">("idle");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const pending = useRef<Update | null>(null);
  const enabled = isTauriRuntime() && /Windows/i.test(navigator.userAgent);

  useEffect(() => {
    let active = true;
    if (enabled) void getVersion().then(value => { if (active) setVersion(value); }).catch(() => {});
    return () => { active = false; };
  }, [enabled]);

  async function checkUpdate() {
    setPhase("checking");
    setError("");
    setMessage("");
    try {
      await pending.current?.close();
      pending.current = null;
      setAvailable(null);
      const update = await check({ timeout: 15_000 });
      pending.current = update;
      setAvailable(update);
      if (!update) setMessage("Установлена актуальная версия.");
    } catch (reason) {
      setError(`Не удалось проверить обновления. ${String(reason)}`);
    } finally {
      setPhase("idle");
    }
  }

  async function installUpdate() {
    const update = pending.current;
    if (!update) return;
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
      setPhase("idle");
    }
  }

  return <section className="settings-market border">
    <h3 className="text-2xl font-bold">Обновление приложения</h3>
    <div className="mt-4 grid gap-3">
      {version && <p>Установлена версия {version}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={!enabled || phase !== "idle"} onClick={() => void checkUpdate()}
          className="rounded-lg border border-[var(--scanner-border)] px-4 py-2 enabled:cursor-pointer disabled:opacity-50">
          {phase === "checking" ? "Проверяю…" : "Проверить обновления"}
        </button>
        {available && <button type="button" disabled={phase !== "idle"} onClick={() => void installUpdate()}
          className="rounded-lg bg-[var(--scanner-accent)] px-4 py-2 text-[#21190f] enabled:cursor-pointer disabled:opacity-50">
          Установить {available.version}
        </button>}
      </div>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" className="break-words">{error}</p>}
    </div>
  </section>;
}
