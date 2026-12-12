---
name: wydanie-wersji
description: Wydanie nowej wersji integracji enea — podbicie wersji (manifest.json, pyproject.toml, uv.lock, szablony zgłoszeń), testy, gh release, notatki po polsku, zip dla Marketplace. Użyj, gdy użytkownik prosi o release, wydanie albo tag vX.Y.Z.
---

# Wydanie wersji enea

1. Podbij `version` w `custom_components/enea/manifest.json` i `pyproject.toml`.
2. Podbij przykładową wersję w `integration_version` (`placeholder`) w `.github/ISSUE_TEMPLATE/bug_report_pl.yml` i `bug_report_en.yml`.
3. Podbij wersję projektu w `uv.lock` (wpis `home-assistant-enea`) — edytuj tę jedną linię albo `uv lock`
   (gdy `.python-version` wskazuje wersję, której nie ma na maszynie: `uv lock --python <ścieżka do 3.14.x>`).
   Sprawdź `uv lock --check` — CI używa `--locked`.
4. Lokalnie `uv run --locked pytest -q` i `uv run ruff check`.
5. `git commit -m "Release vX.Y.Z"` i `git push` (drobne poprawki locka i wersji — prosto na master, bez PR).
6. `gh release create vX.Y.Z --title "vX.Y.Z" --generate-notes`.
7. Notatki wydania **po polsku**, dla użytkownika: `## Nowości` (albo `## Poprawki`) z podsekcjami
   `### Funkcja (#issue)`, `## Co warto wiedzieć`, opcjonalnie `## Dla współtwórców`, na końcu
   wygenerowane `## What's Changed` i `**Full Changelog**`. Usuń `## New Contributors` (fałszywie
   przypisuje autorowi „pierwszy wkład”). Bez podziękowań, chyba że użytkownik poprosi. Ton — jak
   w poprzednim wydaniu (`gh release view`). Popraw przez `gh release edit --notes-file`.
8. Workflow `release.yaml` dołącza `enea.zip` (zawartość `custom_components/enea/`). Marketplace (przed
   HA 2026.11 HACS) instaluje z niego integrację (`zip_release` w `hacs.json`) i liczy pobrania. Workflow
   pada, gdy `version` w `manifest.json` nie odpowiada tagowi — popraw wersję i uruchom ręcznie
   (`gh workflow run release.yaml -f tag=vX.Y.Z`).
