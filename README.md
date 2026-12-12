# Homelab TV Hub

Self-hosted centrum telewizji na żywo (FTA/FAST), IPTV i kina domowego w jednym lekkim stacku Docker Compose:

1. **Multi-View Live TV Wall (`:80`)** — ściana telewizyjna `1×1 / 2×2 / 3×2 / 3×3` w przeglądarce z wbudowanym proxy HLS/CORS (z 3× automatycznym retry i `Cache-Control: no-store`), wyborem języka menu (**PL / EN / DE / ES / FR / UK**), filtrowaniem stacji po języku mówionym i napisach (`CC`), przełączaniem dźwięku jednym kliknięciem oraz dodawaniem własnych strumieni `.m3u8`.
2. **Dedykowany tryb Smart TV (`/tv`)** — lekki, pełnoekranowy tryb (automatyczne wykrywanie Samsung Tizen / LG webOS / Android TV) z 6 kategoriami (`Polska`, `News`, `Filmy`, `Dokument/Nauka`, `Sport`, `Muzyka`), wyborem języka interfejsu (**PL / EN / DE / ES / FR / UK**), filtrowaniem kanałów wg **języka mówionego (audio)** i **napisów / CC**, przełączaniem ścieżek napisów i ścieżek audio w odtwarzaczu, obsługą pilota, lokalnym `hls.min.js` oraz **automatycznym Watchdogiem anty-zacięciowym**.
3. **Dispatcharr IPTV Hub (`:9191`)** — zarządzanie playlistami M3U, EPG i emulacja tunera HDHomeRun dla Smart TV / Jellyfin / VLC.
4. **Jellyfin Media Server (`:8096`)** — filmy, seriale, muzyka i Live TV (gotowe pod Intel QuickSync / VA-API).
5. **Automatyczna playlista M3U (`/playlist.m3u`)** + codzienny skrypt weryfikujący `scripts/refresh_channels.py` (wyłącznie oficjalne, działające strumienie FTA/FAST `HTTP 200 + #EXTM3U`, wyłącznie po IPv4).

---

## Szybki start

```bash
git clone https://github.com/robin252525/homelab-tv-hub.git
cd homelab-tv-hub
cp .env.example .env

# 1. Pobierz i zweryfikuj działające legalne kanały FTA/FAST (~1 min)
python3 scripts/refresh_channels.py

# 2. Zbuduj i uruchom cały stack (TV Wall :80 + Jellyfin :8096 + Dispatcharr :9191)
docker compose up -d --build
```

Po uruchomieniu otwórz w przeglądarce:
- **Ściana TV (PC/Mac):** `http://<IP_SERWERA>/`
- **Tryb Smart TV (Samsung/LG/Android TV):** `http://<IP_SERWERA>/tv` *(Smart TV przekierowywane jest automatycznie z `/`)*
- **Gotowa playlista M3U (do Jellyfin / Dispatcharr / VLC / aplikacji IPTV na TV):** `http://<IP_SERWERA>/playlist.m3u`
- **Jellyfin:** `http://<IP_SERWERA>:8096`
- **Dispatcharr IPTV:** `http://<IP_SERWERA>:9191`

---

## Automatyczne codzienne odświeżanie kanałów (`systemd`)

Pliki w katalogu `systemd/` pozwalają codziennie o `04:30` odświeżać i weryfikować działające strumienie:

```bash
sudo cp systemd/tv-hub-refresh.service systemd/tv-hub-refresh.timer /etc/systemd/system/
# Dostosuj ścieżkę ExecStart w tv-hub-refresh.service, jeśli katalog to nie /opt/tv-hub
sudo systemctl daemon-reload
sudo systemctl enable --now tv-hub-refresh.timer
```

## Obsługa pilotem w trybie `/tv`
- **Strzałka w górę / w dół (`CH+` / `CH-`)** — zmiana kanału
- **Strzałka w lewo / w prawo** — pokazanie / ukrycie listy kanałów
- **OK / Enter** — włączenie dźwięku / odtwarzania
- **🛡 Auto: WŁ** — wbudowany Watchdog anty-zacięciowy (po 6 s postoju klatki odnawia bufor, po 12 s automatycznie przeładowuje strumień z zachowaniem dźwięku)

---

## Licencja i komponenty zewnętrzne

Kod własny projektu (`wall/`, `scripts/`, `Dockerfile`, `docker-compose.yml`, `systemd/`) udostępniany jest na licencji **MIT** — szczegóły w pliku [LICENSE](LICENSE).

Projekt wykorzystuje lub orkiestruje następujące zewnętrzne projekty open-source na ich własnych licencjach:
- **[hls.js](https://github.com/video-dev/hls.js)** (`1.5.15`) — licencja **Apache-2.0** (pobierany lokalnie w `Dockerfile` do odtwarzania HLS w przeglądarce)
- **[Jellyfin](https://github.com/jellyfin/jellyfin)** — licencja **GPL-2.0** (osobny kontener Docker)
- **[Dispatcharr](https://github.com/Dispatcharr/Dispatcharr)** — licencja **AGPL-3.0** (osobny kontener Docker)
- **[iptv-org/iptv](https://github.com/iptv-org/iptv)** — licencja **The Unlicense** (publiczny katalog źródeł M3U używany przez `scripts/refresh_channels.py`)

## Nota prawna / Legal Disclaimer

- Ten projekt **nie hostuje, nie przechowuje ani nie retransmituje** żadnych materiałów wideo ani transmisji telewizyjnych chronionych prawem autorskim.
- Projekt **nie omija zabezpieczeń DRM ani blokad regionalnych (geoblokad)**.
- Narzędzie służy wyłącznie do lokalnego organizowania i odtwarzania publicznie dostępnych, oficjalnych strumieni FTA/FAST oraz prywatnych playlist użytkownika. Prawa autorskie do poszczególnych transmisji należą do ich właścicieli (nadawców). Użytkownik ponosi pełną odpowiedzialność za zgodność korzystania z narzędzia z lokalnym prawem.

*Disclaimer (EN): This project does not host, store, or redistribute any copyrighted media or broadcast streams, nor does it circumvent DRM or geo-restrictions. It is a self-hosted tool for organizing and playing publicly available FTA/FAST streams and user-supplied playlists. All broadcast rights belong to their respective owners.*
