"""Record a dated snapshot in the default branch at most once per 30 days."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re

INTERVAL = timedelta(days=30)
TITLE = "# Мониторинг Discord и Sunbird"
STAMP = "%Y-%m-%d %H:%M UTC"
DISCORD = {"known": "Сборка совпадает с проверенной",
           "new": "Новая сборка, требуется проверка",
           "changed": "Сборка изменилась или стала старше, требуется проверка"}
SUNBIRD = {"known": "Проверяемая часть нативного API совпадает",
           "changed": "Нативный API изменился или не распознан"}


def due(previous, now):
    if not previous:
        return True
    if not previous.startswith(TITLE + "\n\n"):
        raise ValueError("Unexpected MONITORING.md, refusing to overwrite it")
    last = datetime.strptime(previous.splitlines()[2], STAMP).replace(tzinfo=timezone.utc)
    if last > now:
        raise ValueError("Report time is in the future")
    return now - last >= INTERVAL


def row(name, version, status, result, descriptions):
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", version):
        version = "—"
    description = descriptions.get(status, "Нет данных")
    if result != "success":
        description = "Проверка не завершилась успешно, см. журнал"
    return f"| {name} | {version} | {description} |"


def render(env, now):
    run = int(env["GITHUB_RUN_ID"])
    url = f"https://github.com/BasteArima/sunbird-volume-booster/actions/runs/{run}"
    return "\n".join([
        TITLE, "", now.strftime(STAMP), "",
        "| Компонент | Версия | Результат |",
        "| --- | --- | --- |",
        row("Discord Phoenix x64", env["DISCORD_VERSION"], env["DISCORD_STATUS"],
            env["DISCORD_RESULT"], DISCORD),
        row("Sunbird", env["SUNBIRD_TAG"], env["SUNBIRD_ABI"],
            env["SUNBIRD_RESULT"], SUNBIRD),
        "",
        f"[Журнал этой проверки]({url}) · [Последние запуски](https://github.com/BasteArima/sunbird-volume-booster/actions/workflows/monitor.yml)",
        "",
        "Сводка обновляется раз в 30 дней. Мониторинг запускается каждые шесть часов. "
        "Проверки охватывают манифест Discord и интерфейс Sunbird. Звук в звонке проверяется отдельно.",
        "",
    ])


if __name__ == "__main__":
    path = Path("MONITORING.md")
    now = datetime.now(timezone.utc)
    if due(path.read_text(encoding="utf-8") if path.exists() else "", now):
        path.write_text(render(os.environ, now), encoding="utf-8")
        print("Monitoring report refreshed")
    else:
        print("Report is less than 30 days old")
