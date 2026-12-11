import { ArrowRight } from "lucide-react";

const entries = [
  {
    section: "flip",
    label: "Флип валюты",
    description: "Найди прибыльные цепочки обменов для своего капитала. Сравни итог, расход золота и историю цен по шагам.",
  },
  {
    section: "market",
    label: "Обзор рынка",
    description: "Смотри графики цен и изменения за выбранный период. Добавляй валюты в избранное и создавай ссылки для поиска на PoE 2 Trade.",
  },
  {
    section: "craft",
    label: "Калькулятор крафта",
    description: "Вставь предмет из игры, чтобы оценить следующий шаг и шансы на нужные свойства. Сравни предмет с экипировкой эталонных билдов poe.ninja.",
  },
  {
    section: "bookmarks",
    label: "Закладки трейда",
    description: "Открывай готовые поиски баз на русском или английском PoE 2 Trade и меняй минимальный уровень предмета.",
  },
  {
    section: "settings",
    label: "Настройки",
    description: "Выбери тему и стартовый экран, настрой автоматическое обновление цен или проверь обновление программы.",
  },
] as const;

type FeatureSection = typeof entries[number]["section"];

export function FeaturesView({ onNavigate }: { onNavigate: (section: FeatureSection) => void }) {
  return <ul className="features-list">
    {entries.map(entry => <li key={entry.section}>
      <a href={`#${entry.section}`} onClick={event => {
        event.preventDefault();
        onNavigate(entry.section);
      }}>
        <div>
          <strong>{entry.label}</strong>
          <p>{entry.description}</p>
        </div>
        <ArrowRight size={18} aria-hidden="true" />
      </a>
    </li>)}
  </ul>;
}
