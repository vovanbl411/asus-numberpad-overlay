# Оверлей ASUS NumberPad

[English](README.en.md)

Оверлей содержит Python-драйвер и его зависимость `dev-python/python-periphery` для Wayland. Версия 7.3.0 проверена вручную на одном устройстве ASUE1410:01 04F3:3230 с раскладкой b7402, Python 3.14 и Umbriel. Совместимость с другими устройствами не подтверждена.

## Установка

Добавьте репозиторий в `/etc/portage/repos.conf/asus-numberpad-overlay.conf`, указав путь к своей рабочей копии:

```ini
[asus-numberpad-overlay]
location = /path/to/asus-numberpad-overlay
masters = gentoo
```

Разрешите нужные нестабильные ключевые слова для обоих пакетов и выберите общую версию Python. Затем выполните:

```sh
sudo emerge --ask sys-apps/asus-numberpad-driver
```

## Доступ к устройствам

Пользовательская служба читает события тачпада и клавиатуры и создаёт виртуальное устройство через `/dev/uinput`. Ей также нужен доступ на чтение и запись к узлу hidraw тачпада. Если hidraw недоступен, драйвер использует соответствующую шину I²C; доступ к ней открывает все устройства на этой шине. Чтение событий может раскрыть нажатия клавиш, а uinput позволяет вводить их программно. Предоставляйте доступ только доверенному пользователю службы и лишь к нужным устройствам. Не открывайте все узлы hidraw или I²C.

Определите устройства через `/proc/bus/input/devices` и `udevadm info --attribute-walk --name=/dev/...`. Номера устройств меняются. Настройте адресные правила udev или ACL для выбранных устройств и uinput; ACL на самих узлах обычно исчезают при их пересоздании. Используйте стабильные атрибуты оборудования. При работающем hidraw доступ к I²C не нужен. Перезагрузка правил, назначение групп и ACL — действия администратора, пакет их не выполняет.

## Настройка и запуск

Выберите раскладку в `/usr/share/asus-numberpad-driver/layouts`. `b7402` проверена на указанном устройстве, но не универсальна. Создайте доступный для записи каталог настроек и файл окружения службы. Используйте абсолютный путь без пробелов с завершающим слешем:

```sh
mkdir -p "$HOME/.config/asus-numberpad-driver"
cat > "$HOME/.config/asus-numberpad-driver/service.conf" <<EOF2
NUMBERPAD_LAYOUT=b7402
NUMBERPAD_CONFIG_DIR=$HOME/.config/asus-numberpad-driver/
EOF2
```

Драйвер создаст там `numberpad_dev`. Запускайте службу из настроек автозапуска композитора после готовности дисплея Wayland и окружения сеанса. Настройте выполнение следующей последовательности в графическом сеансе; синтаксис зависит от композитора:

```sh
: "${WAYLAND_DISPLAY:?}" "${XDG_RUNTIME_DIR:?}" "${DBUS_SESSION_BUS_ADDRESS:?}"
test "${XDG_SESSION_TYPE:-}" = wayland &&
  systemctl --user import-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_SESSION_TYPE DBUS_SESSION_BUS_ADDRESS &&
  systemctl --user start asus-numberpad-driver.service
```

Если нужна одна команда, используйте `sh -c '…'`. Переменные должны быть доступны процессу автозапуска; проверьте окружение менеджера командой `systemctl --user show-environment`. У службы нет цели для enable, установка её не запускает. При завершении сеанса выполните `systemctl --user stop asus-numberpad-driver.service` из композитора или вручную. Журнал: `journalctl --user -u asus-numberpad-driver.service -b`.

## Удаление

```sh
systemctl --user stop asus-numberpad-driver.service
sudo emerge --ask --depclean sys-apps/asus-numberpad-driver
```

Проверьте список depclean. При необходимости отдельно удалите настройки пользователя и правила доступа к устройствам.

## Версии пакета

<!-- numberpad-versions:start -->
| Пакет | Текущая версия | Резервная версия |
| --- | --- | --- |
| sys-apps/asus-numberpad-driver | 7.3.1 | 7.3.0 |
<!-- numberpad-versions:end -->

## Автоматизация релизов

[Gentoo Overlay Standard v0.6](https://github.com/vovanbl411/gentoo-overlay-standard/blob/6873ecfe3765c95a1d258d8f0f32f8048b2b50b2/STANDARD.md). Ежедневный поиск (06:17 UTC) или ручной запуск позволяет подготовить стабильный релиз драйвера и открыть Draft PR. Сохраняйте текущий ebuild с патчем завершения работы как резервный; удаляйте только прежнюю резервную версию. Обновляйте `python-periphery` вручную. До слияния проверьте точный коммит PR и работу на реальном оборудовании. См. [автоматизацию](docs/AUTOMATION.md) и [CI, приёмку и восстановление](docs/CI_AND_SECURITY.md).
