# PoeDirector

Инструмент для Path of Exile 2 на Tauri, React и Rust. Windows-версия открывается в отдельном окне WebView2 и использует SQLite.

## Запуск в Windows

Один раз запустите установщик `PoeDirector_<версия>_x64-setup.exe`. Затем открывайте PoeDirector из меню «Пуск». В разделе «Настройки» нажмите «Проверить обновления» и, если версия доступна, «Установить». Приложение проверит подпись и запустит установщик обновления.

Windows-сборка использует Microsoft Edge WebView2 Runtime. История и настройки хранятся в `%LOCALAPPDATA%\PoeDirector\market.sqlite3`.

Для сборки из исходников нужны Node.js, Rust MSVC и Visual Studio Build Tools с инструментами C++. Выполните из папки проекта в PowerShell:

```powershell
npm ci
$env:TAURI_SIGNING_PRIVATE_KEY = 'C:\path\to\updater.key'
$env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = 'пароль ключа'
npm run tauri build -- --bundles nsis
```

Готовый установщик находится в `src-tauri/target/release/bundle/nsis`. Подписывайте сборки ключом, чей публичный ключ записан в `src-tauri/tauri.conf.json`.

Для разработки используйте `npm run tauri dev` в Windows. Команда `npm run dev` запускает браузерное превью без локальной базы.

## Публикация обновлений

Workflow `.github/workflows/windows-release.yml` собирает Windows x64 по тегу `app-v<версия>` и читает адрес канала из `plugins.updater.endpoints` в `src-tauri/tauri.conf.json`. Установщик, подпись `.sig` и `latest.json` публикуются напрямую в GitHub Releases репозитория `Essencezz/PoeDirector` с помощью встроенного `GITHUB_TOKEN` (отдельный репозиторий для релизов и `POEDIRECTOR_RELEASE_TOKEN` не требуются). Репозиторий должен быть публичным, чтобы приложение могло скачивать обновления без авторизации.

В Secrets репозитория добавьте два секрета для GitHub Actions:

- `TAURI_SIGNING_PRIVATE_KEY` — содержимое приватного ключа обновлений.
- `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` — пароль этого ключа.

Храните резервную копию приватного ключа и пароля отдельно. Для следующего выпуска поднимите версию в `src-tauri/tauri.conf.json`, создайте соответствующий тег и отправьте его в репозиторий. Workflow загрузит установщик, подпись и `latest.json` в черновик, затем опубликует релиз. Приложение скачивает публичные файлы без учётных данных.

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
