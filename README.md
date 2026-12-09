# PoeDirector

Инструмент для Path of Exile 2 на Tauri, React и Rust. Windows-версия открывается в отдельном окне WebView2 и использует SQLite.

## Запуск в Windows

Дважды щёлкните `PoeDirector.vbs` в Проводнике. Лаунчер открывает `src-tauri\target\windows\PoeDirector.exe`. Для запуска нужен Microsoft Edge WebView2 Runtime. История и настройки хранятся в `%LOCALAPPDATA%\PoeDirector\market.sqlite3`.

Для сборки из исходников нужны Node.js, Rust MSVC и Visual Studio Build Tools с инструментами C++. Выполните из папки проекта в PowerShell:

```powershell
npm ci
npm run tauri build
New-Item -ItemType Directory -Force src-tauri/target/windows
Copy-Item src-tauri/target/release/poe-director.exe src-tauri/target/windows/PoeDirector.exe
```

Для разработки используйте `npm run tauri dev` в Windows. Команда `npm run dev` запускает браузерное превью без локальной базы.

## Экраны

- **Флип валюты** — расчёт маршрутов по часовой статистике GGG с учётом бюджета, золота и исключённых валют. При следовании можно отмечать завершённые обмены и сверять оставшиеся шаги с текущими ценами.
- **Обзор рынка** — история цен, избранное, фильтры и генерация ссылок на PoE 2 Trade.
- **Калькулятор крафта** — разбор текста из игры, сравнение способов крафта и предпросмотр шагов. Подборки poe.ninja задают целевые свойства экипировки. Билд можно добавить по ссылке на персонажа и экспорту PoB 2.
- **Настройки** — стартовый экран, запоминание лиги, автообновление и UTC.

Готовые эталонные билды лежат в `ninja_reference_builds.json`. Верхний уровень содержит идентификатор лиги, следующий — английский ключ класса из `src/lib/ninja.ts`. Для класса укажите `reviewed_on` в формате `YYYY-MM-DD` и массив `builds`. В записи нужны `profile` и `export`. Если в экспорте нет DPS или эффективного здоровья, добавьте числовые поля `dps` и `ehp`.

## Проверка сборки

```bash
npm run build
cargo test --manifest-path src-tauri/Cargo.toml -p poe-core
git diff --check
```
