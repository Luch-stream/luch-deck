#!/bin/bash
# Luch for the Steam Deck, step one: download the Luch Flatpak and start its installer (luch-setup).
# This is what the "Install Luch" shortcut from the site runs. Sources are tried in turn: GitHub first, ALS if GitHub
# does not answer (LUCH_SOURCES="als github" turns that round).
# Without a screen (over SSH: no kdialog window can open) it works in the terminal: an install already there is
# installed again (--remove takes it away instead), progress and errors are printed, and a failure exits non-zero.
#   install.sh [--yes] [--remove]      (from a pipe: curl -fsSL …/install.sh | bash -s -- --remove)
set -u
APP=toxblh.luch.Luch
SOURCES=${LUCH_SOURCES:-"github als"}
URL_als=https://altlinux.space/Luch/luch-linux/releases/download/deck-latest
URL_github=https://github.com/Luch-stream/luch-linux/releases/download/deck-latest

ACTION=
for a; do
    case $a in
        --yes | -y) ACTION=${ACTION:-reinstall} ;;
        --remove) ACTION=remove ;;
        *) echo "install.sh: unknown argument: $a (--yes, --remove)" >&2; exit 2 ;;
    esac
done

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in ru*) UI=ru ;; uk*) UI=uk ;; *) UI=en ;; esac
# t ENGLISH RUSSIAN UKRAINIAN
t() { case $UI in ru) echo "$2" ;; uk) echo "$3" ;; *) echo "$1" ;; esac; }
# Windows only on a screen: kdialog with no display to open aborts (a core dump, not an answer).
GUI=0
if command -v kdialog >/dev/null && { [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; }; then GUI=1; fi
kd() { [ "$GUI" = 1 ] && kdialog --title "$(t Luch Луч Luch)" "$@"; }
say() { echo "luch-install: $*" >&2; }
die() { [ "$GUI" = 1 ] && kd --error "$1" >/dev/null 2>&1; echo "$1" >&2; exit 1; }
# The terminal, when there is one: a piped script's stdin is the script itself.
TTY=
if [ -t 0 ]; then TTY=-; elif { : </dev/tty; } 2>/dev/null; then TTY=/dev/tty; fi
# Runs a command with the terminal as its input ("-": it is this script's own already).
on_tty() { if [ "$TTY" = - ] || [ -z "$TTY" ]; then "$@"; else "$@" <"$TTY"; fi; }

command -v flatpak >/dev/null || die "$(t 'Flatpak is not installed on this system.' 'В системе нет Flatpak.' 'У системі немає Flatpak.')"
# A Steam Deck's user has no password until one is set, and the setup asks for it once (Decky's folder belongs to root).
if [ "$(passwd -S "$(id -un)" 2>/dev/null | cut -d' ' -f2)" = NP ]; then
    die "$(t 'Set a password for this user first: open Konsole, type passwd, choose a password, then open this shortcut again.' \
             'Сначала задайте пароль пользователя: откройте Konsole, наберите passwd, придумайте пароль и откройте этот ярлык снова.' \
             'Спочатку задайте пароль користувача: відкрийте Konsole, введіть passwd, придумайте пароль і відкрийте цей ярлик знову.')"
fi
# Without a screen the root part asks for the password in the terminal: there must be one.
if [ "$GUI" = 0 ] && [ -z "$TTY" ]; then
    die "$(t 'No screen and no terminal to ask for the password: run it in Konsole, or over SSH with a terminal (ssh -t).' \
             'Нет ни экрана, ни терминала, чтобы спросить пароль: запустите в Konsole или по SSH с терминалом (ssh -t).' \
             'Немає ні екрана, ні термінала, щоб запитати пароль: запустіть у Konsole або через SSH з терміналом (ssh -t).')"
fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

remove() {
    on_tty flatpak run --command=luch-setup "$APP" --remove ||
        die "$(t 'Luch was not removed.' 'Луч не удалён.' 'Luch не вилучено.')"
    [ "$GUI" = 1 ] && kd --msgbox "$(t 'Luch has been removed.' 'Луч удалён.' 'Luch вилучено.')"
    echo "$(t 'Luch has been removed.' 'Луч удалён.' 'Luch вилучено.')"
    exit 0
}

# Run again when Luch is already there: ask whether to reinstall it (the latest version is downloaded) or remove it.
if flatpak info --user "$APP" >/dev/null 2>&1 && grep -qs '"name": *"Luch' "$HOME"/homebrew/plugins/*/plugin.json; then
    QUESTION="$(t 'Luch is already installed on this Steam Deck.' 'Луч уже установлен на этом Steam Deck.' 'Luch уже встановлено на цьому Steam Deck.')"
    if [ -z "$ACTION" ] && [ "$GUI" = 1 ]; then
        kd --yes-label "$(t Reinstall Переустановить Перевстановити)" --no-label "$(t Remove Удалить Вилучити)" --cancel-label "$(t Close Закрыть Закрити)" \
            --yesnocancel "$QUESTION"$'\n\n'"$(t 'Reinstall it (the latest version is downloaded), or remove it?' 'Переустановить (скачается последняя версия) или удалить?' 'Перевстановити (завантажиться найновіша версія) чи вилучити?')"
        case $? in
            0) ACTION=reinstall ;;
            1) ACTION=remove ;;
            2) exit 0 ;;                                          # Close
            *) say "the question window did not open: going on in the terminal"; GUI=0 ;;
        esac
    fi
    if [ -z "$ACTION" ]; then
        [ -n "$TTY" ] || die "$QUESTION $(t 'Run with --yes to reinstall it, or --remove.' 'Запустите с --yes, чтобы переустановить, или с --remove.' 'Запустіть з --yes, щоб перевстановити, або з --remove.')"
        printf '%s\n%s ' "$QUESTION" "$(t '[R]einstall (the latest version is downloaded), [d]elete, [c]ancel?' '[П]ереустановить (скачается последняя версия), [у]далить, [о]тмена?' '[П]еревстановити (завантажиться найновіша версія), [в]илучити, [с]касувати?')" >&2
        on_tty read -r answer || answer=c
        case $answer in
            '' | [RrПп]*) ACTION=reinstall ;;
            [DdУуВв]*) ACTION=remove ;;
            *) exit 0 ;;
        esac
    fi
fi
[ "$ACTION" = remove ] && remove

ref=
[ "$GUI" = 1 ] && ref=$(kd --progressbar "$(t 'Downloading the Luch installer...' 'Скачиваем установщик Луча...' 'Завантажую встановлювач Luch…')" 0)   # 0: a busy bar
close() { [ -n "$ref" ] && qdbus6 $ref close >/dev/null 2>&1 || true; }

say "$(t 'downloading Luch' 'скачиваю Луч' 'завантажую Luch')"
got=
for src in $SOURCES; do
    base=URL_$src; base=${!base}
    if curl -fsSL -m 120 -o "$tmp/luch.flatpak" "$base/luch.flatpak" && curl -fsSL -m 20 -o "$tmp/luch.flatpak.sha256" "$base/luch.flatpak.sha256" &&
        (cd "$tmp" && sha256sum -c --status luch.flatpak.sha256); then got=$src; break; fi
    say "$src did not give a good file, trying the next source"
done
[ -n "$got" ] || { close; die "$(t 'Could not download the installer (tried GitHub and ALS). Check the network and try again.' 'Не удалось скачать установщик (пробовали GitHub и ALS). Проверьте сеть и повторите.' 'Не вдалося завантажити встановлювач (пробували GitHub і ALS). Перевірте мережу та спробуйте ще раз.')"; }

say "$(t "installing the Flatpak (from $got)" "ставлю Flatpak (из $got)" "встановлюю Flatpak (з $got)")"
flatpak install --user --noninteractive -y --reinstall "$tmp/luch.flatpak" >"$tmp/flatpak.log" 2>&1 ||
    { close; die "$(t 'The Flatpak did not install:' 'Flatpak не установился:' 'Flatpak не встановився:')"$'\n'"$(tail -n 5 "$tmp/flatpak.log")"; }
close
say "$(t 'setting Luch up (the plugin, the fast mode, the self-heal): it asks for your password' 'настраиваю Луч (плагин, быстрый режим, самолечение): нужен пароль' 'налаштовую Luch (плагін, швидкий режим, самовідновлення): потрібен пароль')"
if [ "$GUI" = 0 ]; then on_tty flatpak run --command=luch-setup "$APP"; exit; fi
exec flatpak run --command=luch-setup "$APP"
