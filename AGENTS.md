# Sunbird Volume Booster

Плагин `volume-booster` для Discord Phoenix под Windows x64 расширяет штатный ползунок **User Volume** с 200% до 1000% для каждого собеседника. **Stream Volume** должен остаться без изменений. Установка и расшифровка статуса — в [README.md](README.md). Документация на русском.

## Где искать

- **Настройки и загрузка DLL** — `volume-booster.js`. Это шаблон. URL и SHA-256 подставляет `build.py`.
- **Ползунок и звук** — `booster.cpp`. `onSlider` меняет предел. `storeLevel` сохраняет выбранный уровень локально и передаёт Discord не более 200%. `gainFor` рассчитывает дополнительное усиление для `onAdd` и `onVolume`. Например, 400% дают коэффициент 2× поверх 200%.
- **Сбой после обновления** — начни с `Check hook status`, Issues и журнала `monitor.yml`. В `profiles.json` хранятся адреса и сигнатуры функций для каждой пары `Discord.exe` и `discord_media_core.dll`. Профиль из `inspect_build.py` или `compat/discord-*` требует проверки функций и соглашений вызова.

## Что сохранять

- Идентификатор плагина, настройки и импорт из `volume-booster-users.json` в `volume-booster-v2.json`. Старый файл не изменяй.
- При несовпадении профиля или ABI усиление отключается. Не обходи проверки и согласие на DLL. Меняй `ci/sunbird-abi.txt` только после проверки совместимости.
- Не добавляй в Git или CI-артефакты файлы Discord, пользовательские данные и токены. Состав релиза определяет `ci/package.py`.

## Проверки и выпуск

- Сверь ветку, локальные изменения и `origin/main`. Не делай force push. Бот обновляет `MONITORING.md` раз в 30 дней. После правок `ci/snapshot.py` проверь, что повторный запуск мониторинга не создаёт лишний коммит.
- Быстрые тесты — `python -m unittest discover -s ci -v` и `node test-js.cjs`.
- Для кода и профилей на Windows с MSVC x64 выполни `python build.py --check`, затем `python build.py`. Для повторения CI используй Python 3.13 с зависимостями из `ci/requirements.txt`, затем `python ci/discord.py verify` и `python ci/package.py`.
- Перед выпуском изменений звука или профиля проверь в звонке переход выше 200% и обратно, отдельно проверь Stream Volume. В отчёте отделяй тесты на файлах от проверки звука.
- Повышение `@version` в JS на `main` запускает выпуск. Для документации и CI версию не меняй. Сохраняй старые релизы. После публикации проверь `releases/latest/download/external.json` и хеши JS и DLL.
