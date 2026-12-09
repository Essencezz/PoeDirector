# PoeDirector

React отрисовывает четыре экрана приложения, Tauri запускает окно и связывает интерфейс с Rust. Доменная логика и SQLite находятся в `src-tauri/crates/poe-core`.

| Задача | Файлы |
| --- | --- |
| Навигация, текущая лига, фоновое обновление | `src/App.tsx` |
| Флип, выбор валюты, следование и расчёт маршрута | `src/components/FlipView.tsx`, `src/components/FlipRoute.tsx`, `src-tauri/crates/poe-core/src/flips.rs` |
| История GGG, графики и Trade | `src/components/MarketView.tsx`, `src/components/MarketChart.tsx`, `src/components/TradeView.tsx`, `src/lib/trade.ts`, `src-tauri/crates/poe-core/src/market.rs` |
| Крафт, подборки, PoB и окупаемость | `src/components/CraftView.tsx`, `src/components/CraftSimulator.tsx`, `src/lib/ninja.ts`, `src/lib/craftValue.ts`, `src-tauri/crates/poe-core/src/craft.rs` |
| Настройки, база, кэш и HTTP | `src/components/SettingsView.tsx`, `src-tauri/crates/poe-core/src/storage.rs`, `src-tauri/crates/poe-core/src/sources.rs` |
| Команды Tauri и их клиент | `src-tauri/src/lib.rs`, `src/lib/tauri.ts` |
| Вёрстка и оформление | `src/theme.css`, `src/index.css`, `src/flip-route.css` |
| Запуск из Проводника | `PoeDirector.vbs`, `src-tauri/tauri.conf.json` |

- Тяжёлые запросы SQLite и расчёты запускай в фоновом пуле. При быстром вводе группируй запросы, а результат отменённого запроса отбрасывай.
- Переход между вкладками сохраняет загруженные данные, формы и раскрытые блоки. Изменение лиги или снимка GGG должно обновлять только зависимые данные.
- Сохраняй доступные имена кнопок боковой панели, индикацию активной вкладки и навигацию клавиатурой. Проверяй полную и свёрнутую панель в широком и узком окне.
- При работе с SQLite проверяй совместимость с существующей базой. Для тестов обработки реальных данных используй её копию. Пользовательские базы, сборки и логи остаются локальными.
- Для проверки Rust запускай `cargo test --manifest-path src-tauri/Cargo.toml -p poe-core`. Для проверки интерфейса запускай `npm run build` и открывай Windows-сборку в WebView2. Сравнение с прежним интерфейсом выполняй по ветке `main` на одинаковой ширине и данных.
