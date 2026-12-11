import { Copy } from "lucide-react";
import { useState } from "react";
import overlayBookmarks from "../assets/trade-overlay-bookmarks.json";

const languages = { ru: "для русского клиента", en: "для английского клиента" } as const;
type Language = keyof typeof languages;

export function TradeOverlayImport() {
  const [copied, setCopied] = useState<Language>();
  const [manual, setManual] = useState<Language>();

  async function copy(language: Language) {
    setCopied(undefined);
    setManual(undefined);
    try {
      await navigator.clipboard.writeText(overlayBookmarks[language]);
      setCopied(language);
    } catch {
      setManual(language);
    }
  }

  return <details className="bookmark-overlay">
    <summary>Коды импорта в PoE Overlay II</summary>
    <p>Скопируй код для языка своего клиента. В PoE Overlay II открой Market и вставь его в импорт закладок.</p>
    <div className="bookmark-overlay-actions">
      {(["ru", "en"] as const).map(language => <button key={language} type="button" onClick={() => void copy(language)}>
        <Copy size={16} aria-hidden="true" />
        Код импорта {languages[language]}
      </button>)}
    </div>
    <div role="status">{copied && `Код ${languages[copied]} скопирован.`}</div>
    {manual && <label>Скопируй код {languages[manual]} вручную
      <textarea readOnly value={overlayBookmarks[manual]} onFocus={event => event.currentTarget.select()} />
    </label>}
    <small>{overlayBookmarks.searches} поисков в папке · <a href={overlayBookmarks.source} target="_blank" rel="noreferrer">Источник кодов</a></small>
  </details>;
}
